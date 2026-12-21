import re
import time
import secrets

from fastapi import Request, Response, HTTPException
from starlette.concurrency import run_in_threadpool

from database import get_connection
from chat_repository import get_or_create_user

from google_auth import (
    verify_google_token,
    AuthenticationError,
    AuthenticationUnavailable
)

from session_repository import (
    create_session,
    revoke_session,
    hash_token
)

CHALLENGE_COOKIE = "cropadvisor_login"
CHALLENGE_DURATION = 300
MAX_PENDING_CHALLENGES = 8


def initialize_login_challenges(db_path=None):
    from database import initialize_database
    return initialize_database(db_path)


def valid_challenge(value):

    return (
        isinstance(value, str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{43}", value
        ) is not None
    )


def challenge_cookie_name(nonce):

    if not valid_challenge(nonce):
        raise ValueError("Invalid challenge nonce")

    return CHALLENGE_COOKIE + "_" + nonce


def register_login_routes(
    app, db_path, require_origin,
    secure_cookies, cookie_name, *, cookie_samesite="lax"
):

    @app.post("/auth/challenge")
    def challenge(
        request: Request,
        response: Response
    ):

        require_origin(request)

        prefix = CHALLENGE_COOKIE + "_"

        pending = sum(
            1 for name in request.cookies
            if name.startswith(prefix)
            and valid_challenge(name[len(prefix):])
        )

        if pending >= MAX_PENDING_CHALLENGES:
            raise HTTPException(
                429,
                "Too many pending login challenges",
                headers={
                    "Retry-After": str(CHALLENGE_DURATION),
                    "Cache-Control": "no-store"
                }
            )

        nonce = secrets.token_urlsafe(32)
        binding = secrets.token_urlsafe(32)
        now = int(time.time())

        with get_connection(db_path) as connection:

            connection.execute("""
                DELETE FROM login_challenges
                WHERE expires_at <= ?
            """, (now,))

            connection.execute("""
                INSERT INTO login_challenges (
                    nonce_hash,
                    binding_hash,
                    expires_at
                )
                VALUES (?, ?, ?)
            """, (
                hash_token(nonce),
                hash_token(binding),
                now + CHALLENGE_DURATION
            ))

        response.set_cookie(
            challenge_cookie_name(nonce),
            binding,
            max_age=CHALLENGE_DURATION,
            httponly=True,
            secure=secure_cookies,
            samesite=cookie_samesite,
            path="/auth"
        )

        response.headers["Cache-Control"] = "no-store"

        return {"nonce": nonce, "expires_in": 300}


    def complete_login(
        credential, nonce, binding, old_token
    ):

        # Reject expired or unbound challenges before the external verification.
        with get_connection(db_path) as connection:
            active = connection.execute(
                "SELECT 1 FROM login_challenges WHERE nonce_hash=? AND binding_hash=? AND expires_at>?",
                (hash_token(nonce), hash_token(binding), int(time.time()))
            ).fetchone()
        if active is None:
            raise AuthenticationError("Invalid or expired login challenge")

        identity = verify_google_token(
            credential,
            expected_nonce=nonce
        )

        with get_connection(db_path) as connection:

            cursor = connection.execute("""
                DELETE FROM login_challenges
                WHERE nonce_hash = ?
                AND binding_hash = ?
                AND expires_at > ?
            """, (
                hash_token(nonce),
                hash_token(binding),
                int(time.time())
            ))

            if cursor.rowcount != 1:
                raise AuthenticationError(
                    "Invalid or expired login challenge"
                )

        user = get_or_create_user(
            identity["google_sub"],
            identity["name"],
            identity["email"],
            replace_email=True,
            db_path=db_path
        )

        session = create_session(
            user["user_id"],
            db_path=db_path
        )

        revoke_session(
            old_token, db_path=db_path
        )

        return user, session


    @app.post("/auth/google")
    async def google_login(
        request: Request,
        response: Response
    ):

        require_origin(request)

        response.headers["Cache-Control"] = "no-store"

        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(
                400, "Invalid login request"
            )

        if not isinstance(payload, dict):
            raise HTTPException(
                400, "Invalid login request"
            )

        credential = payload.get("credential")
        nonce = payload.get("nonce")

        binding = (
            request.cookies.get(challenge_cookie_name(nonce))
            if valid_challenge(nonce)
            else None
        )

        if (
            not valid_challenge(nonce)
            or not valid_challenge(binding)
        ):
            raise HTTPException(
                401, "Invalid login challenge"
            )

        try:

            user, session = await run_in_threadpool(
                complete_login,
                credential,
                nonce,
                binding,
                request.cookies.get(cookie_name)
            )

        except AuthenticationError:
            raise HTTPException(
                401, "Authentication failed",
                headers={"Cache-Control": "no-store"}
            )

        except AuthenticationUnavailable:
            raise HTTPException(
                503, "Authentication temporarily unavailable",
                headers={"Cache-Control": "no-store"}
            )

        response.set_cookie(
            cookie_name,
            session["token"],
            max_age=max(
                0,
                session["expires_at"] - int(time.time())
            ),
            httponly=True,
            secure=secure_cookies,
            samesite=cookie_samesite,
            path="/"
        )

        response.delete_cookie(
            challenge_cookie_name(nonce),
            httponly=True,
            secure=secure_cookies,
            samesite=cookie_samesite,
            path="/auth"
        )

        return {
            "status": "authenticated",
            "user_id": user["user_id"],
            "name": user["name"],
            "email": user["email"]
        }
