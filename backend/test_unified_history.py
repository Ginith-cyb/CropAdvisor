import json
import tempfile

from pathlib import Path
from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from database import get_connection
from chat_repository import get_or_create_user, create_conversation
from session_repository import create_session


with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "history_test.db"

    app = create_app(
        db_path=db,
        frontend_origin="http://localhost:5173",
        secure_cookies=False
    )

    with TestClient(app) as client:

        user = get_or_create_user(
            "test_farmer_one", "Farmer One", db_path=db
        )

        other = get_or_create_user(
            "test_farmer_two", "Farmer Two", db_path=db
        )

        user_id = user["user_id"]

        chat = create_conversation(user_id, db_path=db)
        chat_id = chat["conversation_id"]

        empty = create_conversation(user_id, db_path=db)
        empty_id = empty["conversation_id"]

        first_session = create_session(user_id, db_path=db)

        second_session = create_session(
            other["user_id"], db_path=db
        )

        weather = {
            "location": "Test farm",
            "timezone": "Asia/Kolkata",
            "retrieved_at": "2026-12-18T10:00:00+00:00",
            "forecast_date": "2026-12-19",
            "maximum_temperature": 29.4,
            "max_hourly_rain_probability": 20
        }

        sources = [{
            "entry_id": "test_reference",
            "source_name": "Synthetic test reference",
            "source_url": "https://example.org/crop",
            "internal_note": "PRIVATE_TEST_METADATA"
        }]

        with get_connection(db) as conn:

            def message(role, content, timestamp):

                cursor = conn.execute("""
                    INSERT INTO messages (
                        conversation_id, role, content,
                        language, intent, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    chat_id, role, content, "en",
                    "crop_yield", timestamp
                ))

                return cursor.lastrowid

            first_user = message(
                "user",
                "My brinjal fruits are small.",
                "2026-12-18T10:00:00.000Z"
            )

            first_answer = message(
                "assistant",
                "Check soil moisture.",
                "2026-12-18T10:00:00.001Z"
            )

            conn.execute("""
                INSERT INTO advisory_context (
                    assistant_message_id,
                    user_message_id,
                    advice,
                    follow_up_question,
                    sources_json,
                    weather_json,
                    weather_facts_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                first_answer,
                first_user,
                "Check soil moisture.",
                "Which crop variety are you growing?",
                json.dumps(sources),
                json.dumps(weather),
                json.dumps({"internal": "PRIVATE_WEATHER_FACTS"})
            ))

            for role, content in [
                ("user", "What should I do?"),
                ("assistant", "Please describe the symptoms.")
            ]:

                conn.execute("""
                    INSERT INTO conversation_memory (
                        conversation_id, role, content,
                        turn_kind, created_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    chat_id,
                    role,
                    content,
                    "clarification_required",
                    "2026-12-18T10:00:00.001Z"
                ))

            next_user = message(
                "user", "Another crop question.",
                "2026-12-18T10:00:00.002Z"
            )

            next_answer = message(
                "assistant", "Inspect the affected leaves.",
                "2026-12-18T10:00:00.003Z"
            )

            conn.execute("""
                INSERT INTO advisory_context (
                    assistant_message_id,
                    user_message_id,
                    advice,
                    follow_up_question,
                    sources_json,
                    weather_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                next_answer,
                next_user,
                "Inspect the affected leaves.",
                "Are there any spots?",
                "invalid-json",
                "{}"
            ))

        endpoint = f"/chats/{chat_id}/history"

        assert client.get(endpoint).status_code == 401
        print("Unauthenticated access blocked: PASS")

        client.cookies.set(
            COOKIE_NAME, first_session["token"]
        )

        response = client.get(endpoint)
        assert response.status_code == 200

        entries = response.json()["entries"]

        assert len(entries) == 6
        print("Complete mixed conversation history: PASS")

        assert [item["entry_type"] for item in entries] == [
            "message", "message", "memory",
            "memory", "message", "message"
        ]
        print("Stable chronological ordering: PASS")

        ids = [item["entry_id"] for item in entries]

        assert len(ids) == len(set(ids))
        print("Unique timeline entry identifiers: PASS")

        assert entries[2]["turn_kind"] == "clarification_required"
        assert entries[3]["report_eligible"] is False
        print("Clarification preservation: PASS")

        assert entries[1]["answer"]["sources"][0]["entry_id"] == (
            "test_reference"
        )
        print("Agricultural source preservation: PASS")

        assert entries[1]["weather_snapshot"]["historical"] is True
        assert entries[1]["weather_snapshot"]["data"]["maximum_temperature"] == 29.4
        print("Historical weather snapshot: PASS")

        assert "PRIVATE_TEST_METADATA" not in response.text
        assert "PRIVATE_WEATHER_FACTS" not in response.text
        assert "weather_facts_json" not in response.text
        print("Internal metadata protection: PASS")

        assert entries[-1]["source_metadata_unavailable"] is True
        assert entries[-1]["weather_snapshot_unavailable"] is True
        print("Malformed metadata handled safely: PASS")

        collected = []
        cursor = None
        first_cursor = None

        for _ in range(10):

            params = {"limit": 2}

            if cursor is not None:
                params["cursor"] = cursor

            page = client.get(endpoint, params=params)

            assert page.status_code == 200

            data = page.json()
            collected.extend(data["entries"])
            cursor = data["next_cursor"]

            if first_cursor is None:
                first_cursor = cursor

            if cursor is None:
                break

        assert collected == entries
        assert cursor is None
        print("Pagination without missing or duplicate entries: PASS")

        assert client.get(
            endpoint, params={"cursor": "invalid!!!"}
        ).status_code == 422

        assert client.get(
            endpoint, params={"limit": 101}
        ).status_code == 422

        print("Invalid pagination input rejected: PASS")

        assert client.get(
            f"/chats/{empty_id}/history",
            params={"cursor": first_cursor}
        ).status_code == 422

        print("Cross-conversation cursor rejected: PASS")

        empty_result = client.get(
            f"/chats/{empty_id}/history"
        ).json()

        assert empty_result["entries"] == []
        assert empty_result["next_cursor"] is None
        print("Empty conversation handling: PASS")

        client.cookies.clear()

        client.cookies.set(
            COOKIE_NAME, second_session["token"]
        )

        assert client.get(endpoint).status_code == 404
        print("Cross-account history blocked: PASS")


print("\nTotal passed: 14/14")
print("Temporary database cleaned up.")
