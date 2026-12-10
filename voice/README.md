# CropAdvisor Voice AI Service

Multilingual speech-to-text (STT) and hybrid online/offline text-to-speech (TTS) microservice for **CropAdvisor**, supporting **English (`en`)**, **Tamil (`ta`)**, and **Kannada (`kn`)**.

---

## Architecture

The Voice AI module keeps **two isolated Python 3.11 virtual environments** inside `voice/` so Whisper and IndicConformer dependencies never conflict, while keeping both models loaded in memory between requests:

1. **`voice/.venv`** (API server + persistent Whisper Small)
   - Runs `voice/app.py` (FastAPI + basic `uvicorn` + `python-multipart`) on `127.0.0.1:8001` (`--workers 1`).
   - `voice/whisper_engine.py` keeps **one** `WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)` instance resident in memory (~421 MB RSS) and pre-warms its CTranslate2 kernels on startup.
   - In automatic language detection mode (`language` omitted), `detect_and_maybe_transcribe` runs `model.transcribe(...)` **once** and reuses its decoded `segments` directly when English is detected with sufficient confidence—avoiding double Whisper loading and double encoder passes.
2. **`voice/.venv-indic`** (persistent AI4Bharat IndicConformer worker)
   - `voice/indic_worker.py` runs as a long-lived child process under `voice/.venv-indic/Scripts/python.exe` (~2.83 GB RSS), keeping `ai4bharat/indic-conformer-600m-multilingual` (`local_files_only=True`) warm in memory.
   - Communicates via newline-delimited UTF-8 JSON with unique request IDs (`id`) over `stdin`/`stdout`, redirecting third-party prints/C++ stdout to `stderr` and continuously draining `stderr` to prevent deadlocks.
   - Keeps `regex==2025.11.3` pinned to avoid Windows Application Control issues.
3. **`voice/worker_manager.py`**
   - Coordinates background warmup, FFmpeg 16 kHz mono WAV conversion (skipping FFmpeg when an uploaded `.wav` is already 16 kHz mono 16-bit PCM), startup/inference timeouts, automatic crash recovery/respawn, Windows Job Object process-tree cleanup (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), and graceful shutdown.
4. **`voice/tts_client.py`** (Online Fish Audio TTS client)
   - Integrates `https://api.fish.audio/v1/tts` locked exclusively to the free-tier **`s3-pro-free`** model (never switches to paid models).
   - Reads `FISH_API_KEY` from server-side environment variables only (never hardcoded, logged, or passed to subprocesses), validates MP3 audio payloads, enforces bounded total timeout + `Retry-After` handling without retrying ambiguous post-connect timeouts, limits concurrent TTS calls, and uses a single fast online attempt in `auto` mode when offline fallback is available.
5. **`voice/neural_tts_worker.py` & `voice/offline_tts.py`** (Offline Meta MMS-TTS + FFmpeg MP3 engine)
   - `neural_tts_worker.py` runs inside `voice/.venv-indic` (`torch==2.15.0+cpu`, `transformers==5.27.0`, `regex==2025.11.3`) using locally cached Safetensors models (`facebook/mms-tts-eng`, `facebook/mms-tts-tam`, `facebook/mms-tts-kan`, `local_files_only=True`).
   - Uses lazy model loading + configurable LRU caching (`NEURAL_TTS_CACHE_SIZE=2`), `model.eval()`, `torch.inference_mode()`, and benchmark-selected CPU threads (`NEURAL_TTS_THREADS=6`).
   - `offline_tts.py` manages worker readiness, bounded timeouts, crash recovery, stripped `FISH_*` subprocess env, and FFmpeg MP3 encoding.
   - `eSpeak NG` (`EspeakDiagnosticEngine`) is retained **only** for explicit diagnostic selection (`mode="espeak"`); automatic fallback never uses `eSpeak NG`.
