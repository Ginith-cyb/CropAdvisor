import hashlib
import json
import tempfile

from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app, COOKIE_NAME
from knowledge_export import build_knowledge_bundle
from offline_localizations import localized_guidance, OBSERVATIONS
from offline_guidance import generate_offline_guidance
from chat_repository import get_or_create_user, create_conversation, list_messages
from session_repository import create_session
from response_validator import validate_generated_answer
from safety_validator import validate_agricultural_answer
from weather_advisory import get_advisory_context


bundle = build_knowledge_bundle()

assert bundle == build_knowledge_bundle()

version = bundle["bundle_version"]

canonical_data = {
    key: value
    for key, value in bundle.items()
    if key != "bundle_version"
}

canonical = json.dumps(
    canonical_data,
    ensure_ascii=False,
    sort_keys=True,
    separators=(",", ":"),
    allow_nan=False
).encode("utf-8")

assert hashlib.sha256(canonical).hexdigest() == version

print("Deterministic knowledge bundle and checksum: PASS")


entries = {
    entry["id"]: entry for entry in bundle["entries"]
}

assert set(OBSERVATIONS).issubset(entries)

for entry_id in OBSERVATIONS:

    entry = entries[entry_id]

    assert set(entry["offline_guidance"]) == {
        "en", "ta", "kn"
    }

    for language, answer in entry["offline_guidance"].items():

        validate_generated_answer(answer, language)
        validate_agricultural_answer(answer)

print("Multilingual guidance structure and safety validation: PASS")


entry = entries["tomato_symptom_001"]

changed = deepcopy(entry)

changed["recommended_actions"] = ["Inspect the plants."]

assert localized_guidance(changed) == {}

print("Outdated reference translations rejected: PASS")


with tempfile.TemporaryDirectory() as folder:

    root = Path(folder)

    valid = deepcopy(entry)
    valid["internal_secret"] = "PRIVATE_TEST_METADATA"

    unreviewed = deepcopy(valid)
    unreviewed["id"] = "unreviewed_test"
    unreviewed["review_status"] = "unreviewed"

    invalid = deepcopy(valid)
    invalid["id"] = "invalid_url_test"
    invalid["source_url"] = "javascript:alert(1)"

    (root / "fixture.json").write_text(
        json.dumps(
            [valid, unreviewed, invalid],
            ensure_ascii=False
        ),
        encoding="utf-8"
    )

    exported = build_knowledge_bundle(root)

    assert exported["entry_count"] == 1
    assert exported["omitted_entries"] == 2

    assert "PRIVATE_TEST_METADATA" not in json.dumps(exported)

print("Unreviewed, malformed and private metadata excluded: PASS")


FAILURE = {
    "status": "generation_failed",
    "error": "HTTP 503",
    "http_attempts": [503, 503]
}


def prepared_for(record, language="en"):

    return {
        "status": "matched",
        "language": language,
        "intent": record["category"],
        "retrieved_ids": [record["id"]],
        "sources": [{
            "entry_id": record["id"],
            "source_url": record["source_url"]
        }]
    }


with patch(
    "offline_guidance.build_knowledge_bundle",
    return_value=bundle
):

    passed = 0

    for entry_id in OBSERVATIONS:

        record = entries[entry_id]

        for language in ("en", "ta", "kn"):

            result = generate_offline_guidance(
                prepared_for(record, language),
                FAILURE
            )

            assert result["status"] == "success"
            assert result["language"] == language

            assert result["guidance_mode"] == "offline_knowledge"
            assert result["sources"][0]["entry_id"] == entry_id

            passed += 1

    print(f"Localized fallback combinations: {passed} PASS")

    prepared = prepared_for(entry)

    for error in (
        "unsafe_answer",
        "invalid_answer",
        "HTTP 401",
        "HTTP 403",
        "UnknownError"
    ):

        assert generate_offline_guidance(
            prepared,
            {**FAILURE, "error": error}
        ) is None

    print("Unsafe and non-recoverable failures excluded: PASS")

    for status in (
        "no_knowledge",
        "clarification_required",
        "ambiguous",
        "unrelated",
        "emergency",
        "fallback_required",
        "weather_required"
    ):

        assert generate_offline_guidance(
            {**prepared, "status": status},
            FAILURE
        ) is None

    print("Unmatched and inappropriate requests excluded: PASS")

    assert generate_offline_guidance(
        {**prepared, "retrieved_ids": [
            "tomato_symptom_001", "brinjal_yield_001"
        ]},
        FAILURE
    ) is None

    assert generate_offline_guidance(
        {**prepared, "weather_facts": {}},
        FAILURE
    ) is None

    assert generate_offline_guidance(
        {**prepared, "sources": []},
        FAILURE
    ) is None

    print("Ambiguous, weather-dependent and unsourced advice blocked: PASS")


ORIGIN = "http://localhost:5173"
HEADERS = {"Origin": ORIGIN}

with tempfile.TemporaryDirectory() as folder:

    db = Path(folder) / "offline_integration.db"

    app = create_app(
        db_path=db,
        frontend_origin=ORIGIN,
        secure_cookies=False
    )

    with TestClient(app) as client:

        assert client.get("/knowledge").status_code == 401

        owner = get_or_create_user(
            "offline_owner", db_path=db
        )["user_id"]

        session = create_session(owner, db_path=db)

        client.cookies.set(COOKIE_NAME, session["token"])

        response = client.get("/knowledge")

        assert response.status_code == 200
        assert response.json() == bundle

        assert "no-store" in response.headers["Cache-Control"]

        print("Authenticated offline export API: PASS")

        chat = create_conversation(
            owner, db_path=db
        )["conversation_id"]

        endpoint = f"/chats/{chat}/messages"

        classification = {
            "status": "success",
            "language": "en",
            "intent": "crop_symptom",
            "resolved_question": "My tomato leaves are yellow.",
            "needs_clarification": False
        }

        request = {
            "question": "My tomato leaves are yellow.",
            "language": "en",
            "request_id": "offline_recovery_test_001"
        }

        with patch(
            "question_pipeline.classify",
            return_value=classification
        ) as classifier, patch(
            "chat_service.generate_answer",
            return_value=FAILURE
        ) as generator:

            response = client.post(
                endpoint, headers=HEADERS, json=request
            )

            assert response.status_code == 200

            data = response.json()

            assert data["status"] == "success"
            assert data["response_kind"] == "offline_knowledge"
            assert data["guidance_mode"] == "offline_knowledge"
            assert data["messages_saved"] == 2

            assert "temporarily unavailable" in data["speech_text"]

            context = get_advisory_context(
                owner, data["message_id"], db_path=db
            )

            assert context["sources"][0]["entry_id"] == (
                "tomato_symptom_001"
            )

            assert len(list_messages(
                owner, chat, db_path=db
            )) == 2

            print("Temporary AI failure converted to complete offline turn: PASS")

            replay = client.post(
                endpoint, headers=HEADERS, json=request
            ).json()

            assert replay["status"] == "already_completed"
            assert replay["messages_saved"] == 0

            assert generator.call_count == 1
            assert classifier.call_count == 1

            print("Offline turn replay without duplicate messages: PASS")


print("\nAll offline knowledge integration tests passed.")
