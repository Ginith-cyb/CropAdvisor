"""Bounded, process-local API protection for a single-worker hackathon server."""
import asyncio
import math
import time
from threading import Lock
from urllib.parse import urlsplit
import os

from fastapi import HTTPException
from starlette.responses import JSONResponse

MAX_BODY = 64 * 1024
BODY_TIMEOUT = 10


class RateLimits:
    def __init__(self, max_keys=4096, clock=time.monotonic):
        self.max_keys = max_keys
        self.clock = clock
        self.lock = Lock()
        self.buckets = {}

    def take(self, key, maximum, window=60):
        now = self.clock()
        with self.lock:
            expired = [k for k, (end, _) in self.buckets.items() if end <= now]
            for k in expired:
                del self.buckets[k]
            end, count = self.buckets.get(key, (now + window, 0))
            if key not in self.buckets and len(self.buckets) >= self.max_keys:
                return window
            if count >= maximum:
                return max(1, math.ceil(end - now))
            self.buckets[key] = (end, count + 1)
            return 0


def bucket_for(method, path):
    if method == 'POST' and path in ('/auth/challenge', '/auth/google'):
        return 'login', 30, 30
    if method == 'POST' and path.startswith('/chats/') and path.endswith('/messages'):
        return 'advice', 60, 12
    if method == 'POST' and path.startswith('/reports/'):
        return 'report', 60, 10
    if path in ('/locations/search', '/weather'):
        return 'weather', 120, 30
    return 'general', 240, 120


def limit_owner(request, owner):
    group, _, maximum = bucket_for(request.method, request.url.path)
    retry = request.app.state.security_limits.take(('owner', owner, group), maximum)
    if retry:
        raise HTTPException(429, 'Too many requests; try again later',
                            headers={'Retry-After': str(retry)})


def validate_production_config(origin, secure_cookies):
    mode = os.environ.get('CROPADVISOR_ENV', 'development').strip().lower()
    if mode not in ('development', 'production'):
        raise RuntimeError('Invalid CROPADVISOR_ENV')
    if mode == 'production':
        parsed = urlsplit(origin)
        if (not secure_cookies or parsed.scheme != 'https' or not parsed.hostname
                or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
            raise RuntimeError('Production requires secure cookies and an exact HTTPS frontend origin')
        if not os.environ.get('GEMINI_API_KEY', '').strip():
            raise RuntimeError('Production Gemini configuration missing')
        if not os.environ.get('GOOGLE_CLIENT_ID', '').strip().endswith('.apps.googleusercontent.com'):
            raise RuntimeError('Production Google configuration missing')


class SecurityMiddleware:
    def __init__(self, app, limits):
        self.app = app
        self.limits = limits

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)

        async def secured_send(message):
            if message['type'] == 'http.response.start':
                headers = [(k, v) for k, v in message.get('headers', [])
                           if k.lower() not in (b'cache-control', b'x-content-type-options', b'referrer-policy')]
                headers.extend([(b'cache-control', b'private, no-store'),
                                (b'x-content-type-options', b'nosniff'),
                                (b'referrer-policy', b'no-referrer')])
                message = {**message, 'headers': headers}
            await send(message)

        async def reject(status, detail, headers=None):
            await JSONResponse({'detail': detail}, status_code=status, headers=headers)(scope, receive, secured_send)

        method, path = scope['method'], scope['path']
        group, maximum, _ = bucket_for(method, path)
        peer = (scope.get('client') or ('unknown', 0))[0]
        if method != 'OPTIONS':
            retry = self.limits.take(('peer', peer, group), maximum)
            if retry:
                return await reject(429, 'Too many requests; try again later', {'Retry-After':str(retry)})

        lengths = [v for k,v in scope.get('headers',[]) if k.lower() == b'content-length']
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 10:
                return await reject(400, 'Invalid request length')
            if int(lengths[0]) > MAX_BODY:
                return await reject(413, 'Request too large')

        # Buffer only bounded bytes, including chunked requests without Content-Length.
        # Do not consume receive again after replay; downstream can still detect disconnect.
        if method in ('POST','PATCH','PUT','DELETE') or lengths:
            body = bytearray()
            try:
                async with asyncio.timeout(BODY_TIMEOUT):
                    while True:
                        msg = await receive()
                        if msg['type'] == 'http.disconnect':
                            return
                        chunk = msg.get('body', b'')
                        if len(body) + len(chunk) > MAX_BODY:
                            return await reject(413, 'Request too large')
                        body.extend(chunk)
                        if not msg.get('more_body', False):
                            break
            except TimeoutError:
                return await reject(408, 'Request body timed out')
            if lengths and len(body) != int(lengths[0]):
                return await reject(400, 'Invalid request length')
            delivered = False
            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {'type':'http.request','body':bytes(body),'more_body':False}
                return await receive()
            return await self.app(scope, replay, secured_send)
        return await self.app(scope, receive, secured_send)
