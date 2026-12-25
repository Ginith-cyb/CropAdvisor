"""Persistent in-process Whisper Small engine for CropAdvisor Voice AI."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

from faster_whisper import WhisperModel
import numpy as np

SUPPORTED_LANGUAGES = ("en", "ta", "kn")
CONFIDENCE_THRESHOLD = 0.60
MARGIN_THRESHOLD = 0.15


def _default_cpu_threads() -> int:
    env_val = os.getenv("VOICE_WHISPER_THREADS")
    if env_val:
        try:
            return max(1, int(env_val))
        except ValueError:
            pass
    logical = os.cpu_count() or 4
    # Physical cores typically equal logical // 2 on SMT CPUs; cap at 6 to avoid thread contention.
    return min(6, max(4, logical // 2))


class WhisperEngine:
    """Keeps a single Whisper Small model resident in memory for detection and English STT."""

    def __init__(
        self,
        model_size: str = "small",
        device: str = "cpu",
        compute_type: str = "int8",
        cpu_threads: Optional[int] = None,
        local_files_only: bool = True,
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self.cpu_threads = cpu_threads if cpu_threads is not None else _default_cpu_threads()
        self.local_files_only = local_files_only
        self._model: Optional[WhisperModel] = None
        self._load_lock = threading.Lock()
        self.load_seconds: Optional[float] = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> WhisperModel:
        """Load Whisper Small once (thread-safe), pre-warm kernels, and return the instance."""
        if self._model is not None:
            return self._model

        with self._load_lock:
            if self._model is None:
                start = time.perf_counter()
                model = WhisperModel(
                    self.model_size,
                    device=self.device,
                    compute_type=self.compute_type,
                    cpu_threads=self.cpu_threads,
                    local_files_only=self.local_files_only,
                )
                # Pre-warm CTranslate2 CPU kernels with 0.2s of silence so the first request is warm.
                segments, _ = model.transcribe(np.zeros(3200, dtype=np.float32), language="en")
                for _ in segments:
                    pass
                self._model = model
                self.load_seconds = round(time.perf_counter() - start, 3)
        return self._model

    @staticmethod
    def _evaluate_language(info: Any) -> dict[str, Any]:
        """Apply the exact confidence/margin thresholds from language_detector.py."""
        scores = sorted(
            [
                (lang, prob)
                for lang, prob in info.all_language_probs
                if lang in SUPPORTED_LANGUAGES
            ],
            key=lambda item: item[1],
            reverse=True,
        )
        language, confidence = scores[0]
        margin = confidence - scores[1][1]

        needs_confirmation = (
            confidence < CONFIDENCE_THRESHOLD
            or margin < MARGIN_THRESHOLD
            or info.language not in SUPPORTED_LANGUAGES
        )

        return {
            "language": language,
            "confidence": round(confidence * 100, 2),
            "margin": round(margin * 100, 2),
            "needs_confirmation": needs_confirmation,
        }

    def transcribe_english(self, audio_path: Path | str) -> dict[str, Any]:
        """Transcribe an audio file in English using the resident Whisper model."""
        model = self.load()
        segments, _ = model.transcribe(str(audio_path), language="en")
        text = " ".join(segment.text.strip() for segment in segments)
        return {
            "language": "en",
            "engine": "whisper-small",
            "text": text,
        }

    def detect_and_maybe_transcribe(self, audio_path: Path | str) -> dict[str, Any]:
        """Run language detection once; reuse segments if confidently English."""
        model = self.load()
        audio_str = str(audio_path)
        segments, info = model.transcribe(audio_str)
        detection = self._evaluate_language(info)

        if detection["needs_confirmation"]:
            return {
                "status": "confirmation_required",
                **detection,
            }

        detected_lang = detection["language"]
        if detected_lang == "en":
            if info.language == "en":
                text = " ".join(segment.text.strip() for segment in segments)
                return {
                    "status": "success",
                    "language": "en",
                    "engine": "whisper-small",
                    "text": text,
                }
            return {
                "status": "success",
                **self.transcribe_english(audio_str),
            }

        return {
            "status": "detected",
            "language": detected_lang,
        }
