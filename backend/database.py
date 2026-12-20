import os
import sqlite3
from pathlib import Path
from contextlib import contextmanager

BASE_DIR = Path(__file__).resolve().parent

DB_PATH = Path(
    os.environ.get(
        "CROPADVISOR_DB_PATH",
        str(BASE_DIR / "data" / "cropadvisor.db")
    )
)

@contextmanager
def get_connection(db_path=None):
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        str(path),
        timeout=5.0
    )

    connection.row_factory = sqlite3.Row

    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")

        yield connection

        connection.commit()

    except Exception:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_database(db_path=None):

    with get_connection(db_path) as connection:

        connection.executescript("""
            BEGIN IMMEDIATE;

            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                google_sub TEXT NOT NULL UNIQUE,
                name TEXT,
                email TEXT,
                created_at TEXT NOT NULL DEFAULT (
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                )
            );

            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT 'New Chat',
                created_at TEXT NOT NULL DEFAULT (
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                ),
                updated_at TEXT NOT NULL DEFAULT (
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                ),

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS conversation_locations (
                conversation_id TEXT PRIMARY KEY
                    REFERENCES conversations(conversation_id)
                    ON DELETE CASCADE,

                latitude REAL NOT NULL
                    CHECK(latitude BETWEEN -90 AND 90),

                longitude REAL NOT NULL
                    CHECK(longitude BETWEEN -180 AND 180),

                label TEXT
                    CHECK(label IS NULL OR length(label) BETWEEN 1 AND 150),

                revision_token TEXT NOT NULL
                    CHECK(length(revision_token) = 32),

                confirmed_at TEXT NOT NULL DEFAULT (
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                )
            );

            CREATE TABLE IF NOT EXISTS messages (
                message_id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,

                role TEXT NOT NULL
                    CHECK(role IN ('user', 'assistant')),

                content TEXT NOT NULL
                    CHECK(length(trim(content)) > 0),

                language TEXT
                    CHECK(language IN ('en', 'ta', 'kn')),

                intent TEXT,

                created_at TEXT NOT NULL DEFAULT (
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                ),

                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(conversation_id)
                    ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS advisory_context (
                assistant_message_id INTEGER PRIMARY KEY
                    REFERENCES messages(message_id) ON DELETE CASCADE,
                user_message_id INTEGER NOT NULL UNIQUE
                    REFERENCES messages(message_id) ON DELETE CASCADE,
                advice TEXT NOT NULL,
                follow_up_question TEXT NOT NULL,
                sources_json TEXT NOT NULL,
                weather_json TEXT,
                weather_facts_json TEXT
            );

            CREATE TABLE IF NOT EXISTS chat_turn_receipts (
                conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
                request_id TEXT NOT NULL,
                payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64),
                assistant_message_id INTEGER NOT NULL UNIQUE REFERENCES messages(message_id) ON DELETE CASCADE,
                PRIMARY KEY(conversation_id, request_id)
            );

            CREATE TABLE IF NOT EXISTS conversation_memory (
                memory_id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL
                    CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL
                    CHECK(length(trim(content)) > 0),
                turn_kind TEXT NOT NULL
                    CHECK(turn_kind IN (
                        'clarification_required',
                        'location_confirmation_required',
                        'safety_fallback',
                        'emergency_medical',
                        'unrelated'
                    )),
                created_at TEXT NOT NULL DEFAULT (
                    strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
                ),
                FOREIGN KEY (conversation_id)
                    REFERENCES conversations(conversation_id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_conversations_user
            ON conversations(user_id, updated_at);

            CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, message_id);

            CREATE INDEX IF NOT EXISTS idx_conversation_memory_conv
            ON conversation_memory(conversation_id, created_at, memory_id);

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
            );

            CREATE TABLE IF NOT EXISTS sessions (

                session_id TEXT PRIMARY KEY,

                user_id TEXT NOT NULL,

                token_hash TEXT NOT NULL UNIQUE
                    CHECK(length(token_hash) = 64),

                created_at INTEGER NOT NULL,

                expires_at INTEGER NOT NULL
                    CHECK(expires_at > created_at),

                revoked_at INTEGER,

                FOREIGN KEY (user_id)
                    REFERENCES users(user_id)
                    ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_sessions_user
            ON sessions(user_id);

            CREATE INDEX IF NOT EXISTS idx_sessions_expiry
            ON sessions(expires_at);

            CREATE TABLE IF NOT EXISTS login_challenges (
                nonce_hash TEXT PRIMARY KEY,
                binding_hash TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );

            COMMIT;
        """)


def is_database_busy(error):
    error_code = getattr(error, "sqlite_errorcode", None)

    if isinstance(error_code, int):
        return (error_code & 0xFF) in (
            sqlite3.SQLITE_BUSY,
            sqlite3.SQLITE_LOCKED
        )

    message = str(error).strip().lower()

    return (
        message in (
            "database is locked",
            "database locked",
            "database is busy",
            "database table is locked",
            "database schema is locked"
        )
        or message.startswith("database table is locked:")
        or message.startswith("database schema is locked:")
    )
