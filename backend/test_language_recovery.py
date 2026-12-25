import json
import unittest
import httpx

from unittest.mock import patch

from response_validator import (
    validate_language,
    RecoverableLanguageError
)
from answer_generator import generate_answer
from safety_validator import UnsafeAgriculturalAnswer


TA = {
    "advice": "மண்ணின் ஈரப்பதத்தை சரிபார்க்கவும்.",
    "follow_up_question": "பிரச்சனை எப்போது தொடங்கியது?"
}

KN = {
    "advice": "ಮಣ್ಣಿನ ತೇವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ.",
    "follow_up_question": "ಸಮಸ್ಯೆ ಯಾವಾಗ ಪ್ರಾರಂಭವಾಯಿತು?"
}

BAD_TA = {
    **TA,
    "advice": "தற்போதைய வானிலை வறண்ட நிலைய Lவ க்கிறது."
}

BAD_KN = {
    **KN,
    "advice": "ಮಣ್ಣಿನ ತೇLವಾಂಶವನ್ನು ಪರಿಶೀಲಿಸಿ."
}


def response(answer=None, status=200):

    return httpx.Response(
        status,
        request=httpx.Request(
            "POST", "https://example.org"
        ),
        json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {
                    "parts": [{
                        "text": json.dumps(
                            answer, ensure_ascii=False
                        )
                    }]
                }
            }],
            "usageMetadata": {
                "promptTokenCount": 10,
                "candidatesTokenCount": 5,
                "totalTokenCount": 15
            }
        }
    )


def prepared(language):

    return {
        "status": "matched",
        "language": language,
        "intent": "crop_symptom",
        "question": "Synthetic test question",
        "resolved_question": "Synthetic test question",
        "history": [],
        "knowledge_context": "Synthetic reference",
        "sources": []
    }


class LanguageRecoveryTests(unittest.TestCase):

    def call(self, language, responses):

        with patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "synthetic-test-key"}
        ), patch(
            "answer_generator.httpx.post",
            side_effect=responses
        ) as request, patch(
            "gemini_client.time.sleep"
        ):

            result = generate_answer(prepared(language))

            return result, request.call_count

    def test_tamil_corruption(self):

        with self.assertRaises(RecoverableLanguageError):
            validate_language(BAD_TA["advice"], "ta")

    def test_kannada_corruption(self):

        with self.assertRaises(RecoverableLanguageError):
            validate_language(BAD_KN["advice"], "kn")

    def test_legitimate_technical_terms(self):

        self.assertTrue(
            validate_language(
                "NPK " + TA["advice"], "ta"
            )
        )

        self.assertTrue(
            validate_language(
                "pH " + KN["advice"], "kn"
            )
        )

    def test_tamil_recovery(self):

        result, calls = self.call(
            "ta", [response(BAD_TA), response(TA)]
        )

        self.assertEqual(calls, 2)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["advice"], TA["advice"])
        self.assertEqual(result["http_attempts"], [200, 200])
        self.assertEqual(
            result["usage"]["totalTokenCount"], 30
        )

    def test_kannada_recovery(self):

        result, calls = self.call(
            "kn", [response(BAD_KN), response(KN)]
        )

        self.assertEqual(calls, 2)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["advice"], KN["advice"])

    def test_persistent_corruption(self):

        result, calls = self.call(
            "ta", [response(BAD_TA), response(BAD_TA)]
        )

        self.assertEqual(calls, 2)
        self.assertEqual(result["status"], "generation_failed")
        self.assertEqual(result["error"], "invalid_answer")
        self.assertIn("safe_response", result)
        self.assertNotIn("advice", result)

    def test_no_third_request_after_transport_retry(self):

        result, calls = self.call(
            "ta", [response(status=503), response(BAD_TA)]
        )

        self.assertEqual(calls, 2)
        self.assertEqual(result["status"], "generation_failed")
        self.assertEqual(result["http_attempts"], [503, 200])
        self.assertNotIn("advice", result)

    def test_correction_request_failure(self):

        result, calls = self.call(
            "ta", [response(BAD_TA), response(status=503)]
        )

        self.assertEqual(calls, 2)
        self.assertEqual(result["status"], "generation_failed")
        self.assertEqual(result["http_attempts"], [200, 503])
        self.assertNotIn("advice", result)

    def test_unsafe_answer_not_regenerated(self):

        with patch(
            "answer_generator.validate_agricultural_answer",
            side_effect=UnsafeAgriculturalAnswer(
                "Synthetic unsafe response"
            )
        ):

            result, calls = self.call(
                "ta", [response(BAD_TA)]
            )

        self.assertEqual(calls, 1)
        self.assertEqual(result["error"], "unsafe_answer")
        self.assertNotIn("advice", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
