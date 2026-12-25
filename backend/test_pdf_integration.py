import time
import hashlib
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from app import create_app
from database import get_connection
from report_repository import save_report


with tempfile.TemporaryDirectory() as folder:

    db_path = Path(folder) / "pdf_integration.db"

    app = create_app(
        db_path=db_path,
        secure_cookies=False
    )

    with TestClient(app) as client:

        now = int(time.time())

        token_a = "synthetic_test_session_farmer_a"
        token_b = "synthetic_test_session_farmer_b"

        with get_connection(db_path) as conn:

            conn.executemany("""
                INSERT INTO users (
                    user_id, google_sub, name
                )
                VALUES (?, ?, ?)
            """, [
                ("user_a", "google_test_a", "Farmer A"),
                ("user_b", "google_test_b", "Farmer B")
            ])

            conn.execute("""
                INSERT INTO conversations (
                    conversation_id, user_id, title
                )
                VALUES (?, ?, ?)
            """, (
                "chat_a", "user_a", "Test conversation"
            ))

            conn.execute("""
                INSERT INTO messages (
                    message_id, conversation_id,
                    role, content, language
                )
                VALUES (?, ?, ?, ?, ?)
            """, (
                1, "chat_a", "assistant",
                "Synthetic test advice", "ta"
            ))

            for session_id, user_id, token in [
                ("session_a", "user_a", token_a),
                ("session_b", "user_b", token_b)
            ]:

                token_hash = hashlib.sha256(
                    token.encode("utf-8")
                ).hexdigest()

                conn.execute("""
                    INSERT INTO sessions (
                        session_id, user_id,
                        token_hash, created_at, expires_at
                    )
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    session_id,
                    user_id,
                    token_hash,
                    now,
                    now + 3600
                ))

        assert save_report(
            "user_a",
            1,
            {
                "crop": "Tomato",
                "problem_description":
                    "Synthetic PDF integration test.",
                "precautions": [
                    "Avoid treatment without identifying the cause."
                ]
            },
            "ta",
            db_path=db_path
        )

        assert client.get("/health").status_code == 200
        print("Backend health check: PASS")

        routes = client.get("/openapi.json").json()["paths"]

        assert "/reports/{message_id}/pdf" in routes
        print("PDF endpoint registration: PASS")

        assert client.get(
            "/reports/1/pdf"
        ).status_code == 401

        print("Unauthenticated access blocked: PASS")

        client.cookies.set(
            "cropadvisor_session", token_a
        )

        response = client.get("/reports/1/pdf")

        assert response.status_code == 200
        assert response.content.startswith(b"%PDF-")
        assert response.content.rstrip().endswith(b"%%EOF")

        print("Authenticated PDF download: PASS")

        assert response.headers[
            "content-type"
        ] == "application/pdf"

        assert "attachment" in response.headers[
            "content-disposition"
        ]

        print("PDF response headers: PASS")

        assert "no-store" in response.headers[
            "cache-control"
        ]

        print("Private report cache protection: PASS")

        client.cookies.set(
            "cropadvisor_session", token_b
        )

        assert client.get(
            "/reports/1/pdf"
        ).status_code == 404

        print("Cross-account access blocked: PASS")

        client.cookies.set(
            "cropadvisor_session", token_a
        )

        assert client.get(
            "/reports/999/pdf"
        ).status_code == 404

        print("Nonexistent report handling: PASS")

        assert client.get(
            "/reports/0/pdf"
        ).status_code == 422

        print("Invalid message ID rejected: PASS")

        with get_connection(db_path) as conn:

            conn.execute("""
                UPDATE sessions
                SET revoked_at = ?
                WHERE session_id = ?
            """, (now, "session_a"))

        assert client.get(
            "/reports/1/pdf"
        ).status_code == 401

        print("Revoked session rejected: PASS")

        with get_connection(db_path) as conn:

            conn.execute("""
                UPDATE sessions
                SET revoked_at = NULL
                WHERE session_id = ?
            """, ("session_a",))

            conn.execute("""
                DELETE FROM conversations
                WHERE conversation_id = ?
            """, ("chat_a",))

        assert client.get(
            "/reports/1/pdf"
        ).status_code == 404

        print("Deleted report unavailable: PASS")

        print("\nTotal passed: 11/11")

print("Temporary database cleaned up.")
