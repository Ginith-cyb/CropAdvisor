import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import create_app
from conversation_context import get_conversation_context
from database import get_connection
from session_repository import create_session

ORIGIN = "http://localhost:5173"


def gemini_resp(payload, status=200):
    return httpx.Response(
        status,
        request=httpx.Request("POST", "https://example.org"),
        json={
            "candidates": [{
                "finishReason": "STOP",
                "content": {"parts": [{"text": json.dumps(payload, ensure_ascii=False)}]},
            }]
        },
    )


class Phase5MemoryReplayTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name) / "phase5.db"
        self.app = create_app(db_path=self.db, frontend_origin=ORIGIN, secure_cookies=False)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)
        with get_connection(self.db) as c:
            c.executemany("INSERT INTO users(user_id, google_sub) VALUES (?, ?)", [("u1", "s1"), ("u2", "s2")])
        self.client.cookies.set("cropadvisor_session", create_session("u1", db_path=self.db)["token"])
        self.client.headers.update({"Origin": ORIGIN})
        self.chat = self.client.post("/chats", json={}).json()["conversation_id"]

    def test_clarification_and_followup_preserved_and_report_ineligible(self):
        clarify_cls = gemini_resp({
            "language": "en",
            "intent": "crop_symptom",
            "resolved_question": "My plant has a problem.",
            "needs_clarification": True,
        })
        followup_cls = gemini_resp({
            "language": "en",
            "intent": "crop_symptom",
            "resolved_question": "Tomato plant leaves are turning yellow.",
            "needs_clarification": False,
        })
        followup_gen = gemini_resp({
            "advice": "Inspect older tomato leaves and check soil moisture.",
            "follow_up_question": "Are the yellow leaves near the bottom?",
        })
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post", side_effect=[clarify_cls, followup_cls, followup_gen]
        ) as post:
            r1 = self.client.post(f"/chats/{self.chat}/messages", json={
                "question": "My plant has a problem",
                "language": "en",
                "request_id": "c1",
            })
            self.assertEqual(r1.status_code, 200)
            self.assertFalse(r1.json()["report_eligible"])
            self.assertEqual(r1.json()["messages_saved"], 0)

            r2 = self.client.post(f"/chats/{self.chat}/messages", json={
                "question": "Tomato leaves are turning yellow",
                "language": "en",
                "request_id": "c2",
            })
            self.assertEqual(r2.status_code, 200)
            self.assertTrue(r2.json()["report_eligible"])
            self.assertEqual(r2.json()["messages_saved"], 2)

            # Verify classifier on turn 2 received turn 1 clarification Q&A in previous_messages.
            cls2_payload = json.loads(post.call_args_list[1].kwargs["json"]["contents"][0]["parts"][0]["text"])
            self.assertEqual(len(cls2_payload["previous_messages"]), 2)
            self.assertEqual(cls2_payload["previous_messages"][0]["content"], "My plant has a problem")
            self.assertIn("which crop is affected", cls2_payload["previous_messages"][1]["content"])

    def test_safe_fallback_saved_without_rejected_advice_and_infra_failure_not_saved(self):
        cls_ok = gemini_resp({
            "language": "en",
            "intent": "crop_symptom",
            "resolved_question": "Tomato leaves are yellow.",
            "needs_clarification": False,
        })
        unsafe_gen = gemini_resp({
            "advice": "REJECTED_MODEL_ADVICE: Apply 10 grams of chemical.",
            "follow_up_question": "When did it start?",
        })
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post", side_effect=[cls_ok, unsafe_gen]
        ):
            r = self.client.post(f"/chats/{self.chat}/messages", json={
                "question": "Tomato leaves are yellow",
                "language": "en",
                "request_id": "sf1",
            })
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["response_kind"], "safety_fallback")
        self.assertFalse(r.json()["report_eligible"])
        ctx = get_conversation_context("u1", self.chat, db_path=self.db)["messages"]
        self.assertEqual(len(ctx), 2)
        self.assertNotIn("REJECTED_MODEL_ADVICE", json.dumps(ctx))
        self.assertIn("could not verify a safe recommendation", ctx[1]["content"])

        # Temporary infrastructure failure (HTTP 429 on classifier) must NOT enter memory.
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post", return_value=gemini_resp({}, status=429)
        ):
            r_fail = self.client.post(f"/chats/{self.chat}/messages", json={
                "question": "Another tomato question",
                "language": "en",
                "request_id": "infra1",
            })
        self.assertEqual(r_fail.status_code, 200)
        self.assertTrue(r_fail.json()["temporary_failure"])
        ctx_after = get_conversation_context("u1", self.chat, db_path=self.db)["messages"]
        self.assertEqual(len(ctx_after), 2)
        self.assertNotIn("Another tomato question", json.dumps(ctx_after))

    def test_location_confirmation_preserved_and_duplicate_replay_recovers_answer(self):
        weather_cls = gemini_resp({
            "language": "en",
            "intent": "weather",
            "resolved_question": "Will it rain tomorrow?",
            "needs_clarification": False,
        })
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post", return_value=weather_cls
        ):
            r_loc = self.client.post(f"/chats/{self.chat}/messages", json={
                "question": "Will it rain tomorrow?",
                "language": "en",
                "request_id": "w1",
            })
        self.assertEqual(r_loc.json()["weather_status"], "location_confirmation_required")
        ctx = get_conversation_context("u1", self.chat, db_path=self.db)["messages"]
        self.assertEqual(len(ctx), 2)
        self.assertIn("confirm your farm location", ctx[1]["content"])

        # Duplicate request recovery returns answer without stale speech_text or weather.
        ok_cls = gemini_resp({
            "language": "en",
            "intent": "crop_symptom",
            "resolved_question": "Tomato leaves are yellow.",
            "needs_clarification": False,
        })
        ok_gen = gemini_resp({
            "advice": "Inspect lower tomato leaves for spots.",
            "follow_up_question": "Are older leaves affected first?",
        })
        req_body = {"question": "Tomato leaves are yellow", "language": "en", "request_id": "dup1"}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "synthetic-key"}), patch(
            "gemini_client.httpx.post", side_effect=[ok_cls, ok_gen]
        ) as post:
            first = self.client.post(f"/chats/{self.chat}/messages", json=req_body).json()
            replay = self.client.post(f"/chats/{self.chat}/messages", json=req_body).json()
        self.assertEqual(post.call_count, 2)
        self.assertEqual(replay["status"], "already_completed")
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["message_id"], first["message_id"])
        self.assertEqual(replay["answer"]["advice"], first["answer"]["advice"])
        self.assertNotIn("speech_text", replay)
        self.assertNotIn("weather", replay)

        # User isolation and oversized message truncation in context.
        with self.assertRaises(PermissionError):
            get_conversation_context("u2", self.chat, db_path=self.db)
        ctx_short = get_conversation_context("u1", self.chat, max_chars=20, db_path=self.db)
        self.assertEqual(ctx_short["message_count"], 1)
        self.assertLessEqual(ctx_short["character_count"], 20)


if __name__ == "__main__":
    unittest.main(verbosity=2)
