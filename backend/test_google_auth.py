import os
import tempfile

from pathlib import Path
from unittest.mock import patch
from google.auth.exceptions import TransportError

from database import initialize_database

from google_auth import (
    verify_google_token,
    authenticate_google_user,
    AuthenticationError,
    AuthenticationUnavailable
)

CLIENT_ID = "test-client.apps.googleusercontent.com"

valid_claims = {
    "iss": "https://accounts.google.com",
    "sub": "test_google_user_001",
    "aud": CLIENT_ID,
    "name": "Test Farmer",
    "email": "farmer@example.com",
    "email_verified": True
}


def expect_error(function, expected_error):
    try:
        function()
    except expected_error:
        return

    raise AssertionError("Expected exception not raised")


with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"

    initialize_database(db)

    with patch.dict(
        os.environ,
        {"GOOGLE_CLIENT_ID": CLIENT_ID}
    ):

        with patch(
            "google_auth.id_token.verify_oauth2_token",
            return_value=valid_claims
        ) as verifier:

            identity = verify_google_token("test-token")

            assert identity["google_sub"] == valid_claims["sub"]
            assert identity["email"] == valid_claims["email"]

            assert verifier.call_args.kwargs["audience"] == CLIENT_ID

            print("Valid identity and audience configuration: PASS")

            user1 = authenticate_google_user(
                "test-token", db_path=db
            )

            assert user1["google_sub"] == valid_claims["sub"]

            print("New user account creation: PASS")

            returning_user = authenticate_google_user(
                "test-token", db_path=db
            )

            assert returning_user["user_id"] == user1["user_id"]

            print("Returning user identification: PASS")

        with patch(
            "google_auth.id_token.verify_oauth2_token",
            return_value={
                **valid_claims,
                "sub": "test_google_user_002"
            }
        ):

            user2 = authenticate_google_user(
                "test-token", db_path=db
            )

            assert user2["user_id"] != user1["user_id"]

            print("Distinct Google identity isolation: PASS")

        for label, reason in [
            ("Invalid token", "Invalid signature"),
            ("Expired token", "Token expired"),
            ("Wrong audience", "Invalid audience")
        ]:

            with patch(
                "google_auth.id_token.verify_oauth2_token",
                side_effect=ValueError(reason)
            ):

                expect_error(
                    lambda: verify_google_token("test-token"),
                    AuthenticationError
                )

                print(label + " rejected: PASS")

        with patch(
            "google_auth.id_token.verify_oauth2_token",
            return_value={
                **valid_claims,
                "iss": "https://invalid.example.com"
            }
        ):

            expect_error(
                lambda: verify_google_token("test-token"),
                AuthenticationError
            )

            print("Invalid issuer rejected: PASS")

        with patch(
            "google_auth.id_token.verify_oauth2_token",
            return_value={
                **valid_claims,
                "sub": ""
            }
        ):

            expect_error(
                lambda: verify_google_token("test-token"),
                AuthenticationError
            )

            print("Missing Google subject rejected: PASS")

        with patch(
            "google_auth.id_token.verify_oauth2_token",
            return_value={
                **valid_claims,
                "email_verified": False
            }
        ):

            identity = verify_google_token("test-token")

            assert identity["email"] is None

            print("Unverified email excluded: PASS")

        with patch(
            "google_auth.id_token.verify_oauth2_token"
        ) as verifier:

            for invalid in ("", "   ", None, "x" * 16385):

                expect_error(
                    lambda: verify_google_token(invalid),
                    AuthenticationError
                )

            verifier.assert_not_called()

            print("Invalid token input validation: PASS")

        with patch(
            "google_auth.id_token.verify_oauth2_token",
            side_effect=TransportError("Network unavailable")
        ):

            expect_error(
                lambda: verify_google_token("test-token"),
                AuthenticationUnavailable
            )

            print("Google service failure handling: PASS")

        with patch.dict(
            os.environ,
            {"GOOGLE_CLIENT_ID": ""}
        ):

            expect_error(
                lambda: verify_google_token("test-token"),
                AuthenticationUnavailable
            )

            print("Missing Client ID configuration rejected: PASS")

    print("\nTotal passed: 13/13")
