import tempfile

from pathlib import Path
from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from chat_repository import get_or_create_user

from session_repository import (
    create_session,
    validate_session
)

ORIGIN = "https://frontend.example"

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "test.db"

    app = create_app(
        db_path=db,
        frontend_origin=ORIGIN
    )

    with TestClient(
        app,
        base_url="https://testserver"
    ) as client:

        response = client.get("/health")

        assert response.status_code == 200
        assert response.json()["status"] == "healthy"

        print("Backend health endpoint: PASS")

        response = client.get("/auth/me")

        assert response.status_code == 401

        print("Unauthenticated access blocked: PASS")

        user1 = get_or_create_user(
            "test_farmer_001", db_path=db
        )["user_id"]

        user2 = get_or_create_user(
            "test_farmer_002", db_path=db
        )["user_id"]

        session1 = create_session(user1, db_path=db)
        session2 = create_session(user1, db_path=db)
        session3 = create_session(user2, db_path=db)

        client.cookies.set(
            COOKIE_NAME,
            session1["token"]
        )

        response = client.get("/auth/me")

        assert response.status_code == 200
        assert response.json()["user_id"] == user1

        print("Authenticated profile access: PASS")

        response = client.post(
            "/auth/logout",
            headers={"Origin": "https://untrusted.example"}
        )

        assert response.status_code == 403

        assert validate_session(
            session1["token"], db_path=db
        ) is not None

        print("Untrusted logout origin blocked: PASS")

        response = client.post("/auth/logout")

        assert response.status_code == 403

        print("Missing request origin blocked: PASS")

        response = client.post(
            "/auth/logout",
            headers={"Origin": ORIGIN}
        )

        assert response.status_code == 200

        assert validate_session(
            session1["token"], db_path=db
        ) is None

        print("Current device logout: PASS")

        assert validate_session(
            session2["token"], db_path=db
        ) is not None

        print("Other device session preserved: PASS")

        client.cookies.clear()

        client.cookies.set(
            COOKIE_NAME,
            session2["token"]
        )

        response = client.post(
            "/auth/logout-all",
            headers={"Origin": ORIGIN}
        )

        assert response.status_code == 200

        assert validate_session(
            session2["token"], db_path=db
        ) is None

        print("Logout from all devices: PASS")

        assert validate_session(
            session3["token"], db_path=db
        ) is not None

        print("Other user session protected: PASS")

        client.cookies.clear()

        client.cookies.set(
            COOKIE_NAME,
            session2["token"]
        )

        response = client.get("/auth/me")

        assert response.status_code == 401

        print("Revoked session access blocked: PASS")

        print("\nTotal passed: 10/10")
