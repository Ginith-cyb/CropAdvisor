# CropAdvisor Voice AI Service

Multilingual speech-to-text microservice for **CropAdvisor**, supporting **English (`en`)**, **Tamil (`ta`)**, and **Kannada (`kn`)** via a FastAPI wrapper around `voice_router.process_audio`.

---

## Architecture

The Voice AI module uses **two isolated Python 3.11 virtual environments** inside `voice/` so Whisper and IndicConformer dependencies never conflict:

1. **`voice/.venv`** (API server + Whisper Small)
   - Runs `voice/app.py` (FastAPI + basic `uvicorn` + `python-multipart`) on `127.0.0.1:8001`.
   - Runs `voice/language_detector.py` and `voice/whisper_stt.py` (`Systran/faster-whisper-small`, `local_files_only=True`).
2. **`voice/.venv-indic`** (AI4Bharat IndicConformer)
   - Runs `voice/indic_stt.py` (`ai4bharat/indic-conformer-600m-multilingual`, `local_files_only=True`).
   - Keeps `regex==2025.11.3` pinned to avoid Windows Application Control issues.
3. **`voice/voice_router.py`**
   - Orchestrates language detection, FFmpeg conversion to 16 kHz mono PCM WAV for Indic languages, and subprocess dispatch to the appropriate environment.

### Key Operational Safeguards

- **Single-concurrency inference**: `POST /transcribe` uses an `asyncio.Semaphore(1)` so only one transcription runs at a time, protecting CPU and RAM.
- **Upload limit & cleanup**: Enforces a 15 MB upload limit (`VOICE_MAX_UPLOAD_MB=15`) while streaming chunks and deletes all temporary upload directories in `finally` blocks even when requests fail.
- **Explicit CORS origins**: Configured via `VOICE_CORS_ORIGINS` (defaults to local frontend dev origins; wildcard `*` is rejected).
- **UTF-8 multilingual JSON**: Responses use `application/json; charset=utf-8` with `ensure_ascii=False` so Tamil and Kannada scripts return as native Unicode text.

---

## Prerequisites

- **Python 3.11**
- **FFmpeg** installed and available on `PATH` (`ffmpeg -version`)
- Locally cached HuggingFace models (`local_files_only=True` is enforced by the pipeline):
  - `Systran/faster-whisper-small`
  - `ai4bharat/indic-conformer-600m-multilingual`

---

## Environment Setup

From the repository root (`CropAdvisor/`):

### 1. Whisper + FastAPI environment (`voice/.venv`)

```powershell
py -3.11 -m venv voice\.venv
voice\.venv\Scripts\python.exe -m pip install -r voice\requirements.txt
voice\.venv\Scripts\python.exe -m pip check
```

### 2. IndicConformer environment (`voice/.venv-indic`)

```powershell
py -3.11 -m venv voice\.venv-indic
voice\.venv-indic\Scripts\python.exe -m pip install -r voice\requirements-indic.txt
voice\.venv-indic\Scripts\python.exe -m pip check
```

> **Important:** Keep `voice/.venv` and `voice/.venv-indic` separate, and keep `regex==2025.11.3` pinned in `voice/.venv-indic`.

---

## Running the Service

From the repository root:

```powershell
voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001
```

Or from inside `voice/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8001
```

Interactive OpenAPI docs are available locally at:
- Swagger UI: `http://127.0.0.1:8001/docs`
- OpenAPI JSON: `http://127.0.0.1:8001/openapi.json`

### Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `VOICE_HOST` | `127.0.0.1` | Bind host when running `python voice/app.py`. |
| `VOICE_PORT` | `8001` | Bind port when running `python voice/app.py`. |
| `VOICE_MAX_UPLOAD_MB` | `15` | Maximum uploaded audio file size in MiB. |
| `VOICE_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173` | Comma-separated explicit frontend origins allowed for CORS (`*` is ignored). |

---

## API Reference (For Frontend & Backend Integration)

### `GET /health`

Checks **runtime dependencies** (virtual environments, FFmpeg, pipeline scripts) separately from **local model readiness** (HuggingFace cache files on disk). Does not load AI models into RAM or download files.

#### Response (`200 OK` when healthy, `503 Service Unavailable` when `degraded`)

