import os
import sqlite3
import logging
import asyncio

from contextlib import asynccontextmanager

from environment_config import load_backend_environment

load_backend_environment()

from fastapi import FastAPI, Request, Response, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from starlette.responses import JSONResponse
from security_middleware import SecurityMiddleware, RateLimits, resolve_cookie_config

from database import initialize_database, is_database_busy
from auth_login import register_login_routes

from session_repository import (
    validate_session,
    revoke_session,
    revoke_all_sessions,
    cleanup_sessions,
    maintain_sessions
)

COOKIE_NAME = "cropadvisor_session"


def create_app(
    *,
    db_path=None,
    frontend_origin=None,
    secure_cookies=None
):

    origin = frontend_origin or os.environ.get(
        "FRONTEND_ORIGIN",
        "http://localhost:5173"
    )

    secure_cookies, cookie_samesite = resolve_cookie_config(origin, secure_cookies)

    @asynccontextmanager
    async def lifespan(app):

        initialize_database(db_path)
        cleanup_sessions(db_path=db_path)

        stop_event = asyncio.Event()

        maintenance = asyncio.create_task(
            maintain_sessions(stop_event, db_path=db_path)
        )

        try:
            yield
        finally:
            stop_event.set()
            await maintenance

    app = FastAPI(
        title="CropAdvisor API",
        version="0.1.0",
        lifespan=lifespan
    )

    from work_capacity import WorkCapacity, WorkCapacityMiddleware

    app.state.work_capacity = WorkCapacity()

    app.add_middleware(
        WorkCapacityMiddleware,
        limiter=app.state.work_capacity
    )

    app.state.security_limits = RateLimits()
    app.add_middleware(SecurityMiddleware, limits=app.state.security_limits)

    @app.exception_handler(sqlite3.OperationalError)
    async def database_error(request, error):

        if is_database_busy(error):
            return JSONResponse(
                {"detail": "Service temporarily busy; please retry"},
                status_code=503,
                headers={
                    "Retry-After": "2",
                    "Cache-Control": "no-store"
                }
            )

        logging.getLogger(__name__).error(
            "Database operation failed; SQLite code=%s",
            getattr(error, "sqlite_errorcode", None)
        )

        return JSONResponse(
            {"detail": "Database operation failed"},
            status_code=500,
            headers={"Cache-Control": "no-store"}
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-CSRF-Token"]
    )

    def require_user(request):

        token = request.cookies.get(COOKIE_NAME)

        identity = validate_session(
            token, db_path=db_path
        )

        if identity is None:

            raise HTTPException(
                status_code=401,
                detail="Authentication required",
                headers={"Cache-Control": "no-store"}
            )

        return identity

    def require_origin(request):

        if request.headers.get("origin") != origin:

            raise HTTPException(
                status_code=403,
                detail="Untrusted request origin"
            )

    def clear_cookie(response):

        response.delete_cookie(
            COOKIE_NAME,
            path="/",
            httponly=True,
            secure=secure_cookies,
            samesite=cookie_samesite
        )

        response.headers["Cache-Control"] = "no-store"

    @app.get("/health")
    def health():

        return {
            "status": "healthy",
            "service": "CropAdvisor Backend"
        }

    @app.get("/auth/me")
    def current_user(
        request: Request,
        response: Response
    ):

        identity = require_user(request)

        response.headers["Cache-Control"] = "no-store"

        return {
            "user_id": identity["user_id"],
            "name": identity["name"],
            "email": identity["email"],
            "session_expires_at": identity["expires_at"]
        }

    @app.post("/auth/logout")
    def logout(
        request: Request,
        response: Response
    ):

        require_origin(request)

        token = request.cookies.get(COOKIE_NAME)

        revoke_session(token, db_path=db_path)

        clear_cookie(response)

        return {"status": "logged_out"}

    @app.post("/auth/logout-all")
    def logout_all(
        request: Request,
        response: Response
    ):

        require_origin(request)

        identity = require_user(request)

        revoke_all_sessions(
            identity["user_id"],
            db_path=db_path
        )

        clear_cookie(response)

        return {"status": "all_sessions_revoked"}

    register_login_routes(app, db_path, require_origin, secure_cookies, COOKIE_NAME, cookie_samesite=cookie_samesite)

    from report_api import register_report_routes
    register_report_routes(app, require_user, db_path)
    from advisory_api import register_advisory_routes
    register_advisory_routes(app, require_user, require_origin, db_path)

    return app


app = create_app()

