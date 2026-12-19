import tempfile
from pathlib import Path

from database import initialize_database, get_connection

from report_repository import (
    initialize_report_storage,
    save_report,
    get_report
)

with tempfile.TemporaryDirectory() as folder:

    db_path = Path(folder) / "security_test.db"

    initialize_database(db_path)
    initialize_report_storage(db_path)

    with get_connection(db_path) as conn:

        conn.executemany("""
            INSERT INTO users (
                user_id, google_sub, name
            )
            VALUES (?, ?, ?)
        """, [
            ("user_a", "test_google_a", "Farmer A"),
            ("user_b", "test_google_b", "Farmer B")
        ])

        conn.executemany("""
            INSERT INTO conversations (
                conversation_id, user_id, title
            )
            VALUES (?, ?, ?)
        """, [
            ("chat_a", "user_a", "Test Chat A"),
            ("chat_b", "user_b", "Test Chat B")
        ])

        conn.executemany("""
            INSERT INTO messages (
                message_id,
                conversation_id,
                role,
                content,
                language
            )
            VALUES (?, ?, ?, ?, ?)
        """, [
            (1, "chat_a", "assistant", "Test advice A", "en"),
            (2, "chat_b", "assistant", "Test advice B", "ta"),
            (3, "chat_a", "user", "Test question", "en"),
            (4, "chat_b", "assistant", "Test advice C", "kn")
        ])

    report = {
        "crop": "Tomato",
        "problem_description": "Synthetic security test."
    }

    assert save_report(
        "user_a", 1, report, "en",
        db_path=db_path
    )
    print("Owner report creation: PASS")

    assert save_report(
        "user_b", 2, report, "ta",
        db_path=db_path
    )
    print("Independent user report creation: PASS")

    assert get_report(
        "user_a", 1, db_path=db_path
    ) is not None
    print("Owner report retrieval: PASS")

    assert get_report(
        "user_b", 1, db_path=db_path
    ) is None
    print("Unauthorized report access blocked: PASS")

    assert get_report(
        "user_a", 2, db_path=db_path
    ) is None
    print("Reverse ownership isolation: PASS")

    assert not save_report(
        "user_a", 4, report, "kn",
        db_path=db_path
    )
    print("Unauthorized report creation blocked: PASS")

    assert not save_report(
        "user_a", 1,
        {
            "problem_description": "Replacement content"
        },
        "en",
        db_path=db_path
    )

    saved = get_report(
        "user_a", 1, db_path=db_path
    )

    assert saved["report"]["problem_description"] == (
        "Synthetic security test."
    )
    print("Existing report protected: PASS")

    assert not save_report(
        "user_a", 3, report, "en",
        db_path=db_path
    )
    print("User-message report creation blocked: PASS")

    assert get_report(
        "user_a", 999, db_path=db_path
    ) is None
    print("Nonexistent report handling: PASS")

    with get_connection(db_path) as conn:

        conn.execute("""
            DELETE FROM conversations
            WHERE conversation_id = ?
        """, ("chat_a",))

        remaining = conn.execute("""
            SELECT COUNT(*) FROM reports
            WHERE message_id = 1
        """).fetchone()[0]

        assert remaining == 0

    assert get_report(
        "user_a", 1, db_path=db_path
    ) is None

    assert get_report(
        "user_b", 2, db_path=db_path
    ) is not None

    print("Cascade deletion and user isolation: PASS")

    print("\nTotal passed: 10/10")

print("Temporary database cleaned up.")
