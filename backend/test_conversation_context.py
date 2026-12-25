import tempfile
from pathlib import Path
from database import initialize_database

from chat_repository import (
    get_or_create_user,
    create_conversation,
    add_message
)

from conversation_context import get_conversation_context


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

    def context(**kwargs):
        return get_conversation_context(
            user1, chat1, db_path=db, **kwargs
        )

    assert context()["messages"] == []
    print("Empty conversation context: PASS")

    history = [
        ("user", "My tomato leaves are turning yellow."),
        ("assistant", "Are older leaves affected first?"),
        ("user", "Yes, what should I do?")
    ]

    for role, content in history:
        add_message(
            user1, chat1, role, content,
            db_path=db
        )

    result = context()

    assert result["message_count"] == 3
    print("Previous message retrieval: PASS")

    assert [
        m["content"] for m in result["messages"]
    ] == [content for role, content in history]

    print("Chronological context: PASS")

    result = context(max_messages=2)

    assert result["message_count"] == 2
    assert result["truncated"] is True
    assert result["messages"][0]["role"] == "assistant"

    print("Recent message limit: PASS")

    result = context(max_chars=30)

    assert result["character_count"] <= 30
    assert result["message_count"] == 1
    assert result["truncated"] is True

    print("Character budget enforcement: PASS")

    result = get_conversation_context(
        user1, chat2, db_path=db
    )

    assert result["messages"] == []
    print("Independent New Chat context: PASS")

    try:
        get_conversation_context(
            user2, chat1, db_path=db
        )
        raise AssertionError("Unauthorized access")
    except PermissionError:
        print("Unauthorized context access blocked: PASS")

    tamil = "என் தக்காளி இலைகள் மஞ்சளாகின்றன"
    kannada = "ನನ್ನ ಬೆಳೆಗೆ ನೀರು ಬೇಕೇ?"

    for content in (tamil, kannada):
        add_message(
            user1, chat1, "user", content,
            db_path=db
        )

    result = context()

    assert result["messages"][-2]["content"] == tamil
    assert result["messages"][-1]["content"] == kannada

    print("Multilingual context preservation: PASS")

    print("\nTotal passed: 8/8")
