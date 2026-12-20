import tempfile
import unittest

from pathlib import Path
from database import initialize_database, get_connection


class DatabaseInitializationTests(unittest.TestCase):

    def test_initialization_preserves_existing_records(self):

        with tempfile.TemporaryDirectory() as folder:

            db = Path(folder) / "test.db"

            initialize_database(db)

            with get_connection(db) as connection:

                connection.execute(
                    "INSERT INTO users (user_id, google_sub, name) VALUES (?, ?, ?)",
                    ("test_user", "test_google", "Test Farmer")
                )

                connection.execute(
                    "INSERT INTO conversations (conversation_id, user_id) VALUES (?, ?)",
                    ("test_chat", "test_user")
                )

                connection.execute(
                    "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
                    ("test_chat", "user", "My crops need help.")
                )

                before = [
                    tuple(row)
                    for row in connection.execute(
                        "SELECT * FROM messages"
                    )
                ]

            initialize_database(db)
            initialize_database(db)

            with get_connection(db) as connection:

                after = [
                    tuple(row)
                    for row in connection.execute(
                        "SELECT * FROM messages"
                    )
                ]

                self.assertEqual(before, after)

                self.assertEqual(
                    connection.execute(
                        "SELECT COUNT(*) FROM users"
                    ).fetchone()[0], 1
                )

                self.assertEqual(
                    connection.execute(
                        "SELECT COUNT(*) FROM conversations"
                    ).fetchone()[0], 1
                )

                self.assertEqual(
                    connection.execute(
                        "PRAGMA integrity_check"
                    ).fetchone()[0], "ok"
                )

                self.assertEqual(
                    connection.execute(
                        "PRAGMA foreign_key_check"
                    ).fetchall(), []
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
