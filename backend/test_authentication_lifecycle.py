import asyncio
import tempfile
import time
import unittest

from pathlib import Path
from threading import local
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from database import initialize_database, get_connection
from chat_repository import get_or_create_user
from session_repository import (
    initialize_sessions,
    create_session,
    revoke_session,
    validate_session,
    cleanup_sessions,
    maintain_sessions
)
from google_auth import (
    authenticate_google_user,
    get_google_request
)


class AuthenticationLifecycleTests(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

        self.db = Path(self.folder.name) / "test.db"

        initialize_database(self.db)
        initialize_sessions(self.db)

        self.user = get_or_create_user(
            "synthetic_user",
            "Test Farmer",
            "farmer@example.com",
            db_path=self.db
        )

    def test_unverified_email_cleared(self):
        with patch(
            "google_auth.verify_google_token",
            return_value={
                "google_sub": "synthetic_user",
                "name": "Test Farmer",
                "email": None
            }
        ):
            updated = authenticate_google_user(
                "synthetic_token",
                db_path=self.db
            )

        self.assertEqual(
            updated["user_id"],
            self.user["user_id"]
        )

        self.assertIsNone(updated["email"])

    def test_generic_update_preserves_email(self):
        updated = get_or_create_user(
            "synthetic_user",
            db_path=self.db
        )

        self.assertEqual(
            updated["email"], "farmer@example.com"
        )

    def test_periodic_cleanup(self):

        user_id = self.user["user_id"]

        active = create_session(user_id, db_path=self.db)
        expired = create_session(user_id, db_path=self.db)
        revoked = create_session(user_id, db_path=self.db)

        now = int(time.time())

        with get_connection(self.db) as connection:
            connection.execute(
                "UPDATE sessions SET created_at=?, expires_at=? WHERE session_id=?",
                (
                    now - 120,
                    now - 60,
                    expired["session_id"]
                )
            )

        revoke_session(
            revoked["token"], db_path=self.db
        )

        async def run_cleanup():
            stop = asyncio.Event()
            loop = asyncio.get_running_loop()

            def cleanup_and_stop(*, db_path=None):
                cleanup_sessions(db_path=db_path)
                loop.call_soon_threadsafe(stop.set)

            with patch(
                "session_repository.cleanup_sessions",
                side_effect=cleanup_and_stop
            ):
                await asyncio.wait_for(
                    maintain_sessions(
                        stop,
                        db_path=self.db,
                        interval=0.01
                    ),
                    timeout=5
                )

        asyncio.run(run_cleanup())

        with get_connection(self.db) as connection:
            rows = connection.execute(
                "SELECT session_id FROM sessions"
            ).fetchall()

        self.assertEqual(
            [row[0] for row in rows],
            [active["session_id"]]
        )

        self.assertIsNotNone(
            validate_session(
                active["token"], db_path=self.db
            )
        )

    def test_google_transport_reuse(self):

        with patch(
            "google_auth._transport_local",
            new=local()
        ), patch(
            "google_auth.Request",
            side_effect=lambda: object()
        ) as factory:

            first = get_google_request()

            self.assertIs(first, get_google_request())

            with ThreadPoolExecutor(max_workers=1) as pool:
                other = pool.submit(
                    get_google_request
                ).result()

            self.assertIsNot(first, other)
            self.assertEqual(factory.call_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
