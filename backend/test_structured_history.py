import tempfile
import json
import unittest

from pathlib import Path
from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from database import get_connection
from chat_repository import (
    get_or_create_user,
    create_conversation,
    add_message
)
from session_repository import create_session


class StructuredHistoryTests(unittest.TestCase):

    def test_history_and_ownership(self):

        with tempfile.TemporaryDirectory() as folder:

            db = Path(folder) / "test.db"

            app = create_app(
                db_path=db,
                frontend_origin="http://localhost:5173"
            )

            with TestClient(app) as client:

                owner = get_or_create_user(
                    "test_owner", db_path=db
                )["user_id"]

                outsider = get_or_create_user(
                    "test_outsider", db_path=db
                )["user_id"]

                chat = create_conversation(
                    owner, "Farm discussion", db_path=db
                )["conversation_id"]

                user_message = add_message(
                    owner, chat, "user",
                    "My brinjal fruits are small.",
                    "en", "crop_yield",
                    db_path=db
                )["message_id"]

                answer_message = add_message(
                    owner, chat, "assistant",
                    "Check soil moisture.",
                    "en", "crop_yield",
                    db_path=db
                )["message_id"]

                sources = [{
                    "source_name": "Synthetic test source",
                    "source_url": "https://example.com",
                    "internal_test_field": "must not be exposed"
                }]

                with get_connection(db) as connection:
                    connection.execute("""
                        INSERT INTO advisory_context (
                            assistant_message_id,
                            user_message_id,
                            advice,
                            follow_up_question,
                            sources_json
                        )
                        VALUES (?, ?, ?, ?, ?)
                    """, (
                        answer_message,
                        user_message,
                        "Check soil moisture.",
                        "Which variety are you growing?",
                        json.dumps(sources)
                    ))

                session = create_session(owner, db_path=db)

                client.cookies.set(
                    COOKIE_NAME, session["token"]
                )

                details = client.get(f"/chats/{chat}")

                self.assertEqual(details.status_code, 200)
                self.assertEqual(
                    details.json()["conversation_id"], chat
                )
                self.assertNotIn(
                    "user_id", details.json()
                )

                first = client.get(
                    f"/chats/{chat}/messages?limit=1"
                ).json()

                self.assertEqual(
                    first["next_after"], user_message
                )

                second = client.get(
                    f"/chats/{chat}/messages?after={user_message}"
                ).json()["messages"][0]

                self.assertEqual(
                    second["answer"]["advice"],
                    "Check soil moisture."
                )

                self.assertEqual(
                    second["answer"]["sources"][0]["source_name"],
                    "Synthetic test source"
                )

                self.assertNotIn(
                    "internal_test_field",
                    second["answer"]["sources"][0]
                )

                self.assertTrue(second["report_eligible"])

                other_session = create_session(
                    outsider, db_path=db
                )

                client.cookies.set(
                    COOKIE_NAME, other_session["token"]
                )

                self.assertEqual(
                    client.get(f"/chats/{chat}").status_code,
                    404
                )

                self.assertEqual(
                    client.get(
                        f"/chats/{chat}/messages"
                    ).status_code, 404
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