6. **Standalone CLI fallback (preserved)**
   - `voice/language_detector.py`, `voice/whisper_stt.py`, `voice/indic_stt.py`, and `voice/voice_router.py` remain intact for standalone CLI testing.

### Key Operational Safeguards

- **Single Uvicorn worker & single-request concurrency**: Run with `--workers 1` so models are not duplicated across processes; `POST /transcribe` enforces `asyncio.Semaphore(1)` plus an inference lock so at most one transcription runs at a time.
- **Safe timeout handling**: Timed-out `indic_worker.py` processes are terminated and reaped before releasing the lock and respawning; timed-out Whisper threads keep the concurrency guard active until the in-process thread completes, deferring temp-file cleanup until file handles are released.
- **Upload limit & cleanup**: Enforces a 15 MB upload limit (`VOICE_MAX_UPLOAD_MB=15`) while streaming chunks and removes temporary upload directories on both success and failure.
- **Explicit CORS origins**: Configured via `VOICE_CORS_ORIGINS` (defaults to local frontend dev origins; wildcard `*` is ignored).
- **UTF-8 multilingual JSON**: Responses use `application/json; charset=utf-8` with `ensure_ascii=False` so Tamil and Kannada scripts return as native Unicode text.

---

## Measured Performance (CPU, Offline Mode)

