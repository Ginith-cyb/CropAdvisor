"""Modular offline Text-to-Speech engines for CropAdvisor.

Primary offline engine: persistent Meta MMS-TTS worker (facebook/mms-tts-eng, tam, kan)
running inside voice/.venv-indic with lazy loading and LRU caching.
Diagnostic engine: external eSpeak NG CLI (used ONLY when explicitly selected via mode='espeak').
"""

from __future__ import annotations

import asyncio
import atexit
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Any, Optional

from fastapi.concurrency import run_in_threadpool
from huggingface_hub import try_to_load_from_cache

try:
    from . import voice_router
    from .tts_client import TTSValidationError, _is_valid_mp3_response
    from .worker_manager import (
        IndicWorkerProcess,
        InferenceTimeoutError,
        WorkerUnavailableError,
        get_process_memory_mb,
    )
except ImportError:
    import voice_router
    from tts_client import TTSValidationError, _is_valid_mp3_response
    from worker_manager import (
        IndicWorkerProcess,
        InferenceTimeoutError,
        WorkerUnavailableError,
        get_process_memory_mb,
    )

logger = logging.getLogger("cropadvisor.voice.offline_tts")

BASE_DIR = Path(__file__).resolve().parent
NEURAL_TTS_WORKER_SCRIPT = BASE_DIR / "neural_tts_worker.py"

NEURAL_TTS_ENGINE = "mms-tts"
NEURAL_TTS_LICENSE = "CC-BY-NC-4.0"
SUPPORTED_OFFLINE_LANGUAGES = ("en", "ta", "kn")

MMS_MODEL_REPOS = {
    "en": "facebook/mms-tts-eng",
    "ta": "facebook/mms-tts-tam",
    "kn": "facebook/mms-tts-kan",
}
MMS_REQUIRED_FILES = (
    "config.json",
    "model.safetensors",
    "special_tokens_map.json",
    "tokenizer_config.json",
    "vocab.json",
)

ESPEAK_ENGINE = "espeak-ng"
ESPEAK_LICENSE = "GPL-3.0-or-later"
DEFAULT_ESPEAK_VOICES = {"en": "en", "ta": "ta", "kn": "kn"}
ESPEAK_VOICE_ENV = {"en": "ESPEAK_VOICE_EN", "ta": "ESPEAK_VOICE_TA", "kn": "ESPEAK_VOICE_KN"}
WINDOWS_DEFAULT_ESPEAK_PATHS = (
    Path(r"C:\Program Files\eSpeak NG\espeak-ng.exe"),
    Path(r"C:\Program Files (x86)\eSpeak NG\espeak-ng.exe"),
)


class OfflineTTSUnavailableError(RuntimeError):
    """Raised when an offline TTS engine is unavailable, timed out, or failed."""

    def __init__(self, reason: str, detail: Optional[str] = None, status_code: int = 503) -> None:
        self.reason = reason
        self.status_code = status_code
        self.detail = detail or "Offline TTS engine is unavailable."
        super().__init__(self.detail)


def _env_float(name: str, default: float, minimum: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, float(raw))
    except ValueError:
        return default


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return min(maximum, max(minimum, int(raw)))
    except ValueError:
        return default


def _sanitized_subprocess_env() -> dict[str, str]:
    """Return process env with Fish Audio credentials stripped before spawning subprocesses."""
    env = os.environ.copy()
    for key in list(env.keys()):
        upper = key.upper()
        if upper == "FISH_API_KEY" or upper.startswith("FISH_"):
            env.pop(key, None)
    return env


def find_espeak_ng() -> Optional[Path]:
    """Locate espeak-ng executable from ESPEAK_NG_PATH, PATH, or standard Windows directories."""
    env_path = os.getenv("ESPEAK_NG_PATH", "").strip()
    if env_path:
        candidate = Path(env_path)
        if candidate.is_file():
            return candidate

    which_path = shutil.which("espeak-ng") or shutil.which("espeak-ng.exe")
    if which_path:
        return Path(which_path)

    for default_path in WINDOWS_DEFAULT_ESPEAK_PATHS:
        if default_path.is_file():
            return default_path

    return None


_FFMPEG_CACHE: Optional[Path] = None


def find_ffmpeg() -> Optional[Path]:
    """Locate ffmpeg executable on PATH (cached once found)."""
    global _FFMPEG_CACHE
    if _FFMPEG_CACHE is not None and _FFMPEG_CACHE.is_file():
        return _FFMPEG_CACHE
    which_path = shutil.which("ffmpeg")
    _FFMPEG_CACHE = Path(which_path) if which_path else None
    return _FFMPEG_CACHE


