import os
from functools import partial
from threading import local

from google.oauth2 import id_token
from google.auth.transport.requests import Request
from google.auth.exceptions import (
    GoogleAuthError,
    TransportError
)

from chat_repository import get_or_create_user


_transport_local = local()


def get_google_request():
    request = getattr(_transport_local, "request", None)

    if request is None:
        request = Request()
        _transport_local.request = request

    return request



class AuthenticationError(Exception):
    pass


class AuthenticationUnavailable(Exception):
    pass


def verify_google_token(token, *, expected_nonce=None):

    client_id = os.environ.get(
        "GOOGLE_CLIENT_ID", ""
    ).strip()

    if not client_id.endswith(
        ".apps.googleusercontent.com"
    ):
        raise AuthenticationUnavailable(
            "Google Client ID not configured"
        )

    if not isinstance(token, str) or not token.strip():
        raise AuthenticationError(
            "Missing identity token"
        )

    if len(token) > 16384:
        raise AuthenticationError(
            "Invalid identity token"
        )

    try:

        claims = id_token.verify_oauth2_token(
            token,
            partial(get_google_request(), timeout=10),
            audience=client_id
        )

    except TransportError as error:
        raise AuthenticationUnavailable(
            "Google verification temporarily unavailable"
        ) from error

    except (ValueError, GoogleAuthError) as error:
        raise AuthenticationError(
            "Invalid or expired identity token"
        ) from error

    if claims.get("iss") not in (
        "accounts.google.com",
        "https://accounts.google.com"
    ):
        raise AuthenticationError(
            "Invalid token issuer"
        )

    if expected_nonce is not None:
        if claims.get("nonce") != expected_nonce:
            raise AuthenticationError("Invalid login nonce")

    subject = claims.get("sub")

    if not isinstance(subject, str) or not subject.strip():
        raise AuthenticationError(
            "Invalid Google identity"
        )

    email = claims.get("email")

    if claims.get("email_verified") is not True:
        email = None

    return {
        "google_sub": subject,
        "name": claims.get("name"),
        "email": email
    }


def authenticate_google_user(token, *, db_path=None):

    identity = verify_google_token(token)

    return get_or_create_user(
        identity["google_sub"],
        identity["name"],
        identity["email"],
        replace_email=True,
        db_path=db_path
    )