Measured locally on CPU (`12` logical cores, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`) using the sample recordings in `voice/`:

| Case | File / Mode | Baseline (Cold per Request) | Optimized Warm Avg (3 runs) | Optimized Warm Median | Speedup (Median) |
| --- | --- | --- | --- | --- | --- |
| `en_auto` | `english.m4a` (auto) | 20.95s | 9.08s | 6.44s | ~3.3x |
| `en_explicit` | `english.m4a` (`en`) | 10.33s | 3.55s | 3.62s | ~2.9x |
| `ta_auto` | `tamil.m4a` (auto) | 56.35s | 5.03s | 5.06s | ~11.1x |
| `ta_explicit` | `tamil.m4a` (`ta`) | 44.90s | 1.38s | 1.42s | ~31.6x |
| `kn_auto` | `kannada.m4a` (auto, confirmation) | 11.12s | 3.44s | 3.26s | ~3.4x |
| `kn_explicit` | `kannada.m4a` (`kn`) | 45.10s | 1.84s | 1.98s | ~22.8x |

- **Cold-start server warmup**: ~55s (loading Whisper Small ~7.0s, IndicConformer STT ~43.5s, and Neural TTS runtime ~27.9s in parallel; MMS-TTS weights lazy-load on first request per language).
- **Combined STT + Neural TTS RAM (`combined_voice_rss_mb`)**: **~3.97 GB** total RSS under full load (~422 MB service + ~2,825 MB Indic STT + ~725 MB Neural TTS with LRU `cache_size=2`).
- **Offline Neural TTS (`facebook/mms-tts-{eng,tam,kan}` + FFmpeg MP3, Phase 1 vs Phase 2)**:

| Language | Phase 1 Unoptimized (Long) | Phase 2 Lazy 1st Call | Phase 2 Warm Short Avg / Median | Phase 2 Warm Long Avg |
| --- | --- | --- | --- | --- |
| `en` | 13.34s – 15.62s | 7.48s | **1.64s** / **1.67s** (target < 5s) | **3.72s** |
| `ta` | 8.39s – 23.28s | 4.18s | **1.70s** / **1.67s** (target < 5s) | **5.25s** |
| `kn` | 26.56s – 39.26s | 5.08s | **2.18s** / **2.16s** (target < 10s) | **6.41s** |

---

## Prerequisites & Licensing

- **Python 3.11**
- **FFmpeg** installed and available on `PATH` (`ffmpeg -version`)
- Locally cached HuggingFace models (`local_files_only=True` is enforced):
  - STT: `Systran/faster-whisper-small`, `ai4bharat/indic-conformer-600m-multilingual`
  - Offline Neural TTS (**`CC-BY-NC-4.0` Non-Commercial License**): `facebook/mms-tts-eng`, `facebook/mms-tts-tam`, `facebook/mms-tts-kan` (~138.5 MiB Safetensors each, ~415.6 MiB total). **Commercial deployment requires replacing MMS-TTS with a commercially licensed model.**
- *(Optional diagnostic only)* **eSpeak NG (v1.52.0+)** installed externally (`GPL-3.0-or-later`); not required for normal `auto` or `offline` operation and only used if `mode="espeak"` is explicitly requested:
  - `winget install --id eSpeak-NG.eSpeak-NG --exact` (or official GitHub MSI v1.52.0 SHA256 `7f673c709ea5dd579d3b5ebb98688cc575328a6ab7438d2bc405b88cedaeafb9`).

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

Always launch with a **single Uvicorn worker (`--workers 1`)** from the repository root:

```powershell
voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1
```

Or from inside `voice/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8001 --workers 1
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
| `VOICE_WHISPER_THREADS` | `min(6, max(4, cpu_count // 2))` | CPU threads allocated to Whisper Small (`ctranslate2`). |
| `VOICE_WORKER_STARTUP_TIMEOUT_S` | `120` | Maximum seconds to wait for worker initialization/recovery. |
| `VOICE_INFERENCE_TIMEOUT_S` | `60` | Maximum seconds allowed per FFmpeg conversion or inference request. |
| `FISH_API_KEY` | *(unset)* | Required server-side Bearer key for Fish Audio `s3-pro-free` TTS (never expose or commit). |
| `FISH_VOICE_ID_EN` | *(unset)* | Optional Fish Audio voice `reference_id` for English (`en`). |
| `FISH_VOICE_ID_TA` | *(unset)* | Optional Fish Audio voice `reference_id` for Tamil (`ta`). |
| `FISH_VOICE_ID_KN` | *(unset)* | Optional Fish Audio voice `reference_id` for Kannada (`kn`). |
| `FISH_VOICE_ID_DEFAULT` | *(unset)* | Optional fallback Fish Audio `reference_id` if a language-specific ID is unset. |
| `FISH_TTS_MAX_TEXT_CHARS` | `1000` | Maximum characters allowed per `POST /synthesize` request. |
| `FISH_TTS_TIMEOUT_S` | `15` | Per-attempt HTTP timeout (seconds) for Fish Audio requests. |
| `FISH_TTS_TOTAL_TIMEOUT_S` | `25` | Bounded total timeout (seconds) across all retries for one `POST /synthesize` call. |
| `FISH_TTS_MAX_RETRIES` | `2` | Maximum retries on pre-connect errors, `429`, or `503` in `online` mode (skipped when `mode=auto` has offline fallback). |
| `FISH_TTS_MAX_CONCURRENCY` | `2` | Maximum simultaneous outbound Fish Audio TTS requests. |
| `VOICE_TTS_MODE` | `auto` | Default TTS mode (`auto`, `online`, `offline`, or diagnostic `espeak`). |
| `NEURAL_TTS_CACHE_SIZE` | `2` | Max MMS-TTS models kept in the LRU cache inside `neural_tts_worker.py` (`1`–`3`). |
| `NEURAL_TTS_THREADS` | `min(6, max(4, cpu_count // 2))` | PyTorch CPU intra-op threads for MMS-TTS inference (`interop=1`). |
| `OFFLINE_TTS_TIMEOUT_S` | `30` | Combined timeout (seconds) for offline MMS-TTS synthesis + FFmpeg MP3 encoding. |
| `ESPEAK_NG_PATH` | *(auto-detected)* | Optional explicit path to `espeak-ng.exe` (diagnostic `mode="espeak"` only). |
| `ESPEAK_VOICE_EN` / `TA` / `KN` | `en` / `ta` / `kn` | Diagnostic eSpeak NG voice names. |
| `ESPEAK_SPEED` / `ESPEAK_PITCH` | *(default)* | Diagnostic eSpeak NG speed (`-s`) / pitch (`-p`). |

---

## API Reference (For Frontend & Backend Integration)

### `GET /health`

Checks **runtime dependencies**, **local model cache readiness**, and **live persistent worker status** (including per-process RSS/peak RAM). Does not trigger inference or downloads.

#### Response (`200 OK` when `"status": "ok"`, `503 Service Unavailable` when `"warming_up"` or `"degraded"`)

```json
{
  "status": "ok",
  "service": "cropadvisor-voice",
  "stt_mode": "offline",
  "supported_languages": ["en", "ta", "kn"],
  "max_upload_mb": 15,
  "transcription_busy": false,
  "combined_voice_rss_mb": 3971.2,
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
  },
  "worker_status": {
    "whisper_small": {
      "ready": true,
      "state": "ready",
      "load_seconds": 7.027,
      "pid": 2564,
      "memory_mb": { "rss_mb": 421.7, "peak_rss_mb": 722.9 },
      "error": null
    },
    "indic_conformer": {
      "ready": true,
      "state": "ready",
      "load_seconds": 43.472,
      "pid": 31844,
      "restarts": 0,
      "memory_mb": { "rss_mb": 2824.8, "peak_rss_mb": 2829.4 },
      "error": null
    },
    "total_rss_mb": 3246.5
  },
  "tts": {
    "configured": true,
    "mode": "online",
    "provider": "fish-audio",
    "model": "s3-pro-free",
    "output_format": "mp3",
    "max_text_chars": 1000,
    "offline_fallback_required": false,
    "voice_ids_configured": { "en": false, "ta": false, "kn": false },
    "effective_mode": "auto",
    "ready": true,
    "offline": {
      "available": true,
      "engine": "mms-tts",
      "state": "ready",
      "models": {
        "en": { "ready": true, "repo_id": "facebook/mms-tts-eng", "local_files_only": true, "missing_files": [] },
        "ta": { "ready": true, "repo_id": "facebook/mms-tts-tam", "local_files_only": true, "missing_files": [] },
        "kn": { "ready": true, "repo_id": "facebook/mms-tts-kan", "local_files_only": true, "missing_files": [] }
      },
      "ffmpeg_ready": true,
      "loaded_languages": ["ta", "kn"],
      "cache_size": 2,
      "threads": 6,
      "load_seconds": 27.85,
      "pid": 3336,
      "restarts": 0,
      "memory_mb": { "rss_mb": 724.7, "peak_rss_mb": 947.4 },
      "error": null,
      "license": "CC-BY-NC-4.0",
      "supported_languages": ["en", "ta", "kn"],
      "diagnostic_espeak_available": true
    }
  }
}
```

> Note: Overall HTTP `200`/`503` readiness reflects the **offline STT** runtime and models (and waits during initial startup warmup for `neural_tts_worker`). `tts.offline.available` shows whether MMS-TTS + FFmpeg synthesis is ready; `tts.configured` shows whether `FISH_API_KEY` is set.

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
  "text": "My tomato plant leaves are turning yellow. What should I do to protect my crops?"
}
```

For Tamil (`ta`) or Kannada (`kn`), `engine` is `"indic-conformer"` and `text` is UTF-8 Tamil or Kannada script:

```json
{
  "status": "success",
  "language": "ta",
  "engine": "indic-conformer",
  "text": "என்ன்னுடைய தக்காளிச் செடியின் இலைகள் மஞ்சள் நிறமாக மாறுகின்றன நான் என்ன செய்ய வேண்டும்"
}
```

#### Response 2: Low-Confidence Language Detection (`200 OK`)

When `language` is omitted and confidence `< 60%`, margin between top two languages `< 15%`, or top Whisper language is outside `["en", "ta", "kn"]`:

```json
{
  "status": "confirmation_required",
  "language": "kn",
  "confidence": 37.61,
  "margin": 4.39,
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
| `503 Service Unavailable` | Service warming up (`GET /health`), worker unavailable, or a timed-out in-process Whisper inference is still finishing. |
| `504 Gateway Timeout` | FFmpeg conversion or model inference exceeded `VOICE_INFERENCE_TIMEOUT_S`. |

---

### `POST /synthesize`

Synthesizes advisory text into **MP3 audio** (`audio/mpeg`), using Fish Audio's **`s3-pro-free`** online and **Meta MMS-TTS (`facebook/mms-tts-{eng,tam,kan}`) + FFmpeg** offline.

#### Request (`application/json`)

```json
{
  "text": "Apply neem oil spray in the evening to control aphids.",
  "language": "en",
  "mode": "auto"
}
```

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `text` | String | Yes | Non-empty text to speak (`1` to `FISH_TTS_MAX_TEXT_CHARS`, default `1000` chars). |
| `language` | String | Yes | Language code: `en`, `ta`, or `kn`. |
| `mode` | String | No | `"auto"` (default: fast online attempt with automatic MMS-TTS offline fallback), `"online"` (Fish Audio only), `"offline"` (MMS-TTS only, zero external network requests), or diagnostic `"espeak"`. |

#### Success Response (`200 OK`)

- **Content-Type:** `audio/mpeg`
- **Headers (CORS-exposed):**
  - `Cache-Control: no-store`, `Pragma: no-cache`
  - `Content-Disposition: inline; filename="speech.mp3"`
  - `X-TTS-Engine`: `"fish-audio"`, `"mms-tts"`, or diagnostic `"espeak-ng"`
  - `X-TTS-Provider`: `"fish-audio"`, `"mms-tts"`, or diagnostic `"espeak-ng"`
  - `X-TTS-Model`: `"s3-pro-free"` (online) or `"facebook/mms-tts-{eng,tam,kan}"` (offline)
  - `X-TTS-Mode`: `"online"`, `"offline"`, or `"diagnostic-offline"`
  - `X-TTS-Fallback-Used`: `"true"` or `"false"`
  - `X-TTS-Fallback-Reason`: Fish Audio failure reason (present when `X-TTS-Fallback-Used: true`)
- **Body:** Binary MP3 audio bytes.

#### Error Distinction: Client Validation vs. Offline Fallback Required

1. **Client Validation Error (`422 Unprocessable Entity`, `fallback_required: false`)** — invalid language, empty text, or text exceeding `max_text_chars`:

```json
{
  "detail": "Text must not be empty.",
  "error_code": "tts_validation_error",
  "fallback_required": false
}
```

2. **Online Provider Unavailable (`429` / `502` / `503` / `504`, `fallback_required: true`)** — missing `FISH_API_KEY`, offline/network error, timeout, rate limit, auth/quota error, or invalid upstream audio:

```json
{
  "detail": "Online TTS provider is unavailable; offline TTS fallback is required.",
  "error_code": "tts_offline_fallback_required",
  "fallback_required": true,
  "provider": "fish-audio",
  "model": "s3-pro-free",
  "reason": "network_unavailable"
}
```

Possible `reason` values: `missing_api_key`, `network_unavailable`, `timeout`, `rate_limited`, `auth_failed`, `billing_or_quota`, `provider_error`.

---

## Quick Test Examples

### Manual Live Fish Audio TTS Testing (`en`, `ta`, `kn`)

Set your API key (and optional per-language `FISH_VOICE_ID_*`) in the server terminal **only**—never commit or print it:

```powershell
$env:FISH_API_KEY = "<your-fish-api-key>"
# Optional per-language speaker IDs:
# $env:FISH_VOICE_ID_EN = "<english-reference-id>"
# $env:FISH_VOICE_ID_TA = "<tamil-reference-id>"
# $env:FISH_VOICE_ID_KN = "<kannada-reference-id>"

voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1
```

In a second terminal, test all three languages and verify `tts.configured: true` in `/health`:

```powershell
# 1. Confirm TTS readiness (key is never shown)
Invoke-RestMethod http://127.0.0.1:8001/health | ConvertTo-Json -Depth 5

# 2. English MP3
curl.exe -X POST http://127.0.0.1:8001/synthesize `
  -H "Content-Type: application/json" `
  -d '{"text":"Water your tomato plants early in the morning.","language":"en"}' `
  --output test_en.mp3

# 3. Tamil MP3 (UTF-8 JSON via file to avoid PowerShell encoding quirks)
'{"text":"தக்காளி செடிகளுக்கு காலையில் நீர் பாய்ச்சவும்.","language":"ta"}' | Set-Content -Encoding utf8 req_ta.json
curl.exe -X POST http://127.0.0.1:8001/synthesize -H "Content-Type: application/json; charset=utf-8" --data-binary "@req_ta.json" --output test_ta.mp3

# 4. Kannada MP3
'{"text":"ಟೊಮೆಟೊ ಗಿಡಗಳಿಗೆ ಬೆಳಗ್ಗೆ ನೀರು ಹಾಕಿ.","language":"kn"}' | Set-Content -Encoding utf8 req_kn.json
curl.exe -X POST http://127.0.0.1:8001/synthesize -H "Content-Type: application/json; charset=utf-8" --data-binary "@req_kn.json" --output test_kn.mp3
```

### Manual Offline Pronunciation Testing (`MMS-TTS`, `en`, `ta`, `kn`)

To test offline neural TTS explicitly (without making any external network requests):

```powershell
# Start server without FISH_API_KEY (or pass "mode":"offline" in JSON)
voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1
```

In a second terminal, generate and listen to all three languages:

```powershell
# English (explicit offline MMS-TTS)
curl.exe -D headers_en.txt -X POST http://127.0.0.1:8001/synthesize `
  -H "Content-Type: application/json" `
  -d '{"text":"Apply neem oil spray in the evening to protect your tomato crop.","language":"en","mode":"offline"}' `
  --output offline_en.mp3

# Tamil (explicit offline MMS-TTS, UTF-8 file)
'{"text":"மாலை நேரத்தில் வேப்ப எண்ணெய் தெளிக்கவும்.","language":"ta","mode":"offline"}' | Set-Content -Encoding utf8 off_ta.json
curl.exe -D headers_ta.txt -X POST http://127.0.0.1:8001/synthesize -H "Content-Type: application/json; charset=utf-8" --data-binary "@off_ta.json" --output offline_ta.mp3

# Kannada (explicit offline MMS-TTS, UTF-8 file)
'{"text":"ಸಂಜೆ ವೇಳೆಯಲ್ಲಿ ಬೇವಿನ ಎಣ್ಣೆ ಸಿಂಪಡಿಸಿ.","language":"kn","mode":"offline"}' | Set-Content -Encoding utf8 off_kn.json
curl.exe -D headers_kn.txt -X POST http://127.0.0.1:8001/synthesize -H "Content-Type: application/json; charset=utf-8" --data-binary "@off_kn.json" --output offline_kn.mp3
```

Verify `headers_en.txt` / `headers_ta.txt` / `headers_kn.txt` contain `X-TTS-Engine: mms-tts`, `X-TTS-Mode: offline`, `X-TTS-Model: facebook/mms-tts-...`, and `Cache-Control: no-store`, and open `offline_en.mp3`, `offline_ta.mp3`, and `offline_kn.mp3` in your media player. (Diagnostic `eSpeak NG` is only invoked if `"mode":"espeak"` is passed explicitly.)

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

- Offline speech recognition (`GET /health`, `POST /transcribe`) runs locally on CPU.
- Online Text-to-Speech (`POST /synthesize`) uses Fish Audio `s3-pro-free` and automatically falls back to local **Meta MMS-TTS (`CC-BY-NC-4.0`) + FFmpeg** when unavailable (or when `mode="offline"` is requested).
- Offline mobile execution is not implemented or claimed based on desktop/laptop tests.
