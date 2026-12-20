import tempfile

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from database import initialize_database, get_connection
from chat_repository import get_or_create_user, create_conversation
from session_repository import create_session
from location_repository import LocationTokens, get_location
from chat_turn_guard import begin_turn, check_turn, ChatTurnConflict
from chat_service import answer_chat_question
from weather_advisory import get_advisory_context
from test_weather_advisory import fixture


ORIGIN = "http://localhost:5173"
HEADERS = {"Origin": ORIGIN}

LOCATION = {
    "latitude": 12.3,
    "longitude": 76.6,
    "confirmed": True
}

CANDIDATE = {
    "id": 1,
    "label": "Mysuru, Karnataka, India",
    "latitude": 12.3,
    "longitude": 76.6,
    "confirmed": False
}


with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "location_test.db"

    app = create_app(
        db_path=db,
        frontend_origin=ORIGIN,
        secure_cookies=False
    )

    with TestClient(app) as client:

        owner = get_or_create_user(
            "location_owner", db_path=db
        )["user_id"]

        other = get_or_create_user(
            "location_other", db_path=db
        )["user_id"]

        chat = create_conversation(owner, db_path=db)
        chat_id = chat["conversation_id"]

        independent = create_conversation(
            owner, db_path=db
        )["conversation_id"]

        other_chat = create_conversation(
            other, db_path=db
        )["conversation_id"]

        session = create_session(owner, db_path=db)
        other_session = create_session(other, db_path=db)

        endpoint = f"/chats/{chat_id}/location"

        assert client.get(endpoint).status_code == 401

        print("Location authentication required: PASS")

        client.cookies.set(COOKIE_NAME, session["token"])

        assert client.get(endpoint).json()["location"] is None

        response = client.patch(
            endpoint,
            headers=HEADERS,
            json={**LOCATION, "confirmed": False}
        )

        assert response.status_code == 422

        print("Unconfirmed location rejected: PASS")

        assert client.patch(
            endpoint,
            headers=HEADERS,
            json={**LOCATION, "latitude": 100}
        ).status_code == 422

        print("Invalid coordinates rejected: PASS")

        assert client.patch(
            endpoint,
            headers={"Origin": "https://untrusted.example"},
            json=LOCATION
        ).status_code == 403

        print("Untrusted location mutation blocked: PASS")

        with patch(
            "advisory_api.search_locations",
            return_value={
                "status": "confirmation_required",
                "candidates": [dict(CANDIDATE)]
            }
        ):

            candidate = client.get(
                "/locations/search",
                params={"q": "Mysuru"}
            ).json()["candidates"][0]

        token = candidate["selection_token"]

        assert candidate["confirmed"] is False

        print("Settlement selection requires confirmation: PASS")

        assert client.patch(
            endpoint,
            headers=HEADERS,
            json={**LOCATION, "selection_token": token + "x"}
        ).status_code == 422

        assert client.patch(
            endpoint,
            headers=HEADERS,
            json={
                **LOCATION,
                "latitude": 13.0,
                "selection_token": token
            }
        ).status_code == 422

        print("Tampered or mismatched selection token rejected: PASS")

        response = client.patch(
            endpoint,
            headers=HEADERS,
            json={**LOCATION, "selection_token": token}
        )

        assert response.status_code == 200

        saved = response.json()["location"]

        assert saved["confirmed"] is True
        assert saved["label"] == CANDIDATE["label"]

        initialize_database(db)

        assert get_location(
            owner, chat_id, db_path=db
        ) == saved

        print("Confirmed location persisted: PASS")

        assert client.get(
            f"/chats/{independent}/location"
        ).json()["location"] is None

        print("Independent New Chat location isolation: PASS")

        client.cookies.clear()

        client.cookies.set(
            COOKIE_NAME, other_session["token"]
        )

        assert client.get(endpoint).status_code == 404

        assert client.patch(
            endpoint,
            headers=HEADERS,
            json=LOCATION
        ).status_code == 404

        assert client.delete(
            endpoint, headers=HEADERS
        ).status_code == 404

        assert client.patch(
            f"/chats/{other_chat}/location",
            headers=HEADERS,
            json={**LOCATION, "selection_token": token}
        ).status_code == 422

        print("Cross-account location access blocked: PASS")

        client.cookies.clear()
        client.cookies.set(COOKIE_NAME, session["token"])

        prepared = {
            "status": "weather_required",
            "intent": "weather",
            "language": "en",
            "question": "Will it rain tomorrow?",
            "resolved_question": "Will it rain tomorrow?",
            "history": [],
            "classification": {"status": "success"}
        }

        answer = {
            "status": "success",
            "advice": "Check field conditions before irrigating.",
            "follow_up_question": "Which crop are you growing?",
            "language": "en",
            "intent": "weather",
            "sources": []
        }

        with patch(
            "chat_service.prepare_chat_question",
            return_value=prepared
        ), patch(
            "weather_advisory.GATEWAY.get",
            return_value=fixture()
        ) as gateway, patch(
            "chat_service.generate_answer",
            return_value=answer
        ) as generate:

            result = answer_chat_question(
                owner,
                chat_id,
                "Will it rain tomorrow?",
                db_path=db
            )

        gateway.assert_called_once_with(owner, LOCATION)

        assert result["status"] == "success"

        facts = generate.call_args.args[0]["weather_facts"]

        assert "latitude" not in facts
        assert "longitude" not in facts
        assert "label" not in facts

        print("Saved location reused without coordinate exposure to AI: PASS")

        context = get_advisory_context(
            owner, result["message_id"], db_path=db
        )

        assert context["weather"]["location"] == CANDIDATE["label"]

        print("Coarse location label preserved in report context: PASS")

        version, _ = begin_turn(
            owner, chat_id, None, None, db
        )

        assert client.patch(
            endpoint,
            headers=HEADERS,
            json={**LOCATION, "latitude": 13.0}
        ).status_code == 200

        with get_connection(db) as conn:

            try:

                check_turn(
                    conn, owner, chat_id,
                    version, None, None
                )

            except ChatTurnConflict:
                pass

            else:
                raise AssertionError(
                    "Outdated location revision accepted"
                )

        print("Concurrent location change invalidates stale turn: PASS")

        with patch("advisory_api.GATEWAY.clear_owner") as clear:

            assert client.delete(
                endpoint, headers=HEADERS
            ).status_code == 200

            clear.assert_called_once_with(owner)

        assert client.get(endpoint).json()["location"] is None

        print("Explicit location removal and cache invalidation: PASS")

        assert client.patch(
            endpoint, headers=HEADERS, json=LOCATION
        ).status_code == 200

        assert client.delete(
            f"/chats/{chat_id}", headers=HEADERS
        ).status_code == 200

        with get_connection(db) as conn:

            assert conn.execute(
                "SELECT COUNT(*) FROM conversation_locations"
            ).fetchone()[0] == 0

            assert conn.execute(
                "PRAGMA foreign_key_check"
            ).fetchall() == []

        print("Location deleted with its conversation: PASS")


tokens = LocationTokens()

with patch("location_repository.time.time", return_value=1000):

    token = tokens.issue("owner", CANDIDATE)

with patch("location_repository.time.time", return_value=1601):

    try:

        tokens.verify("owner", token, 12.3, 76.6)

    except ValueError:
        pass

    else:
        raise AssertionError("Expired token accepted")

print("Expired location token rejected: PASS")

print("\nTotal passed: 15/15")
print("Temporary database cleaned up.")
