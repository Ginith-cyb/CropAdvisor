import json
import httpx

from unittest.mock import patch
from answer_generator import generate_answer
from safe_fallback import get_safe_fallback

valid_answers = {
    "en": {
        "advice": "Check the soil moisture.",
        "follow_up_question": "When did the problem begin?"
    },
    "ta": {
        "advice": "மண்ணின் ஈரப்பதத்தை சரிபார்க்கவும்.",
        "follow_up_question": "பிரச்சனை எப்போது தொடங்கியது?"
    },
    "kn": {
        "advice": "ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ.",
        "follow_up_question": "ಸಮಸ್ಯೆ ಯಾವಾಗ ಪ್ರಾರಂಭವಾಯಿತು?"
    }
}


def run_test(language, text, finish_reason="STOP", expected_calls=1):

    prepared = {
        "status": "matched",
        "language": language,
        "intent": "crop_symptom",
        "question": "Synthetic test question",
        "resolved_question": "Synthetic test question",
        "history": [],
        "knowledge_context": "Synthetic agricultural reference",
        "sources": []
    }

    response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://example.org"),
        json={
            "candidates": [{
                "finishReason": finish_reason,
                "content": {
                    "parts": [{"text": text}]
                }
            }]
        }
    )

    with patch.dict(
        "os.environ",
        {"GEMINI_API_KEY": "synthetic-test-key"}
    ), patch(
        "answer_generator.httpx.post",
        return_value=response
    ) as request:

        result = generate_answer(prepared)

        assert request.call_count == expected_calls

        return result


for language, answer in valid_answers.items():

    result = run_test(
        language,
        json.dumps(answer, ensure_ascii=False)
    )

    assert result["status"] == "success", result

    print(language.upper() + " valid response: PASS")


tests = [
    (
        "English instead of Tamil",
        "ta",
        json.dumps(valid_answers["en"]),
        "STOP"
    ),
    (
        "English instead of Kannada",
        "kn",
        json.dumps(valid_answers["en"]),
        "STOP"
    ),
    (
        "Unexpected JSON field",
        "en",
        json.dumps({
            **valid_answers["en"],
            "extra": "Unexpected content"
        }),
        "STOP"
    ),
    (
        "Malformed JSON",
        "en",
        "Invalid JSON response",
        "STOP"
    ),
    (
        "Incomplete AI response",
        "en",
        json.dumps(valid_answers["en"]),
        "MAX_TOKENS"
    ),
    (
        "Missing finish reason",
        "en",
        json.dumps(valid_answers["en"]),
        None
    )
]

for label, language, text, finish_reason in tests:

    result = run_test(
        language, text, finish_reason,
        expected_calls=2 if label in (
            "English instead of Tamil",
            "English instead of Kannada"
        ) else 1
    )

    assert result["status"] == "generation_failed", result
    assert result["error"] == "invalid_answer"

    assert result["safe_response"] == (
        get_safe_fallback(language)
    )

    assert "advice" not in result

    print(label + ": PASS")

print("\nTotal passed: 9/9")