def check_mms_models_cached() -> dict[str, Any]:
    """Check whether all three MMS-TTS Safetensors models are cached locally without loading them."""
    per_lang: dict[str, Any] = {}
    all_ready = True
    for lang, repo_id in MMS_MODEL_REPOS.items():
        missing: list[str] = []
        for fname in MMS_REQUIRED_FILES:
            cached = try_to_load_from_cache(repo_id=repo_id, filename=fname)
            if not isinstance(cached, str) or not Path(cached).is_file():
                missing.append(fname)
        lang_ready = len(missing) == 0
        if not lang_ready:
            all_ready = False
        per_lang[lang] = {
            "ready": lang_ready,
            "repo_id": repo_id,
            "local_files_only": True,
            "missing_files": missing,
        }
    return {"all_ready": all_ready, "models": per_lang}


def validate_tts_input(text: str, language: str, max_chars: int) -> tuple[str, str]:
    """Validate synthesis text and language code without logging private query text."""
    norm_lang = (language or "").strip().lower()
    if norm_lang not in SUPPORTED_OFFLINE_LANGUAGES:
        raise TTSValidationError(
            f"Unsupported language '{language}'. "
            f"Supported languages: {', '.join(SUPPORTED_OFFLINE_LANGUAGES)}."
        )

    cleaned_text = (text or "").strip()
    if not cleaned_text:
        raise TTSValidationError("Text must not be empty.")

    if len(cleaned_text) > max_chars:
        raise TTSValidationError(
            f"Text length ({len(cleaned_text)} chars) exceeds maximum allowed {max_chars} chars."
        )

    return cleaned_text, norm_lang


