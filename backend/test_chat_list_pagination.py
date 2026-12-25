import tempfile

from pathlib import Path
from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from database import get_connection
from chat_repository import get_or_create_user
from session_repository import create_session


with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "pagination.db"

    app = create_app(
        db_path=db,
        frontend_origin="http://localhost:5173",
        secure_cookies=False
    )

    with TestClient(app) as client:

        first = get_or_create_user(
            "farmer_one", db_path=db
        )["user_id"]

        second = get_or_create_user(
            "farmer_two", db_path=db
        )["user_id"]

        first_session = create_session(first, db_path=db)
        second_session = create_session(second, db_path=db)

        with get_connection(db) as conn:

            for i in range(53):

                conn.execute("""
                    INSERT INTO conversations (
                        conversation_id, user_id, title, updated_at
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    f"chat_{i:03}",
                    first,
                    f"Conversation {i}",
                    "2026-12-18T10:00:00.000Z"
                ))

            conn.execute("""
                INSERT INTO conversations (
                    conversation_id, user_id, title
                )
                VALUES (?, ?, ?)
            """, ("private_chat", second, "Private conversation"))

        assert client.get("/chats").status_code == 401
        print("Authentication required: PASS")

        client.cookies.set(
            COOKIE_NAME, first_session["token"]
        )

        response = client.get("/chats")
        assert response.status_code == 200

        data = response.json()

        assert len(data["conversations"]) == 50
        assert data["next_cursor"] is not None
        print("Default page size enforced: PASS")

        assert all(
            "user_id" not in chat
            for chat in data["conversations"]
        )
        print("Internal user identifiers excluded: PASS")

        assert data["conversations"][0]["conversation_id"] == "chat_052"
        print("Stable newest-first ordering: PASS")

        cursor = None
        collected = []

        for _ in range(10):

            params = {"limit": 20}

            if cursor is not None:
                params["cursor"] = cursor

            response = client.get("/chats", params=params)
            assert response.status_code == 200

            data = response.json()

            collected.extend(
                chat["conversation_id"]
                for chat in data["conversations"]
            )

            cursor = data["next_cursor"]

            if cursor is None:
                break

        assert len(collected) == 53
        assert len(set(collected)) == 53

        assert collected == [
            f"chat_{i:03}" for i in reversed(range(53))
        ]

        assert cursor is None
        print("Complete pagination without duplicates: PASS")

        assert client.get(
            "/chats", params={"limit": 101}
        ).status_code == 422
        print("Maximum page size enforced: PASS")

        assert client.get(
            "/chats", params={"cursor": "invalid!!!"}
        ).status_code == 422
        print("Invalid cursor rejected: PASS")

        assert "private_chat" not in collected
        print("Conversation ownership isolation: PASS")

        client.cookies.clear()

        client.cookies.set(
            COOKIE_NAME, second_session["token"]
        )

        response = client.get("/chats")
        assert response.status_code == 200

        chats = response.json()["conversations"]

        assert len(chats) == 1
        assert chats[0]["conversation_id"] == "private_chat"
        print("Independent account history: PASS")


print("\nTotal passed: 9/9")
print("Temporary database cleaned up.")
