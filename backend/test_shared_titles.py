import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from chat_titles import format_chat_title
from database import initialize_database

from chat_repository import (
    get_or_create_user,
    create_conversation,
    get_conversation,
    add_message
)

from chat_service import answer_chat_question


class SharedTitleTests(unittest.TestCase):

    def test_whitespace_normalization(self):

        self.assertEqual(
            format_chat_title("  My \n tomato   plants  "),
            "My tomato plants"
        )

    def test_empty_title(self):

        self.assertEqual(
            format_chat_title("   "), "New Chat"
        )

    def test_exact_character_limit(self):

        text = "a" * 60

        self.assertEqual(format_chat_title(text), text)

    def test_truncation(self):

        result = format_chat_title("a" * 100)

        self.assertEqual(len(result), 60)
        self.assertTrue(result.endswith("\u2026"))

    def test_repository_and_service_consistency(self):

        with tempfile.TemporaryDirectory() as folder:

            db = Path(folder) / "test.db"

            initialize_database(db)

            user = get_or_create_user(
                "synthetic_farmer", db_path=db
            )["user_id"]

            first = create_conversation(
                user, db_path=db
            )["conversation_id"]

            second = create_conversation(
                user, db_path=db
            )["conversation_id"]

            question = (
                "My tomato leaves are turning yellow. "
                "What should I do to protect my plants?"
            )

            add_message(
                user, first, "user", question, db_path=db
            )

            classification = {
                "status": "success",
                "language": "en",
                "intent": "crop_symptom",
                "resolved_question": question,
                "needs_clarification": False
            }

            answer = {
                "status": "success",
                "language": "en",
                "intent": "crop_symptom",
                "advice": "Check actual field conditions.",
                "follow_up_question": "When did it begin?"
            }

            with patch(
                "question_pipeline.classify",
                return_value=classification
            ), patch(
                "chat_service.generate_answer",
                return_value=answer
            ):

                result = answer_chat_question(
                    user, second, question, db_path=db
                )

            self.assertEqual(result["status"], "success")

            first_title = get_conversation(
                user, first, db_path=db
            )["title"]

            second_title = get_conversation(
                user, second, db_path=db
            )["title"]

            self.assertEqual(first_title, second_title)
            self.assertEqual(
                first_title, format_chat_title(question)
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