```json
{
  "status": "ok",
  "service": "cropadvisor-voice",
  "supported_languages": ["en", "ta", "kn"],
  "max_upload_mb": 15,
  "transcription_busy": false,
  "runtime_dependencies": {
    "whisper_venv": { "ready": true },
    "indic_venv": { "ready": true },
    "ffmpeg": { "ready": true },
    "pipeline_scripts": { "ready": true, "missing": [] }
  },
  "model_readiness": {
    "whisper_small": {
      "ready": true,
      "repo_id": "Systran/faster-whisper-small",
      "local_files_only": true,
      "missing_files": []
    },
    "indic_conformer": {
      "ready": true,
      "repo_id": "ai4bharat/indic-conformer-600m-multilingual",
      "local_files_only": true,
      "missing_files": []
    }
  }
}
```

---

### `POST /transcribe`

Transcribes an uploaded audio file.

#### Request (`multipart/form-data`)

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `file` | File | Yes | Audio recording (`.wav`, `.mp3`, `.m4a`, `.mp4`, `.aac`, `.ogg`, `.oga`, `.opus`, `.flac`, `.webm`, `.amr`, `.3gp`). Max **15 MB**. |
| `language` | String (Form) | No | Confirmed language code: `en`, `ta`, or `kn`. Omit (or leave blank) to run automatic language detection first. |

#### Response 1: Confident Detection or Confirmed Language (`200 OK`)

```json
{
  "status": "success",
  "language": "en",
  "engine": "whisper-small",
  "text": "What fertilizer should I use for paddy?"
}
```

For Tamil (`ta`) or Kannada (`kn`), `engine` is `"indic-conformer"` and `text` is UTF-8 Tamil or Kannada script:

```json
{
  "status": "success",
  "language": "ta",
  "engine": "indic-conformer",
  "text": "நெல் பயிருக்கு எந்த உரம் போடலாம்"
}
```

#### Response 2: Low-Confidence Language Detection (`200 OK`)

When `language` is omitted and confidence `< 60%`, margin between top two languages `< 15%`, or top Whisper language is outside `["en", "ta", "kn"]`:

```json
{
  "status": "confirmation_required",
  "language": "kn",
  "confidence": 48.21,
  "margin": 7.54,
  "needs_confirmation": true
}
```

**Recommended Frontend Flow:**
1. Send `POST /transcribe` with `file` only.
2. If `status === "success"`, display/submit `text` and `language`.
3. If `status === "confirmation_required"`, prompt the user to confirm/select `en`, `ta`, or `kn` (pre-selecting `response.language`), then re-submit the same `file` with `language` set to the user's choice.

#### Error Responses

All errors return JSON with a `detail` message:

| HTTP Status | Meaning |
| --- | --- |
| `400 Bad Request` | Uploaded file is empty (0 bytes) or contains corrupted/unreadable audio. |
| `413 Payload Too Large` | Uploaded file exceeds the 15 MB limit. |
| `415 Unsupported Media Type` | Unsupported file extension or non-audio MIME type. |
| `422 Unprocessable Entity` | Missing `file` field or invalid `language` value (must be `en`, `ta`, or `kn`). |
| `500 Internal Server Error` | Unexpected failure in the speech pipeline or missing runtime executable. |
| `503 Service Unavailable` | Returned by `GET /health` when runtime dependencies or local models are not ready. |

---

## Quick Test Examples

### `curl`

```bash
# Health check
curl http://127.0.0.1:8001/health

# Auto-detect language
curl -X POST http://127.0.0.1:8001/transcribe \
  -F "file=@voice/english.m4a"

# Explicit language confirmation (en, ta, kn)
curl -X POST http://127.0.0.1:8001/transcribe \
  -F "file=@voice/tamil.m4a" \
  -F "language=ta"
```

### JavaScript (`fetch`)

```javascript
const formData = new FormData();
formData.append("file", audioBlob, "recording.webm");
if (confirmedLanguage) {
  formData.append("language", confirmedLanguage); // "en" | "ta" | "kn"
}

const response = await fetch("http://127.0.0.1:8001/transcribe", {
  method: "POST",
  body: formData,
});
const data = await response.json();
```

---

## Current Scope Notes

- Covers speech recognition (`GET /health` and `POST /transcribe`) on local CPU environments.
- Text-to-speech (Fish Audio) and offline mobile execution are not implemented in this service.
