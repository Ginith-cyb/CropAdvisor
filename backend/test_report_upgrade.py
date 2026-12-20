import json
import tempfile

from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from reportlab.platypus import Paragraph

from app import create_app, COOKIE_NAME
from database import get_connection
from chat_repository import get_or_create_user, create_conversation
from session_repository import create_session
from report_repository import save_report
from report_generator import generate_english_report
from report_context import SourceReference, source_lines


REPORT = {
    "crop": "tomato",
    "problem_description": "The leaves are turning yellow.",
    "possible_causes": ["Water stress"],
    "recommended_solutions": ["Check soil moisture."],
    "maintenance_and_prevention": ["Inspect the plants regularly."],
    "precautions": ["Avoid unnecessary pesticide application."],
    "follow_up_question": "Are the older leaves affected first?"
}


with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "report_upgrade.db"

    app = create_app(
        db_path=db,
        frontend_origin="http://localhost:5173",
        secure_cookies=False
    )

    with TestClient(app) as client:

        owner = get_or_create_user(
            "report_owner", db_path=db
        )["user_id"]

        other = get_or_create_user(
            "report_other", db_path=db
        )["user_id"]

        chat = create_conversation(owner, db_path=db)

        session = create_session(owner, db_path=db)
        other_session = create_session(other, db_path=db)

        with get_connection(db) as conn:

            message_id = conn.execute("""
                INSERT INTO messages (
                    conversation_id, role, content, language
                )
                VALUES (?, ?, ?, ?)
            """, (
                chat["conversation_id"],
                "assistant",
                "Check soil moisture.",
                "ta"
            )).lastrowid

        sources = [{
            "source_name": "Synthetic test reference"
        }]

        assert save_report(
            owner,
            message_id,
            REPORT,
            "ta",
            sources=sources,
            db_path=db
        )

        with get_connection(db) as conn:

            conn.execute("""
                UPDATE reports
                SET created_at = ?
                WHERE message_id = ?
            """, ("2026-12-18 10:05:00", message_id))

        endpoint = f"/reports/{message_id}"

        assert client.get(endpoint).status_code == 401
        print("Preview authentication required: PASS")

        client.cookies.set(COOKIE_NAME, session["token"])

        with patch("report_generator.request_gemini") as gemini:

            response = client.get(endpoint)

            assert response.status_code == 200

            data = response.json()

            assert data["report_language"] == "en"
            assert data["original_language"] == "ta"
            assert data["report"]["crop"] == "tomato"

            gemini.assert_not_called()

        print("Saved JSON report preview without Gemini: PASS")

        assert "no-store" in response.headers["Cache-Control"]
        print("Private preview cache protection: PASS")

        assert data["created_at"] == "2026-12-18T10:05:00Z"
        print("Original timestamp preserved in preview: PASS")

        assert data["sources"][0]["source_url"] is None
        print("Source without URL accepted: PASS")

        lines = source_lines(sources)

        assert any("Link not provided" in line for line in lines)
        print("Missing source URL displayed honestly: PASS")

        try:
            SourceReference.model_validate({
                "source_name": "Invalid test source",
                "source_url": "javascript:alert(1)"
            })
        except ValueError:
            pass
        else:
            raise AssertionError("Unsafe source URL accepted")

        print("Invalid source URL rejected: PASS")

        timestamps = []

        def record_paragraph(text, *args, **kwargs):

            if str(text).startswith("Generated:"):
                timestamps.append(str(text))

            return Paragraph(text, *args, **kwargs)

        with patch(
            "pdf_renderer.Paragraph",
            side_effect=record_paragraph
        ):

            first = client.get(endpoint + "/pdf")
            second = client.get(endpoint + "/pdf")

        assert first.status_code == 200
        assert second.status_code == 200

        assert first.content.startswith(b"%PDF")
        assert second.content.startswith(b"%PDF")

        assert timestamps == [
            "Generated: 18 December 2026, 10:05 UTC",
            "Generated: 18 December 2026, 10:05 UTC"
        ]

        print("Repeated PDF downloads preserve original timestamp: PASS")

        client.cookies.clear()

        client.cookies.set(
            COOKIE_NAME, other_session["token"]
        )

        assert client.get(endpoint).status_code == 404
        assert client.get(endpoint + "/pdf").status_code == 404

        print("Cross-account report access blocked: PASS")


def model_response(report):

    response = Mock()

    response.json.return_value = {
        "candidates": [{
            "finishReason": "STOP",
            "content": {
                "parts": [{"text": json.dumps(report)}]
            }
        }],
        "usageMetadata": {
            "promptTokenCount": 100,
            "candidatesTokenCount": 50,
            "totalTokenCount": 150
        }
    }

    return response


non_english = deepcopy(REPORT)

non_english["problem_description"] = (
    "\u0ba4\u0b95\u0bcd\u0b95\u0bbe\u0bb3\u0bbf"
)


with patch(
    "report_generator.request_gemini",
    return_value=model_response(REPORT)
) as request:

    result = generate_english_report(
        "My tomato leaves are yellow.",
        "Check soil moisture.",
        "en"
    )

    assert result["status"] == "success"
    assert request.call_count == 1

print("Valid English report needs no additional call: PASS")


with patch(
    "report_generator.request_gemini",
    side_effect=[
        model_response(non_english),
        model_response(REPORT)
    ]
) as request:

    result = generate_english_report(
        "Synthetic Tamil question",
        "Check soil moisture.",
        "ta"
    )

    assert result["status"] == "success"
    assert result["translation_retries"] == 1
    assert request.call_count == 2

    assert request.call_args.kwargs["max_attempts"] == 1

    assert result["usage"]["totalTokenCount"] == 300

print("Bounded translation recovery and token accounting: PASS")


with patch(
    "report_generator.request_gemini",
    side_effect=[
        model_response(non_english),
        model_response(non_english)
    ]
) as request:

    result = generate_english_report(
        "Synthetic Kannada question",
        "Check soil moisture.",
        "kn"
    )

    assert result["status"] == "failed"
    assert request.call_count == 2

print("Persistent non-English output rejected: PASS")


print("\nTotal passed: 12/12")
print("Temporary database cleaned up.")
