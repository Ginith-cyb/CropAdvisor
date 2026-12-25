import asyncio
import tempfile

from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from chat_repository import get_or_create_user, create_conversation
from session_repository import create_session

from work_capacity import (
    WorkCapacity,
    WorkCapacityMiddleware,
    work_category
)


limiter = WorkCapacity(
    max_total=2,
    limits={"advice": 1, "report": 2}
)

assert limiter.take("advice")
assert not limiter.take("advice")

print("Operation-specific concurrency limit: PASS")

assert limiter.take("report")
assert not limiter.take("report")

print("Combined global request limit: PASS")

limiter.release("advice")
limiter.release("report")

assert limiter.snapshot()["active_total"] == 0

assert limiter.take("report")
limiter.release("report")

print("Capacity released and reused: PASS")


async def exercise_failure():

    limiter = WorkCapacity()

    async def broken_app(scope, receive, send):
        raise RuntimeError("Synthetic failure")

    middleware = WorkCapacityMiddleware(
        broken_app, limiter
    )

    async def receive():
        return {"type": "http.disconnect"}

    async def send(message):
        pass

    try:

        await middleware(
            {
                "type": "http",
                "method": "POST",
                "path": "/weather"
            },
            receive,
            send
        )

    except RuntimeError:
        pass

    else:
        raise AssertionError("Expected application failure")

    assert limiter.snapshot()["active_total"] == 0


asyncio.run(exercise_failure())

print("Capacity released after application failure: PASS")


assert work_category("GET", "/health") is None
assert work_category("GET", "/auth/me") is None

assert work_category(
    "POST", "/auth/google"
) == "login"

assert work_category(
    "GET", "/reports/1/pdf"
) == "pdf"

print("Expensive endpoint classification: PASS")


ORIGIN = "http://localhost:5173"

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "capacity_test.db"

    app = create_app(
        db_path=db,
        frontend_origin=ORIGIN,
        secure_cookies=False
    )

    with TestClient(app) as client:

        owner = get_or_create_user(
            "capacity_owner", db_path=db
        )["user_id"]

        chat = create_conversation(
            owner, db_path=db
        )["conversation_id"]

        session = create_session(owner, db_path=db)

        client.cookies.set(COOKIE_NAME, session["token"])

        capacity = app.state.work_capacity

        slots = capacity.limits["advice"]

        for _ in range(slots):
            assert capacity.take("advice")

        try:

            with patch("question_pipeline.classify") as classify:

                response = client.post(
                    f"/chats/{chat}/messages",
                    headers={"Origin": ORIGIN},
                    json={
                        "question": "My tomato leaves are yellow.",
                        "language": "en",
                        "request_id": "capacity_test_001"
                    }
                )

                assert response.status_code == 503
                assert response.headers["Retry-After"] == "2"

                classify.assert_not_called()

            print("Overloaded request rejected before AI execution: PASS")

            assert client.get("/health").status_code == 200
            assert client.get("/auth/me").status_code == 200

            print("Essential backend endpoints remain available: PASS")

        finally:

            for _ in range(slots):
                capacity.release("advice")

        assert capacity.snapshot()["active_total"] == 0

        response = client.post(
            f"/chats/{chat}/messages",
            headers={"Origin": ORIGIN},
            json={}
        )

        assert response.status_code == 422

        assert capacity.snapshot()["active_total"] == 0

        print("Normal request validation restored after overload: PASS")


print("\nTotal passed: 8/8")
print("Temporary database cleaned up.")
