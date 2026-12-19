import tempfile
from pathlib import Path
from database import initialize_database

from chat_repository import (
    get_or_create_user,
    create_conversation,
    get_conversation,
    add_message,
    rename_conversation
)

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"
    initialize_database(db)

    user = get_or_create_user(
        "test_farmer", db_path=db
    )["user_id"]

    def new_chat(title="New Chat"):
        return create_conversation(
            user, title, db_path=db
        )["conversation_id"]

    def get_title(chat):
        return get_conversation(
            user, chat, db_path=db
        )["title"]

    chat = new_chat()

    assert get_title(chat) == "New Chat"
    print("Default title: PASS")

    question = "Why are my brinjal fruits small?"

    add_message(
        user, chat, "user", question, db_path=db
    )

    assert get_title(chat) == question
    print("Automatic English title: PASS")

    add_message(
        user, chat, "user",
        "Should I water the plants?",
        db_path=db
    )

    assert get_title(chat) == question
    print("Follow-up preserves title: PASS")

    rename_conversation(
        user, chat, "Brinjal cultivation", db_path=db
    )

    add_message(
        user, chat, "user",
        "What about fertilizer?", db_path=db
    )

    assert get_title(chat) == "Brinjal cultivation"
    print("Manual title preserved: PASS")

    for language, question in [
        ("Tamil", "என் தக்காளி இலைகள் மஞ்சளாகின்றன"),
        ("Kannada", "ನನ್ನ ಬೆಳೆಗೆ ನೀರು ಬೇಕೇ?")
    ]:
        chat = new_chat()

        add_message(
            user, chat, "user", question, db_path=db
        )

        assert get_title(chat) == question
        print(language + " title: PASS")

    chat = new_chat()

    add_message(
        user, chat, "user",
        "My crops are not growing properly. " * 10,
        db_path=db
    )

    assert len(get_title(chat)) <= 60
    print("Long title truncation: PASS")

    chat = new_chat("My Farm")

    add_message(
        user, chat, "user",
        "Will it rain tomorrow?", db_path=db
    )

    assert get_title(chat) == "My Farm"
    print("Custom initial title preserved: PASS")

    chat = new_chat()

    add_message(
        user, chat, "assistant",
        "How can I help?", db_path=db
    )

    assert get_title(chat) == "New Chat"
    print("Assistant message does not generate title: PASS")

    print("\nTotal passed: 9/9")
