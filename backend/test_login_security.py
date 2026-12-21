import tempfile

from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from auth_login import challenge_cookie_name
from database import get_connection
from session_repository import validate_session, hash_token

ORIGIN = "https://frontend.example"

HEADERS = {"Origin": ORIGIN}

CLAIMS = {
    "iss": "https://accounts.google.com",
    "sub": "test_google_farmer_001",
    "name": "Test Farmer",
    "email": "farmer@example.com",
    "email_verified": True
}

with patch.dict("os.environ", {
    "GOOGLE_CLIENT_ID": "cropadvisor-test.apps.googleusercontent.com"
}), tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"

    app = create_app(
        db_path=db,
        frontend_origin=ORIGIN,
        secure_cookies=True
    )

    with TestClient(
        app,
        base_url="https://testserver"
    ) as client:

        def challenge():

            response = client.post(
                "/auth/challenge",
                headers=HEADERS
            )

            assert response.status_code == 200

            return (
                response.json()["nonce"],
                response.cookies.get(challenge_cookie_name(response.json()["nonce"]))
            )

        def login(nonce, token_nonce=None, headers=None):

            claims = {
                **CLAIMS,
                "nonce": token_nonce if token_nonce is not None else nonce
            }

            with patch(
                "google_auth.id_token.verify_oauth2_token",
                return_value=claims
            ):

                return client.post(
                    "/auth/google",
                    json={
                        "credential": "simulated-google-token",
                        "nonce": nonce
                    },
                    headers=headers or HEADERS
                )

        response = client.post(
            "/auth/challenge",
            headers={"Origin": "https://untrusted.example"}
        )

        assert response.status_code == 403
        print("Untrusted challenge origin blocked: PASS")

        nonce, binding = challenge()

        assert len(nonce) == 43
        assert len(binding) == 43
        assert nonce != binding

        print("Random browser-bound challenge creation: PASS")

        response = login(
            nonce,
            token_nonce="incorrect-nonce"
        )

        assert response.status_code == 401

        print("Incorrect Google nonce rejected: PASS")

        response = login(
            nonce,
            headers={
                **HEADERS,
                "Cookie": challenge_cookie_name(nonce) + "=" + "x" * 43
            }
        )

        assert response.status_code == 401

        print("Incorrect browser binding rejected: PASS")

        response = login(
            nonce,
            headers={"Origin": "https://untrusted.example"}
        )

        assert response.status_code == 403

        print("Untrusted login origin blocked: PASS")

        response = login(nonce)

        assert response.status_code == 200
        assert response.json()["status"] == "authenticated"

        print("Valid Google login flow: PASS")

        cookies = response.headers.get_list("set-cookie")

        session_cookie = next(
            cookie for cookie in cookies
            if cookie.startswith(COOKIE_NAME + "=")
        )

        assert "httponly" in session_cookie.lower()
        assert "secure" in session_cookie.lower()
        assert "samesite=lax" in session_cookie.lower()

        print("Secure HttpOnly cookie attributes: PASS")

        token = response.cookies.get(COOKIE_NAME)

        assert token
        assert token not in response.text

        print("Session token not exposed in JSON: PASS")

        identity = validate_session(token, db_path=db)

        assert identity is not None

        response = client.get("/auth/me")

        assert response.status_code == 200
        assert response.json()["user_id"] == identity["user_id"]

        print("Authenticated account access: PASS")

        response = login(
            nonce,
            headers={
                **HEADERS,
                "Cookie": challenge_cookie_name(nonce) + "=" + binding
            }
        )

        assert response.status_code == 401

        print("Previously consumed login challenge rejected: PASS")

        expired_nonce, expired_binding = challenge()

        with get_connection(db) as connection:

            connection.execute("""
                UPDATE login_challenges
                SET expires_at = 0
                WHERE nonce_hash = ?
            """, (hash_token(expired_nonce),))

        response = login(expired_nonce)

        assert response.status_code == 401

        print("Expired login challenge rejected: PASS")

        response = client.post(
            "/auth/logout",
            headers=HEADERS
        )

        assert response.status_code == 200
        assert validate_session(token, db_path=db) is None

        print("Authenticated session logout: PASS")

        response = client.get("/auth/me")

        assert response.status_code == 401

        print("Logged-out account access blocked: PASS")

        print("\nTotal passed: 13/13")
