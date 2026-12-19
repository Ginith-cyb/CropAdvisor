import tempfile
from pathlib import Path
from unittest.mock import patch

from database import initialize_database
from chat_repository import (
    get_or_create_user,
    create_conversation,
    add_message
)
from question_pipeline import prepare_chat_question

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"
    initialize_database(db)

    user1 = get_or_create_user(
        "test_farmer_1", db_path=db
    )["user_id"]

    user2 = get_or_create_user(
        "test_farmer_2", db_path=db
    )["user_id"]

    chat1 = create_conversation(
        user1, db_path=db
    )["conversation_id"]

    chat2 = create_conversation(
        user1, db_path=db
    )["conversation_id"]

    add_message(
        user1, chat1, "user",
        "My tomato leaves are turning yellow.",
        db_path=db
    )

    add_message(
        user1, chat1, "assistant",
        "Are the older leaves affected first?",
        db_path=db
    )

    def prepare(question, classification, chat=chat1):

        with patch(
            "question_pipeline.classify",
            return_value=classification
        ):
            return prepare_chat_question(
                user1, chat, question, db_path=db
            )

    def classified(intent, resolved, clarify=False):
        return {
            "status": "success",
            "language": "en",
            "intent": intent,
            "resolved_question": resolved,
            "needs_clarification": clarify
        }

    result = prepare(
        "Yes, what should I do?",
        classified(
            "crop_symptom",
            "My older tomato leaves are yellow."
        )
    )

    assert result["status"] == "matched"
    assert result["retrieved_ids"] == [
        "tomato_symptom_001"
    ]

    print("Contextual knowledge retrieval: PASS")

    assert len(result["history"]) == 2
    print("Conversation history preserved: PASS")

    assert len(result["sources"]) == 1
    print("Source references preserved: PASS")

    result = prepare(
        "Can I grow ragi instead?",
        classified(
            "crop_recommendation",
            "Can I grow ragi instead?"
        )
    )

    assert result["status"] == "no_knowledge"
    assert result["retrieved_ids"] == []
    print("Topic switching without stale retrieval: PASS")

    result = prepare(
        "Write a Java program.",
        classified(
            "unrelated",
            "Write a Java program."
        )
    )

    assert result["status"] == "unrelated"
    print("Unrelated question blocked: PASS")

    result = prepare(
        "What should I do?",
        classified(
            "general_agriculture",
            "What should I do?",
            True
        ),
        chat=chat2
    )

    assert result["status"] == "clarification_required"
    assert result["history"] == []
    print("Independent New Chat clarification: PASS")

    result = prepare(
        "Will it rain tomorrow?",
        classified(
            "weather",
            "Will it rain tomorrow?"
        )
    )

    assert result["status"] == "weather_required"
    print("Contextual weather routing: PASS")

    result = prepare(
        "What should I do?",
        {
            "status": "failed",
            "error": "HTTP 503"
        }
    )

    assert result["status"] == "fallback_required"
    print("API failure fallback routing: PASS")

    with patch("question_pipeline.classify") as mock:

        try:
            prepare_chat_question(
                user2, chat1,
                "Show previous messages",
                db_path=db
            )
            raise AssertionError("Unauthorized access")

        except PermissionError:
            mock.assert_not_called()

    print("Unauthorized access blocked before API call: PASS")

    print("\nTotal passed: 9/9")
