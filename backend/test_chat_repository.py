import tempfile
from pathlib import Path
from database import initialize_database
from chat_repository import (
    get_or_create_user,
    create_conversation,
    list_conversations,
    get_conversation
)

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"
    initialize_database(db)

    user1 = get_or_create_user(
        "test_google_001",
        "Test Farmer 1",
        db_path=db
    )

    user2 = get_or_create_user(
        "test_google_002",
        "Test Farmer 2",
        db_path=db
    )

    assert user1["user_id"] != user2["user_id"]
    print("User creation: PASS")

    returning_user = get_or_create_user(
        "test_google_001",
        db_path=db
    )

    assert returning_user["user_id"] == user1["user_id"]
    print("Returning user identification: PASS")

    chat1 = create_conversation(
        user1["user_id"], db_path=db
    )

    chat2 = create_conversation(
        user1["user_id"], db_path=db
    )

    chat3 = create_conversation(
        user2["user_id"], db_path=db
    )

    assert len({
        chat1["conversation_id"],
        chat2["conversation_id"],
        chat3["conversation_id"]
    }) == 3

    print("Independent New Chat sessions: PASS")

    history1 = list_conversations(
        user1["user_id"], db_path=db
    )

    history2 = list_conversations(
        user2["user_id"], db_path=db
    )

    assert len(history1) == 2
    assert len(history2) == 1

    assert all(
        c["user_id"] == user1["user_id"]
        for c in history1
    )

    assert all(
        c["user_id"] == user2["user_id"]
        for c in history2
    )

    print("User-specific conversation history: PASS")

    own_chat = get_conversation(
        user1["user_id"],
        chat1["conversation_id"],
        db_path=db
    )

    assert own_chat is not None
    print("Authorized conversation access: PASS")

    unauthorized = get_conversation(
        user2["user_id"],
        chat1["conversation_id"],
        db_path=db
    )

    assert unauthorized is None
    print("Unauthorized conversation access blocked: PASS")

    print("\nTotal passed: 6/6")
