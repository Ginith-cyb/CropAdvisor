import json
import tempfile
from pathlib import Path
from database import initialize_database
from chat_repository import (
    get_or_create_user,
    create_conversation,
    add_message
)
from contextual_question import build_contextual_question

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

    result = build_contextual_question(
        user1, chat1,
        "Yes, what should I do?",
        db_path=db
    )

    assert result["has_history"] is True
    assert len(result["history"]) == 2
    print("Previous conversation included: PASS")

    payload = json.loads(result["classifier_input"])

    assert payload["current_question"] == "Yes, what should I do?"
    print("Current question preserved: PASS")

    assert len(payload["previous_messages"]) == 2
    print("Current question separated from history: PASS")

    result = build_contextual_question(
        user1, chat1,
        "What about growing ragi?",
        db_path=db
    )

    assert result["question"] == "What about growing ragi?"
    print("New topic preserved: PASS")

    result = build_contextual_question(
        user1, chat2,
        "What should I do?",
        db_path=db
    )

    assert result["history"] == []
    assert result["has_history"] is False
    print("New Chat isolation: PASS")

    tamil = "என்ன செய்ய வேண்டும்?"

    result = build_contextual_question(
        user1, chat1, tamil, db_path=db
    )

    assert json.loads(
        result["classifier_input"]
    )["current_question"] == tamil

    print("Tamil question preservation: PASS")

    kannada = "ನಾನು ಏನು ಮಾಡಬೇಕು?"

    result = build_contextual_question(
        user1, chat1, kannada, db_path=db
    )

    assert json.loads(
        result["classifier_input"]
    )["current_question"] == kannada

    print("Kannada question preservation: PASS")

    try:
        build_contextual_question(
            user2, chat1,
            "Show previous messages",
            db_path=db
        )
        raise AssertionError("Unauthorized access")
    except PermissionError:
        print("Unauthorized context access blocked: PASS")

    try:
        build_contextual_question(
            user1, chat1, "   ",
            db_path=db
        )
        raise AssertionError("Empty question accepted")
    except ValueError:
        print("Empty question rejected: PASS")

    print("\nTotal passed: 9/9")
