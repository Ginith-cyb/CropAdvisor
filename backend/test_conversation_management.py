import tempfile
from pathlib import Path
from database import initialize_database, get_connection

from chat_repository import (
    get_or_create_user,
    create_conversation,
    get_conversation,
    rename_conversation,
    delete_conversation,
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

    add_message(
        user1, chat1, "user",
        "Why are my brinjal fruits small?",
        db_path=db
    )

    renamed = rename_conversation(
        user1, chat1, "Brinjal cultivation",
        db_path=db
    )

    assert renamed["title"] == "Brinjal cultivation"
    print("Rename conversation: PASS")

    assert len(list_messages(
        user1, chat1, db_path=db
    )) == 1

    print("Messages preserved after rename: PASS")

    tamil_title = "கத்தரிக்காய் சாகுபடி"

    renamed = rename_conversation(
        user1, chat1, tamil_title, db_path=db
    )

    assert renamed["title"] == tamil_title
    print("Multilingual title support: PASS")

    for invalid_title in ("   ", "x" * 101):
        try:
            rename_conversation(
                user1, chat1, invalid_title, db_path=db
            )
            raise AssertionError("Invalid title accepted")
        except ValueError:
            pass

    print("Title validation: PASS")

    try:
        rename_conversation(
            user2, chat1, "Unauthorized title",
            db_path=db
        )
        raise AssertionError("Unauthorized rename allowed")
    except PermissionError:
        pass

    assert get_conversation(
        user1, chat1, db_path=db
    )["title"] == tamil_title

    print("Unauthorized rename blocked: PASS")

    try:
        delete_conversation(
            user2, chat1, db_path=db
        )
        raise AssertionError("Unauthorized deletion allowed")
    except PermissionError:
        pass

    assert get_conversation(
        user1, chat1, db_path=db
    ) is not None

    print("Unauthorized deletion blocked: PASS")

    assert delete_conversation(
        user1, chat1, db_path=db
    )

    assert get_conversation(
        user1, chat1, db_path=db
    ) is None

    print("Conversation deletion: PASS")

    with get_connection(db) as connection:

        count = connection.execute("""
            SELECT COUNT(*) FROM messages
            WHERE conversation_id = ?
        """, (chat1,)).fetchone()[0]

        assert count == 0

    print("Automatic associated message deletion: PASS")

    assert get_conversation(
        user1, chat2, db_path=db
    ) is not None

    print("Other conversations unaffected: PASS")

    print("\nTotal passed: 9/9")
