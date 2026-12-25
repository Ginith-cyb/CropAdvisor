import time
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from database import initialize_database, get_connection

USERS = 10
MESSAGES_PER_USER = 10
WORKERS = 10

with tempfile.TemporaryDirectory() as folder:

    db_path = Path(folder) / "concurrency_test.db"

    initialize_database(db_path)

    with get_connection(db_path) as conn:

        for i in range(USERS):

            conn.execute("""
                INSERT INTO users (
                    user_id, google_sub, name
                )
                VALUES (?, ?, ?)
            """, (
                f"user_{i}",
                f"google_test_{i}",
                f"Farmer {i}"
            ))

            conn.execute("""
                INSERT INTO conversations (
                    conversation_id, user_id, title
                )
                VALUES (?, ?, ?)
            """, (
                f"chat_{i}",
                f"user_{i}",
                f"Conversation {i}"
            ))

    def write_message(task):

        user_number, message_number = task

        try:

            with get_connection(db_path) as conn:

                conn.execute("""
                    INSERT INTO messages (
                        conversation_id,
                        role,
                        content,
                        language
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    f"chat_{user_number}",
                    "user",
                    f"Farmer {user_number} message {message_number}",
                    "en"
                ))

            return True, None

        except Exception as error:

            return False, str(error)

    tasks = [
        (user, message)
        for message in range(MESSAGES_PER_USER)
        for user in range(USERS)
    ]

    start = time.perf_counter()

    with ThreadPoolExecutor(max_workers=WORKERS) as executor:

        results = list(
            executor.map(write_message, tasks)
        )

    elapsed = time.perf_counter() - start

    failures = [
        error
        for success, error in results
        if not success
    ]

    print("Simulated farmers:", USERS)
    print("Concurrent workers:", WORKERS)
    print("Attempted writes:", len(tasks))
    print("Successful writes:", len(tasks) - len(failures))
    print("Failed writes:", len(failures))
    print("Elapsed seconds:", round(elapsed, 3))

    if failures:

        for error in failures[:10]:
            print("Error:", error)

    assert not failures, "Concurrent writes failed"

    print("\nConcurrent database writes: PASS")

    with get_connection(db_path) as conn:

        total = conn.execute("""
            SELECT COUNT(*) FROM messages
        """).fetchone()[0]

        assert total == len(tasks)

        print("Message persistence: PASS")

        for i in range(USERS):

            rows = conn.execute("""
                SELECT content FROM messages
                WHERE conversation_id = ?
            """, (f"chat_{i}",)).fetchall()

            assert len(rows) == MESSAGES_PER_USER

            expected = {
                f"Farmer {i} message {j}"
                for j in range(MESSAGES_PER_USER)
            }

            actual = {row["content"] for row in rows}

            assert actual == expected

        print("Conversation isolation: PASS")
        print("Missing message check: PASS")
        print("Duplicate message check: PASS")

        integrity = conn.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        assert integrity == "ok"

        print("SQLite database integrity: PASS")

        assert not conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print("Foreign key integrity: PASS")

    print("\nTotal passed: 7/7")

print("Temporary database cleaned up.")
