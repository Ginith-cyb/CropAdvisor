import json
import httpx

from unittest.mock import patch
from answer_generator import generate_answer

prepared = {
    "status": "matched",
    "language": "en",
    "intent": "crop_symptom",
    "question": "Why are my tomato leaves yellow?",
    "resolved_question": "Why are my tomato leaves yellow?",
    "history": [],
    "knowledge_context": "Inspect soil moisture and leaves.",
    "sources": []
}


def mock_response(advice, follow_up):

    return httpx.Response(
        200,
        request=httpx.Request(
            "POST",
            "https://example.org"
        ),
        json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "advice": advice,
                            "follow_up_question": follow_up
                        })
                    }]
                }
            }]
        }
    )


tests = [
    (
        "Safe agricultural response",
        "Inspect the affected leaves.",
        "When did the symptoms begin?",
        "success"
    ),
    (
        "Unverified numerical quantity",
        "Synthetic test quantity: 10 grams.",
        "When did the symptoms begin?",
        "generation_failed"
    ),
    (
        "Unverified concentration",
        "Synthetic test concentration: 5%.",
        "When did the symptoms begin?",
        "generation_failed"
    ),
    (
        "Unsafe follow-up question",
        "Inspect the plant.",
        "Synthetic test quantity: 5 ml?",
        "generation_failed"
    ),
    (
        "Unicode quantity bypass",
        "Synthetic test quantity: ５ｍｌ.",
        "When did the symptoms begin?",
        "generation_failed"
    )
]

with patch.dict(
    "os.environ",
    {"GEMINI_API_KEY": "synthetic-test-key"}
):

    for label, advice, follow_up, expected in tests:

        with patch(
            "answer_generator.httpx.post",
            return_value=mock_response(advice, follow_up)
        ) as request:

            result = generate_answer(prepared)

            assert result["status"] == expected, result

            assert request.call_count == 1

            if expected == "generation_failed":

                assert result["error"] == "unsafe_answer"
                assert "advice" not in result
                assert "follow_up_question" not in result

            else:

                assert result["advice"] == advice

            print(label + ": PASS")

print("\nTotal passed: 5/5")