def _encode_wav_to_mp3(wav_path: Path, mp3_path: Path, timeout_s: float) -> bytes:
    """Convert a WAV file to MP3 using FFmpeg without exposing Fish Audio credentials."""
    ffmpeg_exe = find_ffmpeg()
    if ffmpeg_exe is None:
        raise OfflineTTSUnavailableError(
            reason="ffmpeg_missing",
            detail="FFmpeg is required to encode offline MP3 audio.",
            status_code=503,
        )

    cmd = [
        str(ffmpeg_exe),
        "-nostdin",
        "-y",
        "-i",
        str(wav_path),
        "-vn",
        "-c:a",
        "libmp3lame",
        "-q:a",
        "4",
        str(mp3_path),
    ]
    try:
        subprocess.run(
            cmd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=timeout_s,
            env=_sanitized_subprocess_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise OfflineTTSUnavailableError(
            reason="offline_tts_timeout",
            detail="Offline TTS MP3 conversion timed out.",
            status_code=504,
        ) from exc
    except subprocess.CalledProcessError as exc:
        logger.warning("FFmpeg MP3 encoding failed with code %d", exc.returncode)
        raise OfflineTTSUnavailableError(
            reason="offline_tts_failed",
            detail="Failed to encode offline speech to MP3.",
            status_code=503,
        ) from exc

    if not mp3_path.is_file():
        raise OfflineTTSUnavailableError(
            reason="offline_tts_failed",
            detail="Offline TTS MP3 file was not created.",
            status_code=503,
        )

    mp3_bytes = mp3_path.read_bytes()
    if not _is_valid_mp3_response("audio/mpeg", mp3_bytes):
        raise OfflineTTSUnavailableError(
            reason="offline_tts_failed",
            detail="Offline TTS produced invalid MP3 output.",
            status_code=503,
        )
    return mp3_bytes


class NeuralTTSEngine:
    """Persistent MMS-TTS engine running in voice/.venv-indic with lazy LRU caching."""

    def __init__(self) -> None:
        self._worker: Optional[IndicWorkerProcess] = None
        self._lifecycle_lock = threading.Lock()
        self._synth_lock = threading.Lock()
        self._async_semaphore = asyncio.Semaphore(1)
        self._shutting_down = False
        self._startup_done = threading.Event()
        self._startup_thread: Optional[threading.Thread] = None

        self.state = "stopped"
        self.error: Optional[str] = None
        self.restarts = 0
        self.loaded_languages: list[str] = []

        atexit.register(self.shutdown)

    @property
    def startup_timeout_s(self) -> float:
        return _env_float("VOICE_WORKER_STARTUP_TIMEOUT_S", 120.0, 5.0)

    @property
    def timeout_s(self) -> float:
        return _env_float("OFFLINE_TTS_TIMEOUT_S", 30.0, 0.2)

    @property
    def max_text_chars(self) -> int:
        return _env_int("FISH_TTS_MAX_TEXT_CHARS", 1000, 1, 5000)

    @property
    def is_busy(self) -> bool:
        return self._synth_lock.locked() or self._async_semaphore.locked()

    def start_background_warmup(self) -> None:
        self._shutting_down = False
        self._startup_done.clear()
        self._startup_thread = threading.Thread(
            target=self._init_worker_with_event,
            name="warmup-neural-tts",
            daemon=True,
        )
        self._startup_thread.start()

    def _init_worker_with_event(self) -> None:
        try:
            self._init_worker()
        finally:
            self._startup_done.set()

    def _init_worker(self) -> None:
        with self._lifecycle_lock:
            if self._shutting_down:
                return
            if self._worker is not None and self._worker.is_ready():
                self.state = "ready"
                return

            self.state = "loading" if self.restarts == 0 else "restarting"
            self.error = None
            if self._worker is not None:
                self._worker.force_kill()

            worker = IndicWorkerProcess(
                voice_router.INDIC_PYTHON,
                NEURAL_TTS_WORKER_SCRIPT,
                worker_name="neural-tts-worker",
                strip_fish_env=True,
            )
            try:
                worker.start(self.startup_timeout_s)
                self._worker = worker
                self.state = "ready"
                self.loaded_languages = []
            except Exception as exc:
                worker.force_kill()
                self._worker = None
                self.state = "error"
                self.error = str(exc)
                logger.exception("Failed to start persistent neural TTS worker.")

    def ensure_ready(self) -> IndicWorkerProcess:
        if self._shutting_down:
            raise OfflineTTSUnavailableError("offline_tts_shutting_down", "Voice service is shutting down.")

        worker = self._worker
        if worker is not None and worker.is_ready():
            return worker

        deadline = time.monotonic() + self.startup_timeout_s
        while self.state in ("loading", "restarting"):
            if time.monotonic() >= deadline:
                raise OfflineTTSUnavailableError(
                    "offline_tts_startup_timeout",
                    "Timed out waiting for offline neural TTS worker startup.",
                )
            worker = self._worker
            if worker is not None and worker.is_ready():
                return worker
            time.sleep(0.1)

        worker = self._worker
        if worker is not None and worker.is_ready():
            return worker

        if worker is not None and not worker.is_alive():
            logger.warning("Neural TTS worker exited unexpectedly; respawning...")
            self.restarts += 1

        self._init_worker()
        worker = self._worker
        if worker is None or not worker.is_ready():
            raise OfflineTTSUnavailableError(
                "offline_tts_unavailable",
                self.error or "Offline neural TTS worker is unavailable.",
            )
        return worker

    def _synthesize_sync(self, cleaned_text: str, language: str) -> tuple[bytes, dict[str, Any]]:
        if not self._synth_lock.acquire(blocking=False):
            raise OfflineTTSUnavailableError(
                reason="offline_tts_busy",
                detail="Another offline TTS synthesis request is currently running.",
                status_code=503,
            )

        try:
            cache_info = check_mms_models_cached()
            if not cache_info["all_ready"]:
                raise OfflineTTSUnavailableError(
                    reason="offline_tts_models_missing",
                    detail="Required MMS-TTS models are not present in the local cache.",
                    status_code=503,
                )
            if find_ffmpeg() is None:
                raise OfflineTTSUnavailableError(
                    reason="ffmpeg_missing",
                    detail="FFmpeg is required to encode offline MP3 audio.",
                    status_code=503,
                )

            with tempfile.TemporaryDirectory(prefix="cropadvisor_offline_tts_") as temp_dir:
                temp_path = Path(temp_dir)
                wav_path = temp_path / "speech.wav"
                mp3_path = temp_path / "speech.mp3"

                result_meta: Optional[dict[str, Any]] = None
                for attempt in range(2):
                    # Respawn/startup uses startup_timeout_s so recovery does not starve synthesis timeout_s.
                    worker = self.ensure_ready()
                    deadline = time.monotonic() + self.timeout_s
                    try:
                        resp = worker.request(
                            "synthesize",
                            timeout_s=self.timeout_s,
                            text=cleaned_text,
                            language=language,
                            wav_path=str(wav_path),
                        )
                        result_meta = resp["result"]
                        self.loaded_languages = list(result_meta.get("loaded_languages", []))
                        break
                    except InferenceTimeoutError as exc:
                        logger.error("Neural TTS worker timed out; terminating and respawning.")
                        worker.force_kill()
                        self._worker = None
                        self.state = "restarting"
                        self.restarts += 1
                        self.loaded_languages = []
                        threading.Thread(
                            target=self._init_worker,
                            name="recover-neural-tts",
                            daemon=True,
                        ).start()
                        raise OfflineTTSUnavailableError(
                            reason="offline_tts_timeout",
                            detail="Offline neural TTS synthesis timed out.",
                            status_code=504,
                        ) from exc
                    except WorkerUnavailableError as exc:
                        logger.warning("Neural TTS worker crashed (attempt %d); recovering...", attempt + 1)
                        worker.force_kill()
                        self._worker = None
                        self.state = "crashed"
                        self.restarts += 1
                        self.loaded_languages = []
                        if attempt == 1:
                            raise OfflineTTSUnavailableError(
                                reason="offline_tts_failed",
                                detail="Offline neural TTS worker failed after recovery attempt.",
                                status_code=503,
                            ) from exc

                assert result_meta is not None
                remaining = deadline - time.monotonic()
                if remaining <= 0.05:
                    raise OfflineTTSUnavailableError(
                        reason="offline_tts_timeout",
                        detail="Offline neural TTS timed out before MP3 conversion.",
                        status_code=504,
                    )

                mp3_bytes = _encode_wav_to_mp3(wav_path, mp3_path, timeout_s=remaining)
                logger.info(
                    "Offline MMS-TTS succeeded (lang=%s len=%d audio_bytes=%d)",
                    language,
                    len(cleaned_text),
                    len(mp3_bytes),
                )
                return mp3_bytes, result_meta
        finally:
            self._synth_lock.release()

    async def synthesize(self, text: str, language: str) -> tuple[bytes, dict[str, Any]]:
        """Validate input and synthesize speech to MP3 bytes via persistent MMS-TTS worker."""
        cleaned_text, norm_lang = validate_tts_input(text, language, self.max_text_chars)
        async with self._async_semaphore:
            return await run_in_threadpool(self._synthesize_sync, cleaned_text, norm_lang)

    def is_capable(self) -> bool:
        """Return True when required MMS-TTS models, FFmpeg, and worker runtime exist locally."""
        cache_info = check_mms_models_cached()
        return bool(
            cache_info["all_ready"]
            and find_ffmpeg() is not None
            and voice_router.INDIC_PYTHON.is_file()
            and NEURAL_TTS_WORKER_SCRIPT.is_file()
        )

    def get_incapable_reason(self, status: Optional[dict[str, Any]] = None) -> tuple[str, str]:
        """Return (reason, detail) explaining why offline MMS-TTS cannot run."""
        info = status or self.get_status()
        models = info.get("models") or {}
        if not all((m or {}).get("ready") for m in models.values()):
            return (
                "offline_tts_models_missing",
                "Required MMS-TTS models are not present in the local cache.",
            )
        if not info.get("ffmpeg_ready"):
            return (
                "ffmpeg_missing",
                "FFmpeg is required to encode offline MP3 audio.",
            )
        if not voice_router.INDIC_PYTHON.is_file():
            return (
                "offline_tts_venv_missing",
                "Offline Indic Python environment is missing.",
            )
        if not NEURAL_TTS_WORKER_SCRIPT.is_file():
            return (
                "offline_tts_worker_missing",
                "Offline neural TTS worker script is missing.",
            )
        return (
            "offline_tts_unavailable",
            self.error or "Offline neural TTS worker is unavailable.",
        )

    def get_status(self) -> dict[str, Any]:
        worker = self._worker
        if worker is not None and not worker.is_alive() and self.state == "ready":
            self.state = "crashed"
            self.loaded_languages = []

        cache_info = check_mms_models_cached()
        ffmpeg_ready = find_ffmpeg() is not None
        indic_python_ready = voice_router.INDIC_PYTHON.is_file()
        worker_script_ready = NEURAL_TTS_WORKER_SCRIPT.is_file()
        capable = bool(
            cache_info["all_ready"]
            and ffmpeg_ready
            and indic_python_ready
            and worker_script_ready
        )
        worker_ready = worker is not None and worker.is_ready() and self.state == "ready"
        worker_pid = worker.pid if (worker is not None and worker.is_alive()) else None
        worker_mem = get_process_memory_mb(worker_pid) if worker_pid else None
        startup_info = worker.startup_info if worker is not None else {}

        return {
            "capable": capable,
            "available": bool(capable and worker_ready),
            "engine": NEURAL_TTS_ENGINE,
            "state": self.state,
            "models": cache_info["models"],
            "ffmpeg_ready": ffmpeg_ready,
            "loaded_languages": list(self.loaded_languages),
            "cache_size": startup_info.get("cache_size"),
            "threads": startup_info.get("threads"),
            "load_seconds": worker.load_seconds if worker else None,
            "pid": worker_pid,
            "restarts": self.restarts,
            "memory_mb": worker_mem,
            "error": self.error,
            "license": NEURAL_TTS_LICENSE,
            "supported_languages": list(SUPPORTED_OFFLINE_LANGUAGES),
            "diagnostic_espeak_available": bool(find_espeak_ng() is not None and ffmpeg_ready),
        }

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        with self._lifecycle_lock:
            if self._worker is not None:
                self._worker.shutdown(timeout_s=5.0)
                self._worker = None
            self.state = "stopped"
            self.loaded_languages = []


class EspeakDiagnosticEngine:
    """Diagnostic-only eSpeak NG engine; never used for automatic fallback."""

    def __init__(self) -> None:
        max_concurrency = _env_int("OFFLINE_TTS_MAX_CONCURRENCY", 2, 1, 8)
        self._semaphore = asyncio.Semaphore(max_concurrency)

    @property
    def timeout_s(self) -> float:
        return _env_float("OFFLINE_TTS_TIMEOUT_S", 15.0, 0.2)

    @property
    def max_text_chars(self) -> int:
        return _env_int("FISH_TTS_MAX_TEXT_CHARS", 1000, 1, 5000)

    @staticmethod
    def get_voice(language: str) -> str:
        env_key = ESPEAK_VOICE_ENV.get(language)
        if env_key:
            override = os.getenv(env_key, "").strip()
            if override:
                return override
        return DEFAULT_ESPEAK_VOICES[language]

    def _synthesize_sync(self, cleaned_text: str, language: str) -> bytes:
        espeak_exe = find_espeak_ng()
        if espeak_exe is None:
            raise OfflineTTSUnavailableError(
                reason="diagnostic_espeak_not_installed",
                detail="eSpeak NG is not installed on this machine.",
                status_code=503,
            )

        voice = self.get_voice(language)
        deadline = time.monotonic() + self.timeout_s
        clean_env = _sanitized_subprocess_env()

        with tempfile.TemporaryDirectory(prefix="cropadvisor_espeak_diag_") as temp_dir:
            temp_path = Path(temp_dir)
            input_txt = temp_path / "input.txt"
            wav_path = temp_path / "speech.wav"
            mp3_path = temp_path / "speech.mp3"

            input_txt.write_text(cleaned_text, encoding="utf-8")
            espeak_cmd = [str(espeak_exe), "-v", voice, "-b", "1"]
            speed = os.getenv("ESPEAK_SPEED", "").strip()
            if speed.isdigit():
                espeak_cmd.extend(["-s", speed])
            pitch = os.getenv("ESPEAK_PITCH", "").strip()
            if pitch.isdigit():
                espeak_cmd.extend(["-p", pitch])
            espeak_cmd.extend(["-f", str(input_txt), "-w", str(wav_path)])

            remaining = deadline - time.monotonic()
            if remaining <= 0.05:
                raise OfflineTTSUnavailableError("offline_tts_timeout", "eSpeak NG diagnostic timed out.", 504)

            try:
                subprocess.run(
                    espeak_cmd,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=True,
                    timeout=remaining,
                    env=clean_env,
                )
            except subprocess.TimeoutExpired as exc:
                raise OfflineTTSUnavailableError("offline_tts_timeout", "eSpeak NG diagnostic timed out.", 504) from exc
            except subprocess.CalledProcessError as exc:
                raise OfflineTTSUnavailableError(
                    "offline_tts_failed",
                    f"eSpeak NG exited with code {exc.returncode}.",
                    503,
                ) from exc

            if not wav_path.is_file() or wav_path.stat().st_size == 0:
                raise OfflineTTSUnavailableError("offline_tts_failed", "eSpeak NG produced empty WAV output.", 503)

            remaining = deadline - time.monotonic()
            if remaining <= 0.05:
                raise OfflineTTSUnavailableError("offline_tts_timeout", "eSpeak NG diagnostic timed out.", 504)
            return _encode_wav_to_mp3(wav_path, mp3_path, timeout_s=remaining)

    async def synthesize(self, text: str, language: str) -> bytes:
        cleaned_text, norm_lang = validate_tts_input(text, language, self.max_text_chars)
        async with self._semaphore:
            return await run_in_threadpool(self._synthesize_sync, cleaned_text, norm_lang)
