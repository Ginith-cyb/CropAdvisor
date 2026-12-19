import json

from database import get_connection
from report_schema import AgriculturalReport
from report_context import WeatherSnapshot, SourceReference


def initialize_report_storage(db_path=None):

    with get_connection(db_path) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS reports (
                message_id INTEGER PRIMARY KEY,
                original_language TEXT NOT NULL
                    CHECK(original_language IN ('en','ta','kn')),
                report_json TEXT NOT NULL,
                weather_json TEXT,
                sources_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(message_id)
                    REFERENCES messages(message_id)
                    ON DELETE CASCADE
            )
        """)


def save_report(
    user_id,
    message_id,
    report,
    original_language,
    *,
    weather=None,
    sources=None,
    db_path=None
):

    if original_language not in ("en", "ta", "kn"):
        raise ValueError("Unsupported language")

    report_data = AgriculturalReport.model_validate(report)

    weather_data = (
        WeatherSnapshot.model_validate(weather)
        .model_dump_json()
        if weather is not None else None
    )

    source_data = [
        SourceReference.model_validate(source)
        .model_dump(mode="json")
        for source in (sources or [])
    ]

    with get_connection(db_path) as conn:

        cursor = conn.execute("""
            INSERT INTO reports (
                message_id,
                original_language,
                report_json,
                weather_json,
                sources_json
            )
            SELECT m.message_id, ?, ?, ?, ?
            FROM messages m
            JOIN conversations c
                ON c.conversation_id = m.conversation_id
            WHERE m.message_id = ?
                AND c.user_id = ?
                AND m.role = 'assistant'
            ON CONFLICT(message_id) DO NOTHING
        """, (
            original_language,
            report_data.model_dump_json(),
            weather_data,
            json.dumps(source_data, ensure_ascii=False),
            message_id,
            user_id
        ))

        return cursor.rowcount == 1


def get_report(user_id, message_id, *, db_path=None):

    with get_connection(db_path) as conn:

        row = conn.execute("""
            SELECT r.*
            FROM reports r
            JOIN messages m
                ON m.message_id = r.message_id
            JOIN conversations c
                ON c.conversation_id = m.conversation_id
            WHERE r.message_id = ?
                AND c.user_id = ?
                AND m.role = 'assistant'
        """, (
            message_id,
            user_id
        )).fetchone()

        if row is None:
            return None

        return {
            "message_id": row["message_id"],
            "original_language": row["original_language"],
            "report": json.loads(row["report_json"]),
            "weather": (
                json.loads(row["weather_json"])
                if row["weather_json"] else None
            ),
            "sources": json.loads(row["sources_json"]),
            "created_at": row["created_at"]
        }
