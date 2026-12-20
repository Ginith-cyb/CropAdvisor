import asyncio
import logging
import sqlite3

from starlette.concurrency import run_in_threadpool
from database import get_connection

SESSION_DURATION_SECONDS = 7 * 24 * 60 * 60


def initialize_sessions(db_path=None):

    with get_connection(db_path) as connection:

        connection.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (

                session_id TEXT PRIMARY KEY,

                user_id TEXT NOT NULL,

                token_hash TEXT NOT NULL UNIQUE
                    CHECK(length(token_hash) = 64),

                created_at INTEGER NOT NULL,

                expires_at INTEGER NOT NULL
                    CHECK(expires_at > created_at),

                revoked_at INTEGER,

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_user
            ON sessions(user_id);

            CREATE INDEX IF NOT EXISTS idx_sessions_expiry
            ON sessions(expires_at);
        """)


import time
import hashlib
import secrets

from uuid import uuid4


def hash_token(token):

    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def create_session(user_id, *, db_path=None):

    token = secrets.token_urlsafe(32)

    session_id = str(uuid4())

    now = int(time.time())

    expires_at = now + SESSION_DURATION_SECONDS

    with get_connection(db_path) as connection:

        connection.execute("""
            INSERT INTO sessions (
                session_id,
                user_id,
                token_hash,
                created_at,
                expires_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            session_id,
            user_id,
            hash_token(token),
            now,
            expires_at
        ))

    return {
        "session_id": session_id,
        "token": token,
        "expires_at": expires_at
    }


def validate_session(token, *, db_path=None):

    if not isinstance(token, str):
        return None

    if not token or len(token) > 256:
        return None

    now = int(time.time())

    with get_connection(db_path) as connection:

        row = connection.execute("""
            SELECT
                s.session_id,
                s.user_id,
                s.expires_at,
                u.name,
                u.email
            FROM sessions AS s
            JOIN users AS u
                ON s.user_id = u.user_id
            WHERE s.token_hash = ?
            AND s.expires_at > ?
            AND s.revoked_at IS NULL
        """, (
            hash_token(token),
            now
        )).fetchone()

        return dict(row) if row else None


def revoke_session(token, *, db_path=None):

    if not isinstance(token, str):
        return False

    if not token or len(token) > 256:
        return False

    now = int(time.time())

    with get_connection(db_path) as connection:

        cursor = connection.execute("""
            UPDATE sessions
            SET revoked_at = ?
            WHERE token_hash = ?
            AND revoked_at IS NULL
        """, (
            now,
            hash_token(token)
        ))

        return cursor.rowcount == 1


def revoke_all_sessions(user_id, *, db_path=None):

    now = int(time.time())

    with get_connection(db_path) as connection:

        cursor = connection.execute("""
            UPDATE sessions
            SET revoked_at = ?
            WHERE user_id = ?
            AND revoked_at IS NULL
        """, (
            now,
            user_id
        ))

        return cursor.rowcount


def cleanup_sessions(*, db_path=None):

    now = int(time.time())

    with get_connection(db_path) as connection:

        cursor = connection.execute("""
            DELETE FROM sessions
            WHERE expires_at <= ?
            OR revoked_at IS NOT NULL
        """, (now,))

        return cursor.rowcount


async def maintain_sessions(
    stop_event, *, db_path=None, interval=900
):
    if interval <= 0:
        raise ValueError("Invalid cleanup interval")

    while not stop_event.is_set():
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=interval
            )
            break

        except TimeoutError:
            try:
                await run_in_threadpool(
                    cleanup_sessions, db_path=db_path
                )
            except sqlite3.Error:
                logging.getLogger(__name__).warning(
                    "Periodic session cleanup unavailable"
                )
