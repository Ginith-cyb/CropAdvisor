"""Unit and integration tests for Voice AI TTS routing, fallback, and error reporting."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

VOICE_DIR = Path(__file__).resolve().parent
if str(VOICE_DIR) not in sys.path:
    sys.path.insert(0, str(VOICE_DIR))

import app as voice_app  # noqa: E402
from offline_tts import OfflineTTSUnavailableError  # noqa: E402


FAKE_MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 64


class TestVoiceTTSRouting(unittest.TestCase):
    def setUp(self) -> None:
        # Use TestClient without running lifespan startup (no real model warmup needed for routing tests)
        self.client = TestClient(voice_app.app)

    def test_auto_mode_uses_offline_even_when_worker_state_is_loading_or_restarting(self) -> None:
        for worker_state in ("loading", "restarting", "stopped", "crashed"):
            with self.subTest(worker_state=worker_state):
                mocked_status = {
                    "capable": True,
                    "available": False,
                    "engine": "mms-tts",
                    "state": worker_state,
                    "models": {
                        "en": {"ready": True},
                        "ta": {"ready": True},
                        "kn": {"ready": True},
                    },
                    "ffmpeg_ready": True,
                }

                async def fake_offline_synth(text: str, language: str):
                    return FAKE_MP3, {"model": "facebook/mms-tts-tam", "loaded_languages": ["ta"]}

                with (
                    patch.dict("os.environ", {"FISH_API_KEY": ""}, clear=False),
                    patch.object(voice_app.offline_tts, "get_status", return_value=mocked_status),
                    patch.object(voice_app.offline_tts, "synthesize", side_effect=fake_offline_synth),
                ):
                    resp = self.client.post(
                        "/synthesize",
                        json={"text": "வணக்கம்.", "language": "ta", "mode": "auto"},
                    )

                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.headers.get("X-TTS-Engine"), "mms-tts")
                self.assertEqual(resp.headers.get("X-TTS-Fallback-Used"), "true")
                self.assertEqual(resp.headers.get("X-TTS-Fallback-Reason"), "missing_api_key")
                self.assertEqual(resp.content, FAKE_MP3)

    def test_auto_mode_reports_actual_offline_error_not_missing_api_key(self) -> None:
        mocked_status = {
            "capable": True,
            "available": True,
            "engine": "mms-tts",
            "state": "ready",
            "models": {"en": {"ready": True}, "ta": {"ready": True}, "kn": {"ready": True}},
            "ffmpeg_ready": True,
        }

        async def fail_timeout(_text: str, _language: str):
            raise OfflineTTSUnavailableError(
                reason="offline_tts_timeout",
                detail="Offline neural TTS synthesis timed out.",
                status_code=504,
            )

        with (
            patch.dict("os.environ", {"FISH_API_KEY": ""}, clear=False),
            patch.object(voice_app.offline_tts, "get_status", return_value=mocked_status),
            patch.object(voice_app.offline_tts, "synthesize", side_effect=fail_timeout),
        ):
            resp = self.client.post(
                "/synthesize",
                json={"text": "வணக்கம்.", "language": "ta", "mode": "auto"},
            )

        self.assertEqual(resp.status_code, 504)
        body = resp.json()
        self.assertEqual(body["error_code"], "tts_offline_unavailable")
        self.assertEqual(body["reason"], "offline_tts_timeout")
        self.assertEqual(body["detail"], "Offline neural TTS synthesis timed out.")
        self.assertNotIn("API key", body["detail"])
        self.assertEqual(body["online_fallback_reason"], "missing_api_key")

    def test_auto_mode_reports_missing_offline_dependency_when_incapable(self) -> None:
        mocked_status = {
            "capable": False,
            "available": False,
            "engine": "mms-tts",
            "state": "stopped",
            "models": {"en": {"ready": True}, "ta": {"ready": True}, "kn": {"ready": True}},
            "ffmpeg_ready": False,
        }

        with (
            patch.dict("os.environ", {"FISH_API_KEY": ""}, clear=False),
            patch.object(voice_app.offline_tts, "get_status", return_value=mocked_status),
        ):
            resp = self.client.post(
                "/synthesize",
                json={"text": "Hello.", "language": "en", "mode": "auto"},
            )

        self.assertEqual(resp.status_code, 503)
        body = resp.json()
        self.assertEqual(body["reason"], "ffmpeg_missing")
        self.assertIn("FFmpeg", body["detail"])

    def test_online_mode_still_reports_missing_api_key(self) -> None:
        with patch.dict("os.environ", {"FISH_API_KEY": ""}, clear=False):
            resp = self.client.post(
                "/synthesize",
                json={"text": "Hello.", "language": "en", "mode": "online"},
            )

        self.assertEqual(resp.status_code, 503)
        body = resp.json()
        self.assertEqual(body["reason"], "missing_api_key")

    def test_offline_mode_bypasses_online_client_and_returns_mms_tts(self) -> None:
        async def fake_offline_synth(_text: str, language: str):
            return FAKE_MP3, {"model": "facebook/mms-tts-kan", "loaded_languages": [language]}

        with (
            patch.object(voice_app.tts_client, "synthesize", side_effect=AssertionError("Online TTS must not be called")),
            patch.object(voice_app.offline_tts, "synthesize", side_effect=fake_offline_synth),
        ):
            resp = self.client.post(
                "/synthesize",
                json={"text": "ನಮಸ್ಕಾರ.", "language": "kn", "mode": "offline"},
            )

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("X-TTS-Engine"), "mms-tts")
        self.assertEqual(resp.headers.get("X-TTS-Mode"), "offline")
        self.assertEqual(resp.headers.get("X-TTS-Fallback-Used"), "false")
        self.assertEqual(resp.content, FAKE_MP3)


if __name__ == "__main__":
    unittest.main()
