import os
import tempfile
import unittest

from pathlib import Path
from http.cookies import SimpleCookie
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import create_app, COOKIE_NAME
from auth_login import challenge_cookie_name
from security_middleware import resolve_cookie_config


class CookieConfigurationTests(unittest.TestCase):

    def configuration(self, mode, secure="auto", same_site="lax"):
        return {
            "CROPADVISOR_ENV": mode,
            "CROPADVISOR_COOKIE_SECURE": secure,
            "CROPADVISOR_COOKIE_SAMESITE": same_site,
            "GEMINI_API_KEY": "synthetic_test_key",
            "GOOGLE_CLIENT_ID": "synthetic.apps.googleusercontent.com"
        }

    def check_cookie(self, response, name, secure, same_site, path):
        cookies = SimpleCookie()

        for header in response.headers.get_list("set-cookie"):
            cookies.load(header)

        self.assertIn(name, cookies)

        cookie = cookies[name]

        self.assertEqual(bool(cookie["secure"]), secure)
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"].lower(), same_site)
        self.assertEqual(cookie["path"], path)

    def test_local_and_production_login(self):

        cases = [
            (
                "development",
                "http://localhost:5173",
                "http://localhost:8000",
                False,
                "lax"
            ),
            (
                "production",
                "https://frontend.example",
                "https://api.frontend.example",
                True,
                "strict"
            )
        ]

        for mode, origin, base_url, secure, same_site in cases:

            with self.subTest(mode=mode):
                with tempfile.TemporaryDirectory() as folder:

                    with patch.dict(
                        os.environ,
                        self.configuration(mode, same_site=same_site)
                    ):

                        app = create_app(
                            db_path=Path(folder) / "test.db",
                            frontend_origin=origin
                        )

                        with TestClient(app, base_url=base_url) as client:

                            headers = {"Origin": origin}

                            challenge = client.post(
                                "/auth/challenge",
                                headers=headers
                            )

                            self.assertEqual(challenge.status_code, 200)

                            self.check_cookie(
                                challenge, challenge_cookie_name(challenge.json()["nonce"]),
                                secure, same_site, "/auth"
                            )

                            with patch(
                                "auth_login.verify_google_token",
                                return_value={
                                    "google_sub": "synthetic_user",
                                    "name": "Test Farmer",
                                    "email": "farmer@example.com"
                                }
                            ):

                                login = client.post(
                                    "/auth/google",
                                    headers=headers,
                                    json={
                                        "credential": "synthetic_token",
                                        "nonce": challenge.json()["nonce"]
                                    }
                                )

                            self.assertEqual(login.status_code, 200)

                            self.check_cookie(
                                login, COOKIE_NAME,
                                secure, same_site, "/"
                            )

                            self.assertEqual(
                                client.get("/auth/me").status_code, 200
                            )

                            logout = client.post(
                                "/auth/logout",
                                headers=headers
                            )

                            self.assertEqual(logout.status_code, 200)

                            self.check_cookie(
                                logout, COOKIE_NAME,
                                secure, same_site, "/"
                            )

                            self.assertEqual(
                                client.get("/auth/me").status_code, 401
                            )

    def test_insecure_production_rejected(self):
        with patch.dict(
            os.environ,
            self.configuration("production", secure="false")
        ):
            with self.assertRaises(RuntimeError):
                resolve_cookie_config("https://frontend.example")

    def test_insecure_remote_development_rejected(self):
        with patch.dict(
            os.environ,
            self.configuration("development")
        ):
            with self.assertRaises(RuntimeError):
                resolve_cookie_config("http://frontend.example")

    def test_unsupported_same_site_rejected(self):
        with patch.dict(
            os.environ,
            self.configuration("production", same_site="none")
        ):
            with self.assertRaises(RuntimeError):
                resolve_cookie_config("https://frontend.example")

    def test_invalid_frontend_origin_rejected(self):
        with patch.dict(
            os.environ,
            self.configuration("development")
        ):
            with self.assertRaises(RuntimeError):
                resolve_cookie_config("*")


if __name__ == "__main__":
    unittest.main(verbosity=2)
