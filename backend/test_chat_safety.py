import json
import tempfile
import httpx

from pathlib import Path
from unittest.mock import patch

from database import initialize_database, get_connection
from chat_service import answer_chat_question
from safe_fallback import get_safe_fallback

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "safety_test.db"

    initialize_database(db)

    with get_connection(db) as conn:

        conn.execute("""
            INSERT INTO users (
                user_id, google_sub, name
            )
            VALUES (?, ?, ?)
        """, ("user_a", "test_google_a", "Test Farmer"))

        conn.execute("""
            INSERT INTO conversations (
                conversation_id, user_id, title
            )
            VALUES (?, ?, ?)
        """, ("chat_a", "user_a", "New Chat"))

    unsafe_text = "Synthetic test quantity: 10 grams."

    mock_response = httpx.Response(
        200,
        request=httpx.Request(
            "POST", "https://example.org"
        ),
        json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "advice": unsafe_text,
                            "follow_up_question":
                                "When did the problem begin?"
                        })
                    }]
                }
            }]
        }
    )

    for language in ("en", "ta", "kn"):

        prepared = {
            "status": "matched",
            "language": language,
            "intent": "crop_symptom",
            "question": "Synthetic crop question",
            "resolved_question": "Synthetic crop question",
            "history": [],
            "knowledge_context": "Synthetic reference",
            "sources": []
        }

        with patch(
            "chat_service.prepare_chat_question",
            return_value=prepared
        ), patch(
            "answer_generator.httpx.post",
            return_value=mock_response
        ) as request, patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "synthetic-test-key"}
        ):

            result = answer_chat_question(
                "user_a",
                "chat_a",
                "Synthetic crop question",
                db_path=db
            )

            assert result["status"] == "generation_failed"

            assert result["response_kind"] == (
                "safety_fallback"
            )

            assert result["answer"]["safe_response"] == (
                get_safe_fallback(language)
            )

            assert result["messages_saved"] == 0

            assert unsafe_text not in json.dumps(result)

            assert request.call_count == 1

            print(
                language.upper()
                + " conversation safety fallback: PASS"
            )

    with get_connection(db) as conn:

        count = conn.execute(
            "SELECT COUNT(*) FROM messages"
        ).fetchone()[0]

        assert count == 0

        print("Unsafe message storage prevention: PASS")

        title = conn.execute("""
            SELECT title FROM conversations
            WHERE conversation_id = ?
        """, ("chat_a",)).fetchone()[0]

        assert title == "New Chat"

        print("Conversation state preservation: PASS")

    print("Unsafe response exposure prevention: PASS")

    with patch(
        "chat_service.prepare_chat_question",
        return_value=prepared
    ), patch(
        "chat_service.generate_answer",
        return_value={
            "status": "generation_failed",
            "error": "unsafe_answer"
        }
    ):

        try:

            answer_chat_question(
                "unauthorized_user",
                "chat_a",
                "Synthetic question",
                db_path=db
            )

        except PermissionError:
            print("Fallback ownership protection: PASS")

        else:
            raise AssertionError(
                "Unauthorized fallback access"
            )

    print("\nTotal passed: 7/7")

print("Temporary database cleaned up.")
