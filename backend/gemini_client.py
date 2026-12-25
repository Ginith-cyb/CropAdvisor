import os
import time
import random
import threading
import httpx
import json
from model_output_guard import ensure_no_key

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


class GeminiConfigurationError(RuntimeError):
    pass


RETRYABLE_STATUS = {500, 502, 503, 504}

RETRYABLE_NETWORK_ERRORS = (
    httpx.TimeoutException,
    httpx.NetworkError,
    httpx.RemoteProtocolError
)

_ORIGINAL_HTTPX_POST = httpx.post
_CLIENT_LOCK = threading.Lock()
_SHARED_CLIENT = None


def _get_client():
    global _SHARED_CLIENT
    with _CLIENT_LOCK:
        if _SHARED_CLIENT is None:
            _SHARED_CLIENT = httpx.Client(
                headers={"Connection": "keep-alive"}
            )
        return _SHARED_CLIENT


def retry_after_seconds(response):

    value = response.headers.get("Retry-After")

    if not value:
        return 0.0

    try:
        return max(0.0, float(value))

    except ValueError:

        try:
            retry_date = parsedate_to_datetime(value)

            if retry_date.tzinfo is None:
                return 0.0

            return max(
                0.0,
                (
                    retry_date
                    - datetime.now(timezone.utc)
                ).total_seconds()
            )

        except (ValueError, TypeError, OverflowError):
            return 0.0


def request_gemini(
    model,
    payload,
    attempts,
    *,
    timeout_seconds=12.0,
    retry_budget_seconds=26.0,
    max_attempts=2
):

    api_key = os.environ.get(
        "GEMINI_API_KEY", ""
    ).strip()

    if not api_key:
        raise GeminiConfigurationError(
            "Gemini API key not configured"
        )

    ensure_no_key(json.dumps(payload, ensure_ascii=False))

    deadline = (
        time.monotonic() + retry_budget_seconds
    )

    if max_attempts not in (1, 2):
        raise ValueError("Invalid Gemini attempt limit")

    for attempt in range(max_attempts):

        remaining = max(
            0.1, deadline - time.monotonic()
        )

        timeout = min(timeout_seconds, remaining)

        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            req_timeout = httpx.Timeout(
                timeout,
                connect=min(5.0, timeout)
            )
            if httpx.post is _ORIGINAL_HTTPX_POST:
                response = _get_client().post(
                    url,
                    headers={"x-goog-api-key": api_key},
                    json=payload,
                    timeout=req_timeout
                )
            else:
                response = httpx.post(
                    url,
                    headers={
                        "x-goog-api-key": api_key,
                        "Connection": "close"
                    },
                    json=payload,
                    timeout=req_timeout
                )

            attempts.append(response.status_code)

            response.raise_for_status()

            return response

        except (
            httpx.HTTPStatusError,
            httpx.RequestError
        ) as error:

            delay = 1 + random.random()

            if isinstance(
                error, httpx.HTTPStatusError
            ):

                retryable = (
                    error.response.status_code
                    in RETRYABLE_STATUS
                )

                delay = max(
                    delay,
                    retry_after_seconds(error.response)
                )

            else:

                attempts.append(type(error).__name__)

                retryable = isinstance(
                    error,
                    RETRYABLE_NETWORK_ERRORS
                )

            if not retryable or attempt == max_attempts - 1:
                raise

            remaining = deadline - time.monotonic()

            if remaining <= delay + 1.0:
                raise

            time.sleep(delay)
