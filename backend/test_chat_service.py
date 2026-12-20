import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import patch

from database import initialize_database, get_connection

from chat_repository import (
    get_or_create_user,
    create_conversation,
    get_conversation,
    list_messages,
    delete_conversation
)

from chat_service import answer_chat_question

classification = {
    "status": "success",
    "language": "en",
    "intent": "crop_symptom",
    "resolved_question": "My tomato leaves are yellow.",
    "needs_clarification": False
}

answer = {
    "status": "success",
    "language": "en",
    "intent": "crop_symptom",
    "advice": "Check the affected leaves and soil moisture.",
    "follow_up_question": "Are older leaves affected first?"
}

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"
    initialize_database(db)

    user1 = get_or_create_user(
        "test_farmer_1", db_path=db
    )["user_id"]

    user2 = get_or_create_user(
        "test_farmer_2", db_path=db
    )["user_id"]

    def new_chat():
        return create_conversation(
            user1, db_path=db
        )["conversation_id"]

    def ask(chat, response=answer):

        with patch(
            "question_pipeline.classify",
            return_value=classification
        ), patch(
            "chat_service.generate_answer",
            return_value=response
        ):
            return answer_chat_question(
                user1, chat,
                "My tomato leaves are yellow.",
                db_path=db
            )

    chat = new_chat()

    result = ask(chat)

    assert result["messages_saved"] == 2

    messages = list_messages(
        user1, chat, db_path=db
    )

    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[1]["role"] == "assistant"

    print("Complete conversation storage: PASS")

    initialize_database(db)

    assert list_messages(
        user1, chat, db_path=db
    ) == messages

    print("Persistent conversation recovery: PASS")

    assert get_conversation(
        user1, chat, db_path=db
    )["title"] != "New Chat"

    print("Automatic title generation: PASS")

    failed_chat = new_chat()

    # Simulate a failure where no safe offline recovery is available.
    with patch(
        "offline_guidance.generate_offline_guidance",
        return_value=None
    ):
        result = ask(failed_chat, {
            "status": "generation_failed",
            "error": "HTTP 503"
        })

    assert result["status"] == "generation_failed"
    assert result["report_eligible"] is False

    assert result["messages_saved"] == 0

    assert list_messages(
        user1, failed_chat, db_path=db
    ) == []

    print("Generation failure does not save incomplete turn: PASS")

    with patch(
        "question_pipeline.classify"
    ) as classifier, patch(
        "chat_service.generate_answer"
    ) as generator:

        try:
            answer_chat_question(
                user2, chat,
                "Show previous messages",
                db_path=db
            )
            raise AssertionError("Unauthorized access")

        except PermissionError:
            classifier.assert_not_called()
            generator.assert_not_called()

    print("Unauthorized access blocked before API calls: PASS")

    rollback_chat = new_chat()

    with get_connection(db) as connection:

        connection.execute("""
            CREATE TRIGGER simulate_write_failure
            BEFORE INSERT ON messages
            WHEN NEW.role = 'assistant'
            BEGIN
                SELECT RAISE(ABORT, 'Simulated failure');
            END
        """)

    try:
        ask(rollback_chat)
        raise AssertionError("Expected database failure")

    except sqlite3.IntegrityError:
        pass

    assert list_messages(
        user1, rollback_chat, db_path=db
    ) == []

    assert get_conversation(
        user1, rollback_chat, db_path=db
    )["title"] == "New Chat"

    print("Atomic transaction rollback: PASS")

    with get_connection(db) as connection:

        connection.execute(
            "DROP TRIGGER simulate_write_failure"
        )

    delete_conversation(
        user1, chat, db_path=db
    )

    assert get_conversation(
        user1, chat, db_path=db
    ) is None

    with get_connection(db) as connection:

        count = connection.execute("""
            SELECT COUNT(*) FROM messages
            WHERE conversation_id = ?
        """, (chat,)).fetchone()[0]

        assert count == 0

    print("Conversation and associated message deletion: PASS")

    print("\nTotal passed: 7/7")
