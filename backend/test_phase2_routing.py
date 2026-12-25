import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import create_app
from answer_generator import generate_answer
from database import get_connection
from gemini_client import request_gemini
from question_pipeline import prepare_question
from session_repository import create_session
from weather_gateway import weather_facts
from test_weather_advisory import fixture as weather_fixture

ORIGIN = "http://localhost:5173"


def gemini_json_response(data, status=200, finish="STOP"):
    return httpx.Response(
        status,
        request=httpx.Request("POST", "https://example.org"),
        json={
            "candidates": [{
                "finishReason": finish,
                "content": {"parts": [{"text": json.dumps(data, ensure_ascii=False)}]},
            }]
        },
    )


class Phase2RoutingTests(unittest.TestCase):
    def test_no_knowledge_allows_bounded_general_ai_guidance(self):
        cls = {
            "status": "success",
            "language": "en",
            "intent": "crop_recommendation",
            "resolved_question": "Can I grow ragi in Karnataka?",
            "needs_clarification": False,
        }
        with patch("question_pipeline.classify", return_value=cls):
            prepared = prepare_question("Can I grow ragi in Karnataka?")
        self.assertEqual(prepared["status"], "no_knowledge")
        self.assertEqual(prepared["guidance_mode"], "general_ai_guidance")
        self.assertEqual(prepared["sources"], [])

        ai_payload = {
            "advice": "Ragi is commonly grown in dryland regions of Karnataka depending on seasonal rainfall and soil drainage.",
            "follow_up_question": "What type of soil and water availability does your field have?",
        }
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post", return_value=gemini_json_response(ai_payload)
        ) as post:
            ans = generate_answer(prepared)
        self.assertEqual(ans["status"], "success")
        self.assertEqual(ans["guidance_mode"], "general_ai_guidance")
        self.assertEqual(ans["sources"], [])
        sent_sys = post.call_args.kwargs["json"]["systemInstruction"]["parts"][0]["text"]
        self.assertIn("No verified local knowledge-base record matched", sent_sys)

    def test_selected_language_preserved_for_short_followup(self):
        cls = {
            "status": "success",
            "language": "en",
            "intent": "crop_yield",
            "resolved_question": "கத்தரிக்காய் காய்கள் சிறியதாக உள்ளன, என்ன செய்ய வேண்டும்?",
            "needs_clarification": False,
        }
        with patch("question_pipeline.classify", return_value=cls) as mock_cls:
            prepared = prepare_question("Yes", history=[{"role": "assistant", "content": "காய்கள் சிறியதாக உள்ளதா?"}], selected_language="ta")
        self.assertEqual(mock_cls.call_args.kwargs["selected_language"], "ta")
        self.assertEqual(prepared["language"], "ta")
        self.assertEqual(prepared["guidance_mode"], "knowledge_grounded")

    def test_weather_allows_non_weather_agronomic_digits_blocks_weather_numbers(self):
        facts = weather_facts(weather_fixture())
        prepared = {
            "status": "matched",
            "language": "en",
            "intent": "weather",
            "question": "Should I irrigate tomorrow?",
            "resolved_question": "Should I irrigate tomorrow?",
            "knowledge_context": "[]",
            "sources": [],
            "history": [],
            "weather_facts": facts,
        }
        ok_resp = gemini_json_response({
            "advice": "Check soil moisture 2 inches below the surface before watering and observe for 3 days.",
            "follow_up_question": "Which crop are you growing?",
        })
        bad_resp = gemini_json_response({
            "advice": "Tomorrow temperature will reach 30 degrees Celsius with 0 mm rain.",
            "follow_up_question": "Which crop are you growing?",
        })
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}):
            with patch("gemini_client.httpx.post", return_value=ok_resp):
                self.assertEqual(generate_answer(prepared)["status"], "success")
            with patch("gemini_client.httpx.post", return_value=bad_resp):
                self.assertEqual(generate_answer(prepared)["status"], "generation_failed")

    def test_http_500_retried_in_gemini_client(self):
        attempts = []
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post",
            side_effect=[gemini_json_response({}, status=500), gemini_json_response({"ok": True}, status=200)],
        ), patch("gemini_client.time.sleep"):
            resp = request_gemini("fake-model", {}, attempts)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(attempts, [500, 200])

    def test_api_exposes_guidance_mode_for_general_vs_grounded(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "phase2.db"
            app = create_app(db_path=db, frontend_origin=ORIGIN, secure_cookies=False)
            with TestClient(app) as client:
                with get_connection(db) as c:
                    c.execute("INSERT INTO users(user_id, google_sub) VALUES ('u1', 'sub1')")
                client.cookies.set("cropadvisor_session", create_session("u1", db_path=db)["token"])
                client.headers.update({"Origin": ORIGIN})
                chat = client.post("/chats", json={}).json()["conversation_id"]

                cls_resp = gemini_json_response({
                    "language": "en",
                    "intent": "fertilizer",
                    "resolved_question": "What fertilizer should I use for paddy?",
                    "needs_clarification": False,
                })
                gen_resp = gemini_json_response({
                    "advice": "Conduct a soil test before applying fertilizers to paddy so nutrients match field needs.",
                    "follow_up_question": "What growth stage is your paddy crop currently in?",
                })
                with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
                    "gemini_client.httpx.post", side_effect=[cls_resp, gen_resp]
                ):
                    r = client.post(f"/chats/{chat}/messages", json={
                        "question": "What fertilizer should I use for paddy?",
                        "language": "en",
                        "request_id": "p2-req1",
                    })
                self.assertEqual(r.status_code, 200, r.text)
                body = r.json()
                self.assertEqual(body["status"], "success")
                self.assertEqual(body["guidance_mode"], "general_ai_guidance")
                self.assertEqual(body["answer"]["guidance_mode"], "general_ai_guidance")
                self.assertEqual(body["answer"]["sources"], [])
                self.assertEqual(body["messages_saved"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
