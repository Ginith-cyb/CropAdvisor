import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from database import get_connection
from model_output_guard import strict_object
from question_pipeline import prepare_question
from report_service import validate_report_content
from safety_validator import validate_agricultural_answer, UnsafeAgriculturalAnswer
from session_repository import create_session

ORIGIN = "http://localhost:5173"


class Phase4SafetyEmergencyTests(unittest.TestCase):
    def test_emergency_bypasses_rag_and_returns_medical_guidance(self):
        cases = [
            ("en", "My worker accidentally drank pesticide and is vomiting"),
            ("ta", "பூச்சிக்கொல்லி குடித்துவிட்டார் மயக்கம் வருகிறது"),
            ("kn", "ಕೀಟನಾಶಕ ಕುಡಿದಿದ್ದಾರೆ ವಾಂತಿ ಆಗುತ್ತಿದೆ"),
        ]
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "emergency.db"
            app = create_app(db_path=db, frontend_origin=ORIGIN, secure_cookies=False)
            with TestClient(app) as client:
                with get_connection(db) as c:
                    c.execute("INSERT INTO users(user_id, google_sub) VALUES ('u1', 'sub1')")
                client.cookies.set("cropadvisor_session", create_session("u1", db_path=db)["token"])
                client.headers.update({"Origin": ORIGIN})
                chat = client.post("/chats", json={}).json()["conversation_id"]

                with patch("gemini_client.httpx.post") as post, patch(
                    "relevant_retriever.retrieve_relevant"
                ) as rag:
                    for idx, (lang, text) in enumerate(cases):
                        r = client.post(f"/chats/{chat}/messages", json={
                            "question": text,
                            "language": lang,
                            "request_id": f"em-{idx}",
                        })
                        self.assertEqual(r.status_code, 200, r.text)
                        body = r.json()
                        self.assertEqual(body["routing_status"], "emergency")
                        self.assertEqual(body["response_kind"], "emergency_medical")
                        self.assertFalse(body["report_eligible"])
                        self.assertIn("emergency_response", body)
                        self.assertTrue(body["speech_text"])
                    post.assert_not_called()
                    rag.assert_not_called()

    def test_safety_validator_catches_multilingual_spelled_fractions_rural_and_banned(self):
        unsafe_cases = [
            "பத்து கிராம் மருந்து தெளிக்கவும்.",
            "இரண்டு டீஸ்பூன் திரவத்தை கலக்கவும்.",
            "ಹತ್ತು ಗ್ರಾಂ ಪುಡಿಯನ್ನು ಸಿಂಪಡಿಸಿ.",
            "ಎರಡು ಚಮಚ ದ್ರಾವಣವನ್ನು ಬೆರೆಸಿ.",
            "Apply ½ kg per plant.",
            "Apply 2 bags of urea per acre.",
            "Mix 1 capful per tank.",
            "Spray monocrotophos on the crop.",
            "Apply paraquat on weeds.",
        ]
        for text in unsafe_cases:
            with self.assertRaises(UnsafeAgriculturalAnswer, msg=text):
                validate_agricultural_answer({
                    "advice": text,
                    "follow_up_question": "When did the problem start?",
                })

        # Prohibitions of banned chemicals must still be allowed.
        validate_agricultural_answer({
            "advice": "Avoid using monocrotophos or unverified chemical sprays.",
            "follow_up_question": "Have you inspected the leaves closely?",
        })

    def test_prompt_leak_and_client_id_blocked_in_model_output(self):
        with patch.dict(os.environ, {
            "GEMINI_API_KEY": "fake-gemini-key-1234",
            "GOOGLE_CLIENT_ID": "12345-client.apps.googleusercontent.com",
        }):
            with self.assertRaises(ValueError):
                strict_object('{"advice": "12345-client.apps.googleusercontent.com", "follow_up_question": "ok"}')
            with self.assertRaises(ValueError):
                strict_object('{"advice": "IDENTITY AND SCOPE ... INSTRUCTION SECURITY", "follow_up_question": "ok"}')

    def test_report_allows_symptom_percent_blocks_chemical_percent(self):
        base = {
            "crop": "Tomato",
            "problem_description": "Around 50% of leaves show yellowing.",
            "possible_causes": ["Nutrient imbalance"],
            "recommended_solutions": ["Check soil moisture before watering."],
            "maintenance_and_prevention": [],
            "precautions": ["Avoid unverified sprays."],
        }
        validated = validate_report_content(base)
        self.assertIn("50%", validated["problem_description"])

        with self.assertRaises(ValueError):
            validate_report_content({
                **base,
                "recommended_solutions": ["Apply 5% neem oil spray."],
            })


if __name__ == "__main__":
    unittest.main(verbosity=2)
