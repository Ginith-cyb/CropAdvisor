import base64
import json
import re

from datetime import datetime
from urllib.parse import urlsplit

from database import get_connection
from report_context import WeatherSnapshot


MAX_ID = 9223372036854775807

SOURCE_FIELDS = (
    "entry_id",
    "source_name",
    "source_url",
    "source_attribution",
    "review_status",
    "last_verified"
)


def encode_cursor(conversation_id, row):

    data = [
        1,
        conversation_id,
        row["created_at"],
        row["source_kind"],
        row["row_id"]
    ]

    return base64.urlsafe_b64encode(
        json.dumps(data, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")


def decode_cursor(cursor, conversation_id):

    if cursor is None:
        return "", -1, 0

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

        if not isinstance(data, list) or len(data) != 5:
            raise ValueError()

        version, chat, timestamp, kind, row_id = data

        if version != 1 or chat != conversation_id:
            raise ValueError()

        if not isinstance(timestamp, str):
            raise ValueError()

        if not re.fullmatch(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z",
            timestamp
        ):
            raise ValueError()

        datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S.%fZ")

        if type(kind) is not int or kind not in (0, 1):
            raise ValueError()

        if type(row_id) is not int or not 1 <= row_id <= MAX_ID:
            raise ValueError()

        return timestamp, kind, row_id

    except (ValueError, TypeError, UnicodeError):
        raise ValueError("Invalid history cursor") from None


def public_sources(raw):

    try:
        data = json.loads(raw)

        if not isinstance(data, list):
            raise ValueError()

    except (ValueError, TypeError):
        return [], True

    sources = []
    incomplete = False

    for item in data:

        if not isinstance(item, dict):
            incomplete = True
            continue

        source = {
            key: item[key]
            for key in SOURCE_FIELDS
            if isinstance(item.get(key), str)
        }

        try:
            url = urlsplit(source.get("source_url", ""))

            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.username is not None
                or not source.get("source_name")
            ):
                raise ValueError()

        except ValueError:
            incomplete = True
            continue

        sources.append(source)

    return sources, incomplete


def format_entry(row):

    row = dict(row)

    memory = row["source_kind"] == 1
    kind = "memory" if memory else "message"

    entry = {
        "entry_id": f"{kind}:{row['row_id']}",
        "entry_type": kind,
        "message_id": None if memory else row["row_id"],
        "memory_id": row["row_id"] if memory else None,
        "role": row["role"],
        "content": row["content"],
        "language": row["language"],
        "intent": row["intent"],
        "turn_kind": row["turn_kind"],
        "created_at": row["created_at"],
        "report_eligible": bool(row["report_eligible"]),
        "report_ready": bool(row["report_ready"])
    }

    if row["advice"] is not None:

        sources, incomplete = public_sources(
            row["sources_json"]
        )

        entry["answer"] = {
            "advice": row["advice"],
            "follow_up_question": row["follow_up_question"],
            "language": row["language"],
            "intent": row["intent"],
            "sources": sources
        }

        if incomplete:
            entry["source_metadata_unavailable"] = True

    if row["weather_json"] is not None:

        try:
            snapshot = WeatherSnapshot.model_validate_json(
                row["weather_json"]
            )

            entry["weather_snapshot"] = {
                "source": "Open-Meteo",
                "historical": True,
                "data": snapshot.model_dump(mode="json")
            }

        except (ValueError, TypeError):
            entry["weather_snapshot_unavailable"] = True

    return entry


def get_history(
    user_id,
    conversation_id,
    *,
    cursor=None,
    limit=50,
    db_path=None
):

    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid history limit")

    with get_connection(db_path) as conn:

        conn.execute("BEGIN")

        owner = conn.execute(
            """
            SELECT 1 FROM conversations
            WHERE conversation_id = ? AND user_id = ?
            """,
            (conversation_id, user_id)
        ).fetchone()

        if owner is None:
            raise PermissionError("Conversation not accessible")

        timestamp, kind, row_id = decode_cursor(
            cursor, conversation_id
        )

        rows = conn.execute("""
            WITH timeline AS (

                SELECT
                    m.message_id AS row_id,
                    0 AS source_kind,
                    m.role,
                    m.content,
                    m.language,
                    m.intent,
                    NULL AS turn_kind,
                    m.created_at,
                    a.advice,
                    a.follow_up_question,
                    a.sources_json,
                    a.weather_json,

                    CASE WHEN a.assistant_message_id IS NULL
                         THEN 0 ELSE 1
                    END AS report_eligible,

                    CASE WHEN r.message_id IS NULL
                         THEN 0 ELSE 1
                    END AS report_ready

                FROM messages m

                LEFT JOIN advisory_context a
                    ON a.assistant_message_id = m.message_id

                LEFT JOIN reports r
                    ON r.message_id = m.message_id

                WHERE m.conversation_id = ?

                UNION ALL

                SELECT
                    memory_id,
                    1,
                    role,
                    content,
                    NULL,
                    NULL,
                    turn_kind,
                    created_at,
                    NULL,
                    NULL,
                    NULL,
                    NULL,
                    0,
                    0

                FROM conversation_memory
                WHERE conversation_id = ?
            )

            SELECT * FROM timeline

            WHERE (created_at, source_kind, row_id) > (?, ?, ?)

            ORDER BY created_at, source_kind, row_id

            LIMIT ?
        """, (
            conversation_id,
            conversation_id,
            timestamp,
            kind,
            row_id,
            limit + 1
        )).fetchall()

    page = rows[:limit]

    return {
        "entries": [format_entry(row) for row in page],
        "next_cursor": (
            encode_cursor(conversation_id, page[-1])
            if len(rows) > limit else None
        )
    }
