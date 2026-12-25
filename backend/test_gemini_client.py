import httpx

from unittest.mock import patch

from gemini_client import (
    request_gemini,
    GeminiConfigurationError
)

REQUEST = httpx.Request(
    "POST",
    "https://example.org"
)


def response(status, headers=None):

    return httpx.Response(
        status,
        request=REQUEST,
        headers=headers,
        json={}
    )


tests = [
    (
        "Normal API response",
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
        "Persistent HTTP 503",
        [response(503), response(503)],
        [503, 503],
        False
    ),
    (
        "HTTP 502 recovery",
        [response(502), response(200)],
        [502, 200],
        True
    ),
    (
        "HTTP 504 recovery",
        [response(504), response(200)],
        [504, 200],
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
        "Connection error recovery",
        [
            httpx.ConnectError(
                "Synthetic connection failure",
                request=REQUEST
            ),
            response(200)
        ],
        ["ConnectError", 200],
        True
    ),
    (
        "HTTP 429 not retried",
        [response(429)],
        [429],
        False
    ),
    (
        "HTTP 401 not retried",
        [response(401)],
        [401],
        False
    ),
    (
        "HTTP 403 not retried",
        [response(403)],
        [403],
        False
    ),
    (
        "HTTP 400 not retried",
        [response(400)],
        [400],
        False
    ),
    (
        "Retry-After exceeds retry budget",
        [
            response(
                503,
                {"Retry-After": "600"}
            )
        ],
        [503],
        False
    )
]

passed = 0

with patch.dict(
    "os.environ",
    {"GEMINI_API_KEY": "synthetic-test-key"}
):

    for label, effects, expected, success in tests:

        attempts = []

        with patch(
            "gemini_client.httpx.post",
            side_effect=effects
        ) as request, patch(
            "gemini_client.time.sleep"
        ) as sleep:

            try:

                result = request_gemini(
                    "synthetic-test-model",
                    {},
                    attempts
                )

                assert result.status_code == 200

                actual_success = True

            except httpx.HTTPError:

                actual_success = False

            assert actual_success == success, label

            assert attempts == expected, (
                label, attempts
            )

            assert request.call_count == len(expected)

            assert sleep.call_count == len(expected) - 1

            passed += 1

            print(label + ": PASS")


with patch.dict(
    "os.environ",
    {"GEMINI_API_KEY": ""}
), patch(
    "gemini_client.httpx.post"
) as request:

    try:

        request_gemini(
            "synthetic-test-model",
            {},
            []
        )

    except GeminiConfigurationError:

        request.assert_not_called()

        passed += 1

        print("Missing API key handling: PASS")

    else:

        raise AssertionError(
            "Missing API key was accepted"
        )

print(f"\nTotal passed: {passed}/13")
