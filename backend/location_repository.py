import base64
import hashlib
import hmac
import json
import secrets
import time
import unicodedata

from uuid import uuid4

from database import get_connection
from weather_service import validate_coordinates


def clean_label(value):

    if not isinstance(value, str):
        return None

    if any(
        unicodedata.category(char).startswith("C")
        for char in value
    ):
        return None

    value = " ".join(value.split())[:150].strip()

    return value or None


class LocationTokens:

    def __init__(self):
        self.secret = secrets.token_bytes(32)

    def signature(self, owner, payload):

        return hmac.new(
            self.secret,
            owner.encode("utf-8") + b"\x00" + payload,
            hashlib.sha256
        ).hexdigest()

    def issue(self, owner, candidate):

        label = clean_label(candidate.get("label"))

        if label is None:
            return None

        lat = candidate["latitude"]
        lon = candidate["longitude"]

        validate_coordinates(lat, lon)

        data = [
            1,
            int(time.time()) + 600,
            float(lat),
            float(lon),
            label
        ]

        payload = base64.urlsafe_b64encode(
            json.dumps(
                data, ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False
            ).encode("utf-8")
        )

        return (
            payload.decode("ascii") + "." +
            self.signature(owner, payload)
        )

    def verify(self, owner, token, latitude, longitude):

        try:

            if not isinstance(token, str) or len(token) > 2048:
                raise ValueError()

            body, signature = token.split(".")

            payload = body.encode("ascii")

            if not hmac.compare_digest(
                signature,
                self.signature(owner, payload)
            ):
                raise ValueError()

            data = json.loads(
                base64.b64decode(
                    payload,
                    altchars=b"-_",
                    validate=True
                )
            )

            if not isinstance(data, list) or len(data) != 5:
                raise ValueError()

            version, expiry, lat, lon, label = data

            if version != 1 or type(expiry) is not int:
                raise ValueError()

            if expiry <= int(time.time()):
                raise ValueError()

            validate_coordinates(lat, lon)

            if (
                float(lat) != float(latitude)
                or float(lon) != float(longitude)
            ):
                raise ValueError()

            if clean_label(label) != label:
                raise ValueError()

            return label

        except (ValueError, TypeError, KeyError, UnicodeError):
            raise ValueError("Invalid or expired location selection") from None


def require_owner(conn, owner, conversation_id):

    if conn.execute(
        """
        SELECT 1 FROM conversations
        WHERE conversation_id = ? AND user_id = ?
        """,
        (conversation_id, owner)
    ).fetchone() is None:

        raise PermissionError("Conversation not accessible")


def read_location(conn, conversation_id):

    row = conn.execute("""
        SELECT latitude, longitude, label, confirmed_at
        FROM conversation_locations
        WHERE conversation_id = ?
    """, (conversation_id,)).fetchone()

    if row is None:
        return None

    return {
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "label": row["label"],
        "confirmed": True,
        "confirmed_at": row["confirmed_at"]
    }


def get_location(owner, conversation_id, *, db_path=None):

    with get_connection(db_path) as conn:

        conn.execute("BEGIN")
        require_owner(conn, owner, conversation_id)

        return read_location(conn, conversation_id)


def save_location(
    owner,
    conversation_id,
    latitude,
    longitude,
    *,
    confirmed,
    label=None,
    db_path=None
):

    if confirmed is not True:
        raise ValueError("Confirmation required")

    validate_coordinates(latitude, longitude)

    label = clean_label(label)

    with get_connection(db_path) as conn:

        conn.execute("BEGIN IMMEDIATE")
        require_owner(conn, owner, conversation_id)

        conn.execute("""
            INSERT INTO conversation_locations (
                conversation_id,
                latitude,
                longitude,
                label,
                revision_token
            )
            VALUES (?, ?, ?, ?, ?)

            ON CONFLICT(conversation_id) DO UPDATE SET
                latitude = excluded.latitude,
                longitude = excluded.longitude,
                label = excluded.label,
                revision_token = excluded.revision_token,
                confirmed_at =
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
        """, (
            conversation_id,
            float(latitude),
            float(longitude),
            label,
            uuid4().hex
        ))

        return read_location(conn, conversation_id)


def clear_location(owner, conversation_id, *, db_path=None):

    with get_connection(db_path) as conn:

        conn.execute("BEGIN IMMEDIATE")
        require_owner(conn, owner, conversation_id)

        conn.execute("""
            DELETE FROM conversation_locations
            WHERE conversation_id = ?
        """, (conversation_id,))
