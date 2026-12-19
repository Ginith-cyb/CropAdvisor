import sqlite3
import tempfile
import time

from pathlib import Path
from database import initialize_database, get_connection
from session_repository import initialize_sessions
from chat_repository import get_or_create_user

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"

    initialize_database(db)
    initialize_sessions(db)
    initialize_sessions(db)

    with get_connection(db) as connection:

        table = connection.execute("""
            SELECT name FROM sqlite_master
            WHERE type = 'table'
            AND name = 'sessions'
        """).fetchone()

        assert table is not None

    print("Session database initialization: PASS")

    user = get_or_create_user(
        "test_farmer", db_path=db
    )["user_id"]

    now = int(time.time())

    with get_connection(db) as connection:

        connection.execute("""
            INSERT INTO sessions (
                session_id, user_id, token_hash,
                created_at, expires_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, ("session1", user, "a" * 64, now, now + 3600))

    print("Session record storage: PASS")

    for label, values in [
        (
            "Duplicate token hash rejected",
            ("session2", user, "a" * 64, now, now + 3600)
        ),
        (
            "Invalid user rejected",
            ("session3", "unknown-user", "b" * 64,
             now, now + 3600)
        ),
        (
            "Invalid expiry rejected",
            ("session4", user, "c" * 64, now, now - 1)
        ),
        (
            "Invalid token hash rejected",
            ("session5", user, "invalid", now, now + 3600)
        )
    ]:

        try:

            with get_connection(db) as connection:

                connection.execute("""
                    INSERT INTO sessions (
                        session_id, user_id, token_hash,
                        created_at, expires_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, values)

            raise AssertionError(label)

        except sqlite3.IntegrityError:
            print(label + ": PASS")

    with get_connection(db) as connection:

        connection.execute(
            "DELETE FROM users WHERE user_id = ?",
            (user,)
        )

        count = connection.execute(
            "SELECT COUNT(*) FROM sessions"
        ).fetchone()[0]

        assert count == 0

    print("Associated session deletion: PASS")

    print("\nTotal passed: 7/7")
