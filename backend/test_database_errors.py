import sqlite3
import tempfile
import unittest

from pathlib import Path
from contextlib import closing
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import create_app
from database import initialize_database, is_database_busy


class DatabaseErrorTests(unittest.TestCase):

    def test_real_database_lock(self):

        with tempfile.TemporaryDirectory() as folder:

            db = Path(folder) / "test.db"

            initialize_database(db)

            with closing(sqlite3.connect(db)) as writer:
                writer.execute("BEGIN EXCLUSIVE")

                try:
                    with closing(sqlite3.connect(
                        db, timeout=0.01
                    )) as reader:

                        with self.assertRaises(
                            sqlite3.OperationalError
                        ) as result:

                            reader.execute(
                                "SELECT * FROM users"
                            ).fetchall()

                        self.assertTrue(
                            is_database_busy(result.exception)
                        )
                finally:
                    writer.rollback()

    def test_api_busy_response(self):

        with tempfile.TemporaryDirectory() as folder:

            app = create_app(
                db_path=Path(folder) / "test.db",
                frontend_origin="http://localhost:5173"
            )

            with TestClient(app) as client:

                with patch(
                    "app.validate_session",
                    side_effect=sqlite3.OperationalError(
                        "database is locked"
                    )
                ):
                    response = client.get("/auth/me")

                self.assertEqual(response.status_code, 503)
                self.assertEqual(
                    response.headers["Retry-After"], "2"
                )

    def test_permanent_error_hidden(self):

        with tempfile.TemporaryDirectory() as folder:

            app = create_app(
                db_path=Path(folder) / "test.db",
                frontend_origin="http://localhost:5173"
            )

            with TestClient(app) as client:

                with patch(
                    "app.validate_session",
                    side_effect=sqlite3.OperationalError(
                        "no such table: private_test_table"
                    )
                ):
                    response = client.get("/auth/me")

                self.assertEqual(response.status_code, 500)
                self.assertNotIn(
                    "private_test_table", response.text
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
