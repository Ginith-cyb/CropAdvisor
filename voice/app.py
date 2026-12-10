"""Lightweight FastAPI voice service for CropAdvisor."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from huggingface_hub import try_to_load_from_cache

try:
    from . import voice_router
except ImportError:
    import voice_router

logger = logging.getLogger("cropadvisor.voice")

BASE_DIR = Path(__file__).resolve().parent
SUPPORTED_LANGUAGES = ("en", "ta", "kn")
PIPELINE_SCRIPTS = (
    "language_detector.py",
    "whisper_stt.py",
    "indic_stt.py",
    "voice_router.py",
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
        "whisper_venv": {
            "ready": whisper_python_ok,
        },
        "indic_venv": {
            "ready": indic_python_ok,
        },
        "ffmpeg": {
            "ready": ffmpeg_ok,
        },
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


def _is_audio_decode_error(error_text: str) -> bool:
    """Heuristic check for corrupted/invalid audio stream errors from FFmpeg or PyAV."""
    lowered = error_text.lower()
    markers = (
        "invalid data found",
        "moov atom not found",
        "could not find codec",
        "end of file",
        "error opening input",
        "av.error",
        "audio must be",
        "format not recognised",
        "no audio",
    )
    return any(marker in lowered for marker in markers)


app = FastAPI(
    title="CropAdvisor Voice AI Service",
    description="Multilingual speech recognition API (English, Tamil, Kannada) wrapping voice_router.",
    version="1.0.0",
    default_response_class=UTF8JSONResponse,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# Limit concurrent transcriptions to 1 to prevent excessive CPU and RAM usage.
_transcription_semaphore = asyncio.Semaphore(1)


@app.get("/health", response_class=UTF8JSONResponse)
def health_check() -> UTF8JSONResponse:
    """Report runtime dependency status separately from local model readiness."""
    runtime_dependencies = _check_runtime_dependencies()
    model_readiness = {
        "whisper_small": _check_cached_model(WHISPER_REPO_ID, WHISPER_REQUIRED_FILES),
        "indic_conformer": _check_cached_model(INDIC_REPO_ID, INDIC_REQUIRED_FILES),
    }

    runtime_ready = all(item["ready"] for item in runtime_dependencies.values())
    models_ready = all(item["ready"] for item in model_readiness.values())
    overall_ok = runtime_ready and models_ready

    payload = {
        "status": "ok" if overall_ok else "degraded",
        "service": "cropadvisor-voice",
        "supported_languages": list(SUPPORTED_LANGUAGES),
        "max_upload_mb": MAX_UPLOAD_MB,
        "transcription_busy": _transcription_semaphore.locked(),
        "runtime_dependencies": runtime_dependencies,
        "model_readiness": model_readiness,
    }
    return UTF8JSONResponse(
        content=payload,
        status_code=200 if overall_ok else 503,
    )


@app.post("/transcribe", response_class=UTF8JSONResponse)
async def transcribe_audio(
    request: Request,
    file: UploadFile = File(..., description="Audio recording to transcribe."),
    language: Optional[str] = Form(
        default=None,
        description="Optional confirmed language code ('en', 'ta', or 'kn'). Omit for auto-detection.",
    ),
) -> dict[str, Any]:
    """Transcribe an uploaded audio file using voice_router.process_audio."""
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

        with tempfile.TemporaryDirectory(prefix="cropadvisor_voice_") as temp_dir:
            temp_audio_path = Path(temp_dir) / f"upload{extension}"
            await _save_upload_with_limit(file, temp_audio_path)

            async with _transcription_semaphore:
                result = await run_in_threadpool(
                    voice_router.process_audio,
                    temp_audio_path,
                    normalized_language,
                )

        return result

    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except subprocess.CalledProcessError as exc:
        logger.warning("FFmpeg audio conversion failed: %s", exc)
        raise HTTPException(
            status_code=400,
            detail="Unable to decode or convert the uploaded audio file.",
        ) from exc
    except FileNotFoundError as exc:
        logger.exception("Voice pipeline file missing during transcription.")
        raise HTTPException(
            status_code=500,
            detail="Voice service runtime dependency is missing.",
        ) from exc
    except RuntimeError as exc:
        message = str(exc)
        if _is_audio_decode_error(message):
            logger.warning("Audio decode failure in speech pipeline: %s", message)
            raise HTTPException(
                status_code=400,
                detail="Uploaded audio file could not be decoded as valid speech audio.",
            ) from exc
        logger.exception("Speech recognition pipeline failed.")
        raise HTTPException(
            status_code=500,
            detail="Speech recognition failed while processing the audio file.",
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected error while transcribing audio.")
        raise HTTPException(
            status_code=500,
            detail="Unexpected internal error during transcription.",
        ) from exc
    finally:
        await file.close()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        app,
        host=os.getenv("VOICE_HOST", "127.0.0.1"),
        port=int(os.getenv("VOICE_PORT", "8001")),
    )
