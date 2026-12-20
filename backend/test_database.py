import tempfile
from pathlib import Path
from database import initialize_database, get_connection

with tempfile.TemporaryDirectory() as folder:

    db_path = Path(folder) / "test.db"

    initialize_database(db_path)
    initialize_database(db_path)

    with get_connection(db_path) as connection:

        tables = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' "
                "ORDER BY name"
            )
        ]

        foreign_keys = connection.execute(
            "PRAGMA foreign_keys"
        ).fetchone()[0]

        print("Database tables:", tables)
        print("Foreign keys enabled:", foreign_keys)

        assert tables == [
            "advisory_context",
            "chat_turn_receipts",
            "conversation_locations",
            "conversation_memory",
            "conversations",
            "login_challenges",
            "messages",
            "reports",
            "sessions",
            "users"
        ]

        assert foreign_keys == 1

        print("Database integrity:", connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0])

        print("Initialization test: PASS")
