import tempfile
from pathlib import Path
from database import initialize_database
from chat_repository import (
    get_or_create_user,
    create_conversation,
    add_message,
    list_messages
)

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"
    initialize_database(db)

    user1 = get_or_create_user(
        "test_user_001", db_path=db
    )["user_id"]

    user2 = get_or_create_user(
        "test_user_002", db_path=db
    )["user_id"]

    chat1 = create_conversation(
        user1, db_path=db
    )["conversation_id"]

    chat2 = create_conversation(
        user1, db_path=db
    )["conversation_id"]

    question = "Why are my brinjal fruits small?"

    add_message(
        user1, chat1, "user", question,
        "en", "crop_yield", db_path=db
    )

    add_message(
        user1, chat1, "assistant",
        "Check the crop variety and soil moisture.",
        "en", "crop_yield", db_path=db
    )

    messages = list_messages(
        user1, chat1, db_path=db
    )

    assert len(messages) == 2
    print("Message storage: PASS")

    assert messages[0]["role"] == "user"
    assert messages[1]["role"] == "assistant"
    print("Chronological message ordering: PASS")

    tamil = "என் தக்காளி இலைகள் மஞ்சளாகின்றன"
    kannada = "ನನ್ನ ಬೆಳೆಗೆ ನೀರು ಬೇಕೇ?"

    add_message(
        user1, chat1, "user", tamil,
        "ta", "crop_symptom", db_path=db
    )

    add_message(
        user1, chat1, "user", kannada,
        "kn", "irrigation", db_path=db
    )

    messages = list_messages(
        user1, chat1, db_path=db
    )

    assert messages[2]["content"] == tamil
    assert messages[3]["content"] == kannada
    print("Multilingual message preservation: PASS")

    assert list_messages(
        user1, chat2, db_path=db
    ) == []

    print("Independent conversation memory: PASS")

    try:
        list_messages(user2, chat1, db_path=db)
        raise AssertionError("Unauthorized reading allowed")
    except PermissionError:
        print("Unauthorized reading blocked: PASS")

    try:
        add_message(
            user2, chat1, "user",
            "Unauthorized message", db_path=db
        )
        raise AssertionError("Unauthorized writing allowed")
    except PermissionError:
        print("Unauthorized writing blocked: PASS")

    try:
        add_message(
            user1, chat1, "user", "   ",
            db_path=db
        )
        raise AssertionError("Empty message accepted")
    except ValueError:
        print("Empty message validation: PASS")

    try:
        add_message(
            user1, chat1, "system",
            "Invalid role", db_path=db
        )
        raise AssertionError("Invalid role accepted")
    except ValueError:
        print("Message role validation: PASS")

    initialize_database(db)

    restored = list_messages(
        user1, chat1, db_path=db
    )

    assert len(restored) == 4
    assert restored[0]["content"] == question

    print("Persistent storage: PASS")

    print("\nTotal passed: 9/9")
