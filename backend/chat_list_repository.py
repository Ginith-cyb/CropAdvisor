import base64
import json
import re

from datetime import datetime
from database import get_connection


def encode_chat_cursor(row):

    payload = [
        1,
        "chat-list",
        row["updated_at"],
        row["conversation_id"]
    ]

    return base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def decode_chat_cursor(cursor):

    if cursor is None:
        return None

    try:

        if len(cursor) > 512:
            raise ValueError()

        data = json.loads(
            base64.b64decode(
                cursor,
                altchars=b"-_",
                validate=True
            )
        )

        if not isinstance(data, list) or len(data) != 4:
            raise ValueError()

        version, category, timestamp, chat_id = data

        if version != 1 or category != "chat-list":
            raise ValueError()

        if not isinstance(timestamp, str):
            raise ValueError()

        if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z",
            timestamp
        ):
            raise ValueError()

        datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S.%fZ")

        if not isinstance(chat_id, str):
            raise ValueError()

        if not 1 <= len(chat_id) <= 128:
            raise ValueError()

        return timestamp, chat_id

    except (ValueError, TypeError, UnicodeError):
        raise ValueError("Invalid conversation cursor") from None


def list_chat_page(
    user_id,
    *,
    cursor=None,
    limit=50,
    db_path=None
):

    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid conversation limit")

    position = decode_chat_cursor(cursor)

    query = """
        SELECT conversation_id, title, created_at, updated_at
        FROM conversations
        WHERE user_id = ?
    """

    parameters = [user_id]

    if position is not None:

        query += """
            AND (updated_at, conversation_id) < (?, ?)
        """

        parameters.extend(position)

    query += """
        ORDER BY updated_at DESC, conversation_id DESC
        LIMIT ?
    """

    parameters.append(limit + 1)

    with get_connection(db_path) as conn:

        rows = conn.execute(query, parameters).fetchall()

    page = [dict(row) for row in rows[:limit]]

    return {
        "conversations": page,
        "next_cursor": (
            encode_chat_cursor(page[-1])
            if len(rows) > limit else None
        )
    }
