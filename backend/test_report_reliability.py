import json
import httpx

from unittest.mock import patch
from report_generator import generate_english_report

REQUEST = httpx.Request(
    "POST", "https://example.org"
)

REPORT = {
    "crop": "Tomato",
    "problem_description": "The leaves are turning yellow.",
    "possible_causes": [],
    "recommended_solutions": [
        "Check soil moisture."
    ],
    "maintenance_and_prevention": [],
    "precautions": [],
    "follow_up_question": "When did the symptoms begin?"
}


def response(status, text=None):

    return httpx.Response(
        status,
        request=REQUEST,
        json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {
                    "parts": [{
                        "text": text or json.dumps(REPORT)
                    }]
                }
            }]
        }
    )


tests = [
    (
        "Normal report generation",
        [response(200)],
        [200],
        True
    ),
    (
        "HTTP 503 recovery",
        [response(503), response(200)],
        [503, 200],
        True
    ),
    (
        "Timeout recovery",
        [
            httpx.ReadTimeout(
                "Synthetic timeout",
                request=REQUEST
            ),
            response(200)
        ],
        ["ReadTimeout", 200],
        True
    ),
    (
        "Persistent service failure",
        [response(503), response(503)],
        [503, 503],
        False
    ),
    (
        "Rate limit handling",
        [response(429)],
        [429],
        False
    ),
    (
        "Malformed report rejection",
        [response(200, "Invalid JSON")],
        [200],
        False
    )
]

passed = 0

with patch.dict(
    "os.environ",
    {"GEMINI_API_KEY": "synthetic-test-key"}
):

    for label, effects, expected, success in tests:

        with patch(
            "gemini_client.httpx.post",
            side_effect=effects
        ) as request, patch(
            "gemini_client.time.sleep"
        ):

            result = generate_english_report(
                "My tomato leaves are yellow.",
                "Check soil moisture.",
                "en",
                "When did the symptoms begin?"
            )

            assert (
                result["status"] == "success"
            ) == success, result

            assert result["http_attempts"] == expected

            assert request.call_count == len(expected)

            if success:
                assert result["report_language"] == "en"
                assert result["report"]["crop"] == "Tomato"
            else:
                assert "report" not in result

            passed += 1
            print(label + ": PASS")


with patch.dict(
    "os.environ",
    {"GEMINI_API_KEY": ""}
), patch(
    "gemini_client.httpx.post"
) as request:

    result = generate_english_report(
        "My tomato leaves are yellow.",
        "Check soil moisture.",
        "en"
    )

    assert result["status"] == "failed"
    assert "report" not in result

    request.assert_not_called()

    passed += 1
    print("Missing API key handling: PASS")

print(f"\nTotal passed: {passed}/7")
