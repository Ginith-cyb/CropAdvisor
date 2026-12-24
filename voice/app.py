"""Lightweight FastAPI voice service for CropAdvisor with persistent model workers."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from huggingface_hub import try_to_load_from_cache
from pydantic import BaseModel, Field

try:
    from . import voice_router
    from .offline_tts import (
        ESPEAK_ENGINE,
        EspeakDiagnosticEngine,
        NEURAL_TTS_ENGINE,
        NeuralTTSEngine,
        OfflineTTSUnavailableError,
    )
    from .tts_client import (
        FISH_TTS_MODEL,
        FishAudioTTSClient,
        TTSFallbackError,
        TTSValidationError,
    )
    from .worker_manager import (
        AudioDecodeError,
        InferenceBusyError,
        InferenceTimeoutError,
        WorkerManager,
        WorkerUnavailableError,
    )
except ImportError:
    import voice_router
    from offline_tts import (
        ESPEAK_ENGINE,
        EspeakDiagnosticEngine,
        NEURAL_TTS_ENGINE,
        NeuralTTSEngine,
        OfflineTTSUnavailableError,
    )
    from tts_client import (
        FISH_TTS_MODEL,
        FishAudioTTSClient,
        TTSFallbackError,
        TTSValidationError,
    )
    from worker_manager import (
        AudioDecodeError,
        InferenceBusyError,
        InferenceTimeoutError,
        WorkerManager,
        WorkerUnavailableError,
    )

logger = logging.getLogger("cropadvisor.voice")

BASE_DIR = Path(__file__).resolve().parent
SUPPORTED_LANGUAGES = ("en", "ta", "kn")
PIPELINE_SCRIPTS = (
    "language_detector.py",
    "whisper_stt.py",
    "indic_stt.py",
    "voice_router.py",
    "whisper_engine.py",
    "indic_worker.py",
    "worker_manager.py",
    "tts_client.py",
    "offline_tts.py",
    "neural_tts_worker.py",
)

WHISPER_REPO_ID = "Systran/faster-whisper-small"
WHISPER_REQUIRED_FILES = (
    "config.json",
    "tokenizer.json",
    "vocabulary.txt",
    "model.bin",
)

INDIC_REPO_ID = "ai4bharat/indic-conformer-600m-multilingual"
INDIC_REQUIRED_FILES = (
    "config.json",
    "model_onnx.py",
    "assets/vocab.json",
    "assets/language_masks.json",
    "assets/encoder.onnx",
    "assets/ctc_decoder.onnx",
)

MAX_UPLOAD_MB = int(os.getenv("VOICE_MAX_UPLOAD_MB", "15"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MiB

ALLOWED_AUDIO_EXTENSIONS = {
    ".wav",
    ".mp3",
    ".m4a",
    ".mp4",
    ".aac",
    ".ogg",
    ".oga",
    ".opus",
    ".flac",
    ".webm",
    ".amr",
    ".3gp",
}

ALLOWED_MIME_TYPES = {
    "application/octet-stream",
    "application/ogg",
    "video/mp4",
    "video/webm",
}

MIME_EXTENSION_FALLBACK = {
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/aac": ".aac",
    "audio/ogg": ".ogg",
    "application/ogg": ".ogg",
    "audio/opus": ".opus",
    "audio/flac": ".flac",
    "audio/webm": ".webm",
    "video/webm": ".webm",
    "video/mp4": ".mp4",
}

DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


class UTF8JSONResponse(JSONResponse):
    """JSONResponse that preserves non-ASCII Unicode characters (Tamil/Kannada)."""

    media_type = "application/json; charset=utf-8"

    def render(self, content: Any) -> bytes:
        return json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")


def _parse_cors_origins() -> list[str]:
    """Return explicitly configured frontend origins (never wildcard '*')."""
    raw = os.getenv("VOICE_CORS_ORIGINS", "")
    if not raw.strip():
        return list(DEFAULT_CORS_ORIGINS)

    origins: list[str] = []
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if not origin:
            continue
        if origin == "*":
            logger.warning("Ignoring wildcard '*' in VOICE_CORS_ORIGINS; explicit origins required.")
            continue
        origins.append(origin)

    return origins or list(DEFAULT_CORS_ORIGINS)


def _check_cached_model(repo_id: str, required_files: tuple[str, ...]) -> dict[str, Any]:
    """Check whether required model files exist in the local HuggingFace cache."""
    missing: list[str] = []
    for filename in required_files:
        cached_path = try_to_load_from_cache(repo_id=repo_id, filename=filename)
        if not isinstance(cached_path, str) or not Path(cached_path).is_file():
            missing.append(filename)

    return {
        "ready": len(missing) == 0,
        "repo_id": repo_id,
        "local_files_only": True,
        "missing_files": missing,
    }


def _check_runtime_dependencies() -> dict[str, Any]:
    """Check local Python virtual environments, FFmpeg, and pipeline scripts."""
    whisper_python_ok = voice_router.WHISPER_PYTHON.is_file()
    indic_python_ok = voice_router.INDIC_PYTHON.is_file()
    ffmpeg_ok = shutil.which("ffmpeg") is not None
    missing_scripts = [
        script for script in PIPELINE_SCRIPTS if not (BASE_DIR / script).is_file()
    ]

    return {
        "whisper_venv": {"ready": whisper_python_ok},
        "indic_venv": {"ready": indic_python_ok},
        "ffmpeg": {"ready": ffmpeg_ok},
        "pipeline_scripts": {
            "ready": len(missing_scripts) == 0,
            "missing": missing_scripts,
        },
    }


def _normalize_language(language: Optional[str]) -> Optional[str]:
    """Validate optional language confirmation code ('en', 'ta', 'kn')."""
    if language is None:
        return None
    normalized = language.strip().lower()
    if not normalized:
        return None
    if normalized not in SUPPORTED_LANGUAGES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unsupported language '{language}'. "
                f"Supported languages: {', '.join(SUPPORTED_LANGUAGES)}."
            ),
        )
    return normalized


def _resolve_upload_extension(upload: UploadFile) -> str:
    """Validate audio filename/MIME type and return a safe file extension."""
    raw_name = Path(upload.filename or "").name
    ext = Path(raw_name).suffix.lower()
    content_type = (upload.content_type or "").split(";")[0].strip().lower()

    if content_type:
        is_allowed_mime = (
            content_type.startswith("audio/") or content_type in ALLOWED_MIME_TYPES
        )
        if not is_allowed_mime:
            raise HTTPException(
                status_code=415,
                detail=f"Unsupported media type '{content_type}'. Upload an audio file.",
            )

    if ext:
        if ext not in ALLOWED_AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=415,
                detail=(
                    f"Unsupported audio file extension '{ext}'. "
                    f"Allowed extensions: {', '.join(sorted(ALLOWED_AUDIO_EXTENSIONS))}."
                ),
            )
        return ext

    if content_type in MIME_EXTENSION_FALLBACK:
        return MIME_EXTENSION_FALLBACK[content_type]

    raise HTTPException(
        status_code=415,
        detail="Audio filename must include a supported audio extension (e.g., .wav, .m4a, .mp3, .webm).",
    )


async def _save_upload_with_limit(upload: UploadFile, target_path: Path) -> int:
    """Stream uploaded audio to target_path while enforcing MAX_UPLOAD_BYTES."""
    total_bytes = 0
    with target_path.open("wb") as out_file:
        while True:
            chunk = await upload.read(UPLOAD_CHUNK_BYTES)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > MAX_UPLOAD_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=f"Uploaded file exceeds the {MAX_UPLOAD_MB} MB size limit.",
                )
            out_file.write(chunk)

    if total_bytes == 0:
        raise HTTPException(
            status_code=400,
            detail="Uploaded audio file is empty.",
        )

    return total_bytes


worker_manager = WorkerManager()
tts_client = FishAudioTTSClient()
offline_tts = NeuralTTSEngine()
espeak_diagnostic = EspeakDiagnosticEngine()
# Limit concurrent transcriptions to 1 to prevent excessive CPU and RAM usage.
_transcription_semaphore = asyncio.Semaphore(1)

SUPPORTED_TTS_MODES = ("auto", "online", "offline", "espeak", "espeak-ng")
TTS_EXPOSED_HEADERS = [
    "Content-Disposition",
    "Cache-Control",
    "X-TTS-Engine",
    "X-TTS-Provider",
    "X-TTS-Model",
    "X-TTS-Mode",
    "X-TTS-Fallback-Used",
    "X-TTS-Fallback-Reason",
]


class SynthesizeRequest(BaseModel):
    text: str = Field(..., description="Text to synthesize into MP3 audio.")
    language: str = Field(..., description="Target language code ('en', 'ta', or 'kn').")
    mode: Optional[str] = Field(
        default=None,
        description="Optional TTS mode: 'auto' (default), 'online', 'offline', or diagnostic 'espeak'.",
    )


def _resolve_tts_mode(requested_mode: Optional[str]) -> str:
    raw = requested_mode if requested_mode is not None else os.getenv("VOICE_TTS_MODE", "auto")
    normalized = (raw or "auto").strip().lower()
    if not normalized:
        normalized = "auto"
    if normalized not in SUPPORTED_TTS_MODES:
        raise TTSValidationError(
            f"Unsupported TTS mode '{raw}'. Supported modes: {', '.join(SUPPORTED_TTS_MODES)}."
        )
    return normalized


def _mp3_response(
    mp3_bytes: bytes,
    *,
    engine: str,
    provider: str,
    mode_label: str,
    fallback_used: bool,
    model: Optional[str] = None,
    fallback_reason: Optional[str] = None,
) -> Response:
    headers = {
        "Content-Disposition": 'inline; filename="speech.mp3"',
        "Cache-Control": "no-store",
        "Pragma": "no-cache",
        "X-TTS-Engine": engine,
        "X-TTS-Provider": provider,
        "X-TTS-Mode": mode_label,
        "X-TTS-Fallback-Used": "true" if fallback_used else "false",
    }
    if model:
        headers["X-TTS-Model"] = model
    if fallback_reason:
        headers["X-TTS-Fallback-Reason"] = fallback_reason
    return Response(content=mp3_bytes, media_type="audio/mpeg", headers=headers)


def _build_tts_health() -> dict[str, Any]:
    online_status = tts_client.get_status()
    offline_status = offline_tts.get_status()
    try:
        effective_mode = _resolve_tts_mode(None)
    except TTSValidationError:
        effective_mode = "auto"

    return {
        **online_status,
        "effective_mode": effective_mode,
        "ready": bool(online_status["configured"] or offline_status["available"]),
        "offline": offline_status,
    }


@asynccontextmanager
async def lifespan(_app: FastAPI):
    worker_manager.start_background_warmup()
    offline_tts.start_background_warmup()
    try:
        yield
    finally:
        await asyncio.gather(
            run_in_threadpool(worker_manager.shutdown),
            run_in_threadpool(offline_tts.shutdown),
        )


app = FastAPI(
    title="CropAdvisor Voice AI Service",
    description="Multilingual speech recognition API (English, Tamil, Kannada) with persistent workers.",
    version="1.1.0",
    default_response_class=UTF8JSONResponse,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=TTS_EXPOSED_HEADERS,
)


@app.get("/health", response_class=UTF8JSONResponse)
def health_check() -> UTF8JSONResponse:
    """Report runtime dependencies, local model cache readiness, and persistent worker state."""
    runtime_dependencies = _check_runtime_dependencies()
    model_readiness = {
        "whisper_small": _check_cached_model(WHISPER_REPO_ID, WHISPER_REQUIRED_FILES),
        "indic_conformer": _check_cached_model(INDIC_REPO_ID, INDIC_REQUIRED_FILES),
    }
    worker_status = worker_manager.get_worker_status()
    tts_health = _build_tts_health()
    tts_off_mem = (tts_health["offline"] or {}).get("memory_mb") or {}
    stt_rss = worker_status.get("total_rss_mb") or 0.0
    combined_rss_mb = round(stt_rss + (tts_off_mem.get("rss_mb") or 0.0), 1)

    runtime_ready = all(item["ready"] for item in runtime_dependencies.values())
    models_ready = all(item["ready"] for item in model_readiness.values())
    workers_ready = (
        worker_status["whisper_small"]["ready"]
        and worker_status["indic_conformer"]["ready"]
    )
    is_warming = (
        worker_status["whisper_small"]["state"] in ("loading", "restarting")
        or worker_status["indic_conformer"]["state"] in ("loading", "restarting")
        or tts_health["offline"]["state"] in ("loading", "restarting")
    )

    if runtime_ready and models_ready and workers_ready and not is_warming:
        overall_status = "ok"
        http_status = 200
    elif is_warming and runtime_ready and models_ready:
        overall_status = "warming_up"
        http_status = 503
    else:
        overall_status = "degraded"
        http_status = 503

    payload = {
        "status": overall_status,
        "service": "cropadvisor-voice",
        "stt_mode": "offline",
        "supported_languages": list(SUPPORTED_LANGUAGES),
        "max_upload_mb": MAX_UPLOAD_MB,
        "transcription_busy": _transcription_semaphore.locked() or worker_manager.is_inference_busy,
        "combined_voice_rss_mb": combined_rss_mb,
        "runtime_dependencies": runtime_dependencies,
        "model_readiness": model_readiness,
        "worker_status": worker_status,
        "tts": tts_health,
    }
    return UTF8JSONResponse(content=payload, status_code=http_status)


@app.post("/transcribe", response_class=UTF8JSONResponse)
async def transcribe_audio(
    request: Request,
    file: UploadFile = File(..., description="Audio recording to transcribe."),
    language: Optional[str] = Form(
        default=None,
        description="Optional confirmed language code ('en', 'ta', or 'kn'). Omit for auto-detection.",
    ),
) -> dict[str, Any]:
    """Transcribe an uploaded audio file using persistent Whisper and IndicConformer workers."""
    temp_dir: Optional[str] = None
    try:
        normalized_language = _normalize_language(language)
        extension = _resolve_upload_extension(file)

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Uploaded file exceeds the {MAX_UPLOAD_MB} MB size limit.",
                    )
            except ValueError:
                pass

        temp_dir = tempfile.mkdtemp(prefix="cropadvisor_voice_")
        temp_audio_path = Path(temp_dir) / f"upload{extension}"
        await _save_upload_with_limit(file, temp_audio_path)

        async with _transcription_semaphore:
            result = await run_in_threadpool(
                worker_manager.process_audio,
                temp_audio_path,
                normalized_language,
            )

        return result

    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except AudioDecodeError as exc:
        logger.warning("Audio decode failure in speech pipeline: %s", exc)
        raise HTTPException(
            status_code=400,
            detail="Uploaded audio file could not be decoded as valid speech audio.",
        ) from exc
    except InferenceBusyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except InferenceTimeoutError as exc:
        logger.error("Transcription timed out: %s", exc)
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except WorkerUnavailableError as exc:
        logger.error("Voice worker unavailable: %s", exc)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        logger.exception("Voice pipeline file missing during transcription.")
        raise HTTPException(
            status_code=500,
            detail="Voice service runtime dependency is missing.",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error while transcribing audio.")
        raise HTTPException(
            status_code=500,
            detail="Unexpected internal error during transcription.",
        ) from exc
    finally:
        if temp_dir is not None:
            worker_manager.cleanup_temp_dir(temp_dir)
        await file.close()


@app.post("/synthesize")
async def synthesize_speech(payload: SynthesizeRequest) -> Response:
    """Synthesize text to MP3 audio via Fish Audio (s3-pro-free) with automatic/explicit MMS-TTS offline fallback."""
    try:
        mode = _resolve_tts_mode(payload.mode)
        tts_client.validate_input(payload.text, payload.language)

        if mode in ("espeak", "espeak-ng"):
            mp3_bytes = await espeak_diagnostic.synthesize(payload.text, payload.language)
            return _mp3_response(
                mp3_bytes,
                engine=ESPEAK_ENGINE,
                provider=ESPEAK_ENGINE,
                mode_label="diagnostic-offline",
                fallback_used=False,
            )

        if mode == "offline":
            mp3_bytes, meta = await offline_tts.synthesize(payload.text, payload.language)
            return _mp3_response(
                mp3_bytes,
                engine=NEURAL_TTS_ENGINE,
                provider=NEURAL_TTS_ENGINE,
                model=meta.get("model"),
                mode_label="offline",
                fallback_used=False,
            )

        if mode == "online":
            mp3_bytes = await tts_client.synthesize(payload.text, payload.language)
            return _mp3_response(
                mp3_bytes,
                engine="fish-audio",
                provider="fish-audio",
                model=FISH_TTS_MODEL,
                mode_label="online",
                fallback_used=False,
            )

        # mode == "auto": fast single-attempt online synthesis, automatic fallback to offline MMS-TTS.
        offline_status = offline_tts.get_status()
        offline_capable = bool(offline_status.get("capable"))
        try:
            mp3_bytes = await tts_client.synthesize(
                payload.text,
                payload.language,
                max_retries_override=0 if offline_capable else None,
            )
            return _mp3_response(
                mp3_bytes,
                engine="fish-audio",
                provider="fish-audio",
                model=FISH_TTS_MODEL,
                mode_label="online",
                fallback_used=False,
            )
        except TTSFallbackError as online_err:
            if not offline_capable:
                reason, detail = offline_tts.get_incapable_reason(offline_status)
                return UTF8JSONResponse(
                    status_code=503,
                    content={
                        "detail": detail,
                        "error_code": "tts_offline_unavailable",
                        "fallback_required": True,
                        "offline_tts_available": False,
                        "reason": reason,
                        "online_fallback_reason": online_err.reason,
                    },
                )

            logger.info("Online TTS unavailable (%s); falling back to offline MMS-TTS.", online_err.reason)
            try:
                mp3_bytes, meta = await offline_tts.synthesize(payload.text, payload.language)
                return _mp3_response(
                    mp3_bytes,
                    engine=NEURAL_TTS_ENGINE,
                    provider=NEURAL_TTS_ENGINE,
                    model=meta.get("model"),
                    mode_label="offline",
                    fallback_used=True,
                    fallback_reason=online_err.reason,
                )
            except OfflineTTSUnavailableError as off_err:
                return UTF8JSONResponse(
                    status_code=off_err.status_code,
                    content={
                        "detail": off_err.detail,
                        "error_code": "tts_offline_unavailable",
                        "fallback_required": True,
                        "offline_tts_available": False,
                        "reason": off_err.reason,
                        "online_fallback_reason": online_err.reason,
                    },
                )

    except TTSValidationError as exc:
        return UTF8JSONResponse(
            status_code=422,
            content={
                "detail": str(exc),
                "error_code": "tts_validation_error",
                "fallback_required": False,
            },
        )
    except OfflineTTSUnavailableError as exc:
        return UTF8JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.detail,
                "error_code": "tts_offline_unavailable",
                "fallback_required": True,
                "offline_tts_available": False,
                "reason": exc.reason,
            },
        )
    except TTSFallbackError as exc:
        err_payload = exc.to_payload()
        err_payload["offline_tts_available"] = offline_tts.get_status()["available"]
        return UTF8JSONResponse(
            status_code=exc.status_code,
            content=err_payload,
        )
    except Exception:
        logger.exception("Unexpected error during TTS synthesis.")
        return UTF8JSONResponse(
            status_code=503,
            content={
                "detail": "Unexpected internal error during speech synthesis.",
                "error_code": "tts_internal_error",
                "fallback_required": True,
                "offline_tts_available": offline_tts.get_status()["available"],
                "reason": "internal_error",
            },
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("VOICE_HOST", "127.0.0.1"),
        port=int(os.getenv("VOICE_PORT", "8001")),
        workers=1,
    )
