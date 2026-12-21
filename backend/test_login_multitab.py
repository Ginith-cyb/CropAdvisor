import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME

from auth_login import (
    challenge_cookie_name,
    MAX_PENDING_CHALLENGES
)

from database import get_connection
from session_repository import validate_session


ORIGIN = "https://frontend.example"

IDENTITY = {
    "google_sub": "synthetic_multitab_farmer",
    "name": "Synthetic Farmer",
    "email": "farmer@example.com"
}


class MultitabAuthenticationTests(unittest.TestCase):

    def setUp(self):

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        self.db = Path(folder.name) / "test.db"

        app = create_app(
            db_path=self.db,
            frontend_origin=ORIGIN,
            secure_cookies=True
        )

        self.client = TestClient(
            app, base_url="https://testserver"
        )

        self.client.__enter__()

        self.addCleanup(
            self.client.__exit__, None, None, None
        )

        self.client.headers.update({"Origin": ORIGIN})

    def challenge(self):

        response = self.client.post("/auth/challenge")

        self.assertEqual(response.status_code, 200)

        nonce = response.json()["nonce"]

        binding = response.cookies.get(
            challenge_cookie_name(nonce)
        )

        self.assertEqual(len(nonce), 43)
        self.assertEqual(len(binding), 43)

        return nonce, binding

    def login(self, nonce, headers=None):

        return self.client.post(
            "/auth/google",
            headers=headers,
            json={
                "nonce": nonce,
                "credential": "synthetic-token"
            }
        )

    def test_independent_login_challenges(self):

        first, binding_first = self.challenge()
        second, binding_second = self.challenge()

        self.assertNotEqual(first, second)
        self.assertNotEqual(binding_first, binding_second)

        with patch(
            "auth_login.verify_google_token",
            return_value=IDENTITY
        ) as verify:

            login_first = self.login(first)

            self.assertEqual(login_first.status_code, 200)

            old_session = login_first.cookies.get(
                COOKIE_NAME
            )

            self.assertIsNone(
                self.client.cookies.get(
                    challenge_cookie_name(first)
                )
            )

            self.assertEqual(
                self.client.cookies.get(
                    challenge_cookie_name(second)
                ),
                binding_second
            )

            login_second = self.login(second)

            self.assertEqual(login_second.status_code, 200)
            self.assertEqual(verify.call_count, 2)

            self.assertIsNone(
                validate_session(
                    old_session, db_path=self.db
                )
            )

    def test_cross_challenge_binding_rejected(self):

        first, _ = self.challenge()
        _, second_binding = self.challenge()

        with patch(
            "auth_login.verify_google_token"
        ) as verify:

            result = self.login(
                first,
                headers={
                    "Origin": ORIGIN,
                    "Cookie": (
                        challenge_cookie_name(first)
                        + "=" + second_binding
                    )
                }
            )

            self.assertEqual(result.status_code, 401)
            verify.assert_not_called()

    def test_consumed_challenge_cannot_be_replayed(self):

        nonce, binding = self.challenge()

        with patch(
            "auth_login.verify_google_token",
            return_value=IDENTITY
        ) as verify:

            self.assertEqual(
                self.login(nonce).status_code, 200
            )

            result = self.login(
                nonce,
                headers={
                    "Origin": ORIGIN,
                    "Cookie": (
                        challenge_cookie_name(nonce)
                        + "=" + binding
                    )
                }
            )

            self.assertEqual(result.status_code, 401)
            self.assertEqual(verify.call_count, 1)

    def test_pending_challenge_limit(self):

        nonces = [
            self.challenge()[0]
            for _ in range(MAX_PENDING_CHALLENGES)
        ]

        response = self.client.post("/auth/challenge")

        self.assertEqual(response.status_code, 429)
        self.assertIn("retry-after", response.headers)

        with get_connection(self.db) as conn:

            count = conn.execute(
                "SELECT COUNT(*) FROM login_challenges"
            ).fetchone()[0]

        self.assertEqual(count, MAX_PENDING_CHALLENGES)

        with patch(
            "auth_login.verify_google_token",
            return_value=IDENTITY
        ):

            self.assertEqual(
                self.login(nonces[0]).status_code, 200
            )

        self.challenge()


if __name__ == "__main__":
    unittest.main(verbosity=2)
