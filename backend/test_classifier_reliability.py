import httpx
from unittest.mock import patch
from intent_classifier import classify

REQUEST = httpx.Request(
    "POST",
    "https://example.test/generateContent"
)

def response(status):
    return httpx.Response(
        status,
        request=REQUEST,
        json={
            "candidates": [{"finishReason": "STOP", 
                "content": {
                    "parts": [{
                        "text": '{"language":"en","intent":"crop_yield"}'
                    }]
                }
            }]
        }
    )

def timeout():
    return httpx.ReadTimeout(
        "Simulated read timeout",
        request=REQUEST
    )

invalid_response = httpx.Response(
    200,
    request=REQUEST,
    json={
        "candidates": [{"finishReason": "STOP", 
            "content": {
                "parts": [{
                    "text": '{"language":"en","intent":"invalid"}'
                }]
            }
        }]
    }
)

tests = [
    ("Normal success",
     [response(200)], "success", 1),

    ("503 recovery",
     [response(503), response(200)], "success", 2),

    ("Persistent 503",
     [response(503), response(503)], "failed", 2),

    ("Timeout recovery",
     [timeout(), response(200)], "success", 2),

    ("Persistent timeout",
     [timeout(), timeout()], "failed", 2),

    ("Rate limit",
     [response(429)], "failed", 1),

    ("Unauthorized",
     [response(401)], "failed", 1),

    ("Invalid intent",
     [invalid_response], "failed", 1)
]

passed = 0

for name, simulated, expected, calls in tests:

    with patch.dict(
        "os.environ",
        {"GEMINI_API_KEY": "synthetic-test-key"}
    ), patch(
        "gemini_client.httpx.post",
        side_effect=simulated
    ) as mock_request, patch(
        "gemini_client.time.sleep"
    ):
        result = classify(
            "Why are my brinjal fruits small?"
        )

    success = (
        result["status"] == expected
        and mock_request.call_count == calls
    )

    passed += int(success)

    print(f"\n{name}: {'PASS' if success else 'FAIL'}")
    print("Status:", result["status"])
    print("Request attempts:", mock_request.call_count)
    print("Attempt history:", result["http_attempts"])

print(f"\nTotal passed: {passed}/{len(tests)}")
assert passed == len(tests), f"Classifier reliability failed: {passed}/{len(tests)}"
