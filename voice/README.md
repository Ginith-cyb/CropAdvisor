# CropAdvisor Voice AI Service

Multilingual speech-to-text (STT) and hybrid online/offline text-to-speech (TTS) microservice for **CropAdvisor**, supporting **English (`en`)**, **Tamil (`ta`)**, and **Kannada (`kn`)**.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Mandatory vs. Optional Dependencies](#mandatory-vs-optional-dependencies)
3. [Hardware Requirements & Measured Performance](#hardware-requirements--measured-performance)
4. [First-Time Teammate Setup (Windows PowerShell)](#first-time-teammate-setup-windows-powershell)
5. [Running & Stopping the Voice API Server](#running--stopping-the-voice-api-server)
6. [Configuration & Environment Variables](#configuration--environment-variables)
7. [API Integration Reference](#api-integration-reference)
8. [Frontend JavaScript Integration Examples](#frontend-javascript-integration-examples)
9. [Agricultural AI Backend Integration Flow](#agricultural-ai-backend-integration-flow)
10. [Remote, LAN & Offline Deployment Boundaries](#remote-lan--offline-deployment-boundaries)
11. [Windows Troubleshooting Guide](#windows-troubleshooting-guide)
12. [Licensing & Attribution](#licensing--attribution)
13. [Git Hygiene Verification](#git-hygiene-verification)
14. [Final Teammate Setup & Verification Checklist](#final-teammate-setup--verification-checklist)

---

## Architecture Overview

The Voice AI module keeps **two isolated Python 3.11 virtual environments** inside `voice/` so Whisper and Indic/PyTorch dependencies never conflict, while keeping persistent workers loaded in memory between requests:

1. **`voice/.venv`** (FastAPI server + persistent Whisper Small)
   - Runs [app.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/app.py) (`FastAPI` + minimal `uvicorn` + `python-multipart` + `httpx`) on `127.0.0.1:8001` (`--workers 1`).
   - [whisper_engine.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/whisper_engine.py) keeps one `WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)` instance resident in memory.
   - When `language` is omitted in `POST /transcribe`, `detect_and_maybe_transcribe` runs `model.transcribe(...)` **once** and reuses its decoded segments directly when English is detected with sufficient confidence.
2. **`voice/.venv-indic`** (persistent IndicConformer STT & Meta MMS-TTS workers)
   - [indic_worker.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/indic_worker.py) keeps `ai4bharat/indic-conformer-600m-multilingual` (`local_files_only=True`) resident in memory for Tamil (`ta`) and Kannada (`kn`) speech recognition.
   - [neural_tts_worker.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/neural_tts_worker.py) runs **Meta MMS-TTS** (`facebook/mms-tts-eng`, `facebook/mms-tts-tam`, `facebook/mms-tts-kan`, `local_files_only=True`) with lazy loading, configurable LRU caching (`NEURAL_TTS_CACHE_SIZE=2`), `model.eval()`, and `torch.inference_mode()`.
   - Communicates via newline-delimited UTF-8 JSON with unique request IDs (`id`) over `stdin`/`stdout`, redirecting third-party/native `stdout` (`fd 1`) to `stderr` (`fd 2`) and continuously draining `stderr` to prevent deadlocks.
   - Pins `regex==2025.11.3` to avoid Windows Application Control blocks.
3. **`voice/worker_manager.py` & `voice/offline_tts.py`**
   - [worker_manager.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/worker_manager.py) coordinates startup warmup, FFmpeg 16 kHz mono WAV conversion (skipping FFmpeg when an uploaded `.wav` is already 16 kHz mono 16-bit PCM), startup/inference timeouts, crash recovery, deferred Windows temp-dir cleanup, and Win32 Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) process-tree cleanup.
   - [offline_tts.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/offline_tts.py) manages `NeuralTTSEngine` (`mms-tts`), strips `FISH_*` environment variables from subprocesses, encodes WAV to MP3 via FFmpeg, and retains `EspeakDiagnosticEngine` (`eSpeak NG`) strictly for explicit diagnostic selection (`mode="espeak"`).
4. **`voice/tts_client.py`** (Online Fish Audio TTS client)
   - Integrates `https://api.fish.audio/v1/tts` locked exclusively to **`s3-pro-free`** (never switches to paid models).
   - Reads `FISH_API_KEY` solely from server-side environment variables, enforces bounded timeouts, honors `Retry-After` without retrying ambiguous post-connect timeouts, limits concurrent outbound calls, and performs a single fast online attempt in `mode="auto"` when offline MMS-TTS is available.
5. **Standalone CLI fallback (preserved)**
   - [language_detector.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/language_detector.py), [whisper_stt.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/whisper_stt.py), [indic_stt.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/indic_stt.py), and [voice_router.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/voice_router.py) remain intact for standalone CLI testing.

---

## Mandatory vs. Optional Dependencies

### Mandatory (Required to Run the Voice Service)

| Component | Purpose | Location / Scope |
| --- | --- | --- |
| **Windows 10/11 (64-bit x64)** | Target host OS (Win32 Job Objects & `.venv\Scripts\python.exe`) | Host OS |
| **Python 3.11 (64-bit)** | Required runtime for both virtual environments | Host OS (`py -3.11`) |
| **Microsoft VC++ Redistributable (`2015–2022 x64`)** | Native C++ runtime required by PyTorch, ONNX Runtime, and CTranslate2 | Host OS (usually preinstalled) |
| **FFmpeg (with `libmp3lame`)** | Converts uploaded audio to 16 kHz mono WAV and encodes TTS WAV to MP3 | Host OS (`PATH`) |
| **`voice/.venv`** | FastAPI, minimal Uvicorn, `python-multipart`, `httpx`, `faster-whisper` | `voice/requirements.txt` |
| **`voice/.venv-indic`** | PyTorch CPU (`2.15.0+cpu`), Transformers (`5.27.0`), SoundFile, `regex==2025.11.3` | `voice/requirements-indic.txt` |
| **Whisper Small cache** | English STT and automatic language detection (`Systran/faster-whisper-small`) | Local Hugging Face cache |
| **IndicConformer cache** | Tamil & Kannada STT (`ai4bharat/indic-conformer-600m-multilingual`) | Local Hugging Face cache |
| **Meta MMS-TTS caches** | Offline neural TTS (`facebook/mms-tts-eng`, `mms-tts-tam`, `mms-tts-kan`) | Local Hugging Face cache |

### Optional (Not Required for Default Operation)

| Component | Purpose | Notes |
| --- | --- | --- |
| **Fish Audio API key (`FISH_API_KEY`)** | Higher-quality online TTS via `s3-pro-free` | If omitted, `auto` mode switches to offline MMS-TTS automatically |
| **Fish Audio Voice IDs (`FISH_VOICE_ID_*`)** | Custom speaker `reference_id` per language | Uses Fish Audio default speaker when unset |
| **eSpeak NG (`1.52.0+`)** | Diagnostic-only fallback test (`mode="espeak"`) | **Not required** for `auto`, `online`, or `offline` modes; never used in automatic fallback |

---

## Hardware Requirements & Measured Performance

### Estimated Hardware & Disk Requirements (For Teammates)

> **Note:** Hardware requirements below are practical estimates for running the full local stack (Whisper + IndicConformer + MMS-TTS + OS + frontend/backend) comfortably without heavy swap thrashing.

- **CPU:** Multi-core 64-bit x86_64 processor (6+ physical cores recommended; GPU is **not** required).
- **RAM:** **8 GB minimum** (tight when running browser + IDE + voice workers); **16 GB recommended** (~4 GB used by Voice AI workers alone).
- **Disk Space:** **10–12 GB free space recommended** (minimum ~8 GB) to cover:
  - Cached AI models (**~3.5 GB** total):
    - `Systran/faster-whisper-small`: **~486.2 MB**
    - `ai4bharat/indic-conformer-600m-multilingual`: **~2.6 GB**
    - `facebook/mms-tts-eng`, `facebook/mms-tts-tam`, `facebook/mms-tts-kan` (Safetensors + config/tokenizer only): **~415.6 MiB** (~138.5 MiB each)
  - Two virtual environments (`voice/.venv` + `voice/.venv-indic` with PyTorch CPU, ONNX Runtime, Transformers, CTranslate2): **~2.5–3.5 GB**
  - FFmpeg binary + temporary Hugging Face download buffers & audio conversion scratch files: **~2–4 GB** headroom.

### Measured Performance (Observed Locally on CPU, Offline Mode)

Measured on a 12-logical-CPU Windows x64 machine with `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1`:

- **Cold-Start Server Warmup:** **55.23s** (Whisper Small ~7.0s, IndicConformer STT ~43.5s, and Neural TTS worker runtime ~27.9s loading in parallel; MMS-TTS weights lazy-load on first synthesis request per language).

#### Speech-to-Text (`POST /transcribe`)

| Case | Sample File / Mode | Baseline (Cold/Req) | Optimized Warm Avg (3 runs) | Optimized Warm Median | Speedup (Median) |
| --- | --- | --- | --- | --- | --- |
| `en_auto` | `english.m4a` (auto) | 20.95s | **9.08s** | **6.44s** | ~3.3x |
| `en_explicit` | `english.m4a` (`en`) | 10.33s | **3.55s** | **3.62s** | ~2.9x |
| `ta_auto` | `tamil.m4a` (auto) | 56.35s | **5.03s** | **5.06s** | ~11.1x |
| `ta_explicit` | `tamil.m4a` (`ta`) | 44.90s | **1.38s** | **1.42s** | ~31.6x |
| `kn_auto` | `kannada.m4a` (auto, confirmation) | 11.12s | **3.44s** | **3.26s** | ~3.4x |
| `kn_explicit` | `kannada.m4a` (`kn`) | 45.10s | **1.84s** | **1.98s** | ~22.8x |

#### Offline Neural Text-to-Speech (`POST /synthesize`, `mode="offline"`, `NEURAL_TTS_THREADS=6`)

| Language | Phase 1 Unoptimized (Long) | Phase 2 Lazy 1st Call | Phase 2 Warm Short Avg / Median (3 runs) | Phase 2 Warm Long Avg (2 runs) |
| --- | --- | --- | --- | --- |
| `en` | 13.34s – 15.62s | 7.48s | **1.64s** / **1.67s** (`3.33s` audio) | **3.72s** (`8.05s` audio) |
| `ta` | 8.39s – 23.28s | 4.18s | **1.70s** / **1.67s** (`3.17s` audio) | **5.25s** (`11.20s` audio) |
| `kn` | 26.56s – 39.26s | 5.08s | **2.18s** / **2.16s** (`4.19s` audio) | **6.41s** (`14.48s` audio) |

- **Automatic Online-to-Offline Fallback (`mode="auto"`, network disabled):** `ta` completed in **2.99s** (`X-TTS-Engine: mms-tts`, `X-TTS-Fallback-Reason: network_unavailable`).
- **Measured Combined RAM (`combined_voice_rss_mb`):** **3,971.2 MB (~3.88 GB)** under full STT + TTS (`cache_size=2`) load:
  - FastAPI + Whisper Small (`voice/.venv`): **421.7 MB** RSS (**722.9 MB** peak)
  - IndicConformer STT (`voice/.venv-indic`): **2,824.8 MB** RSS (**2,829.4 MB** peak)
  - Neural MMS-TTS (`voice/.venv-indic`): **724.7 MB** RSS (**947.4 MB** peak)

---

## First-Time Teammate Setup (Windows PowerShell)

Run all commands below from the repository root (`CropAdvisor\`) in a standard Windows PowerShell terminal. Do **not** disable Windows security features; invoke `.venv\Scripts\python.exe` directly so PowerShell script ExecutionPolicy does not block activation.

### Step 1: Clone & Verify Python 3.11

```powershell
git clone <your-repo-url> CropAdvisor
cd CropAdvisor
git checkout voice-ai

py -3.11 --version
# Expected: Python 3.11.x
```

If Python 3.11 is not installed, install it from the official Python 3.11 Windows x64 installer (`python.org`) or via Winget (`winget install --id Python.Python.3.11 --exact`).

### Step 2: Install FFmpeg (Mandatory)

```powershell
# Option A: Install via Winget
winget install --id Gyan.FFmpeg --exact --accept-source-agreements --accept-package-agreements
```

Close and reopen PowerShell so `PATH` refreshes, then verify FFmpeg and MP3 encoding support:

```powershell
ffmpeg -version | Select-Object -First 2
ffmpeg -encoders | Select-String "libmp3lame"
```

*(Option B: Download the official `ffmpeg-release-essentials.zip` from [gyan.dev/ffmpeg/builds](https://www.gyan.dev/ffmpeg/builds/), extract it, add its `bin` folder to your User `PATH`, and reopen PowerShell.)*

### Step 3: Create Both Virtual Environments & Install Dependencies

```powershell
# 1. Whisper + FastAPI environment (voice/.venv)
py -3.11 -m venv voice\.venv
voice\.venv\Scripts\python.exe -m pip install --upgrade pip
voice\.venv\Scripts\python.exe -m pip install -r voice\requirements.txt
voice\.venv\Scripts\python.exe -m pip check

# 2. IndicConformer + MMS-TTS environment (voice/.venv-indic)
# Uses CPU-only PyTorch wheels (--extra-index-url in voice/requirements-indic.txt) and pins regex==2025.11.3
py -3.11 -m venv voice\.venv-indic
voice\.venv-indic\Scripts\python.exe -m pip install --upgrade pip
voice\.venv-indic\Scripts\python.exe -m pip install -r voice\requirements-indic.txt
voice\.venv-indic\Scripts\python.exe -m pip check
voice\.venv-indic\Scripts\python.exe -c "import regex; print('regex:', regex.__version__)"
```

> **Important:** Keep `voice/.venv` and `voice/.venv-indic` completely separate, and preserve `regex==2025.11.3` in `voice/.venv-indic`.

### Step 4: Download & Pre-Cache Required AI Models

Because all runtime modules enforce `local_files_only=True`, first-time teammates must populate their local Hugging Face cache (`%USERPROFILE%\.cache\huggingface\hub\`) once while online.

#### 4a. Whisper Small (`Systran/faster-whisper-small`, ~486 MB)

```powershell
voice\.venv\Scripts\python.exe -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8'); print('Whisper Small cached')"
```

#### 4b. AI4Bharat IndicConformer (`ai4bharat/indic-conformer-600m-multilingual`, ~2.6 GB)

If `ai4bharat/indic-conformer-600m-multilingual` requires gated access on your Hugging Face account:
1. Open [huggingface.co/ai4bharat/indic-conformer-600m-multilingual](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual), sign in, and accept the model license terms if prompted.
2. Create a **Read-only** Hugging Face access token in your HF account settings (`https://huggingface.co/settings/tokens`).
3. Set the token only in your current PowerShell session (never commit it to Git):

```powershell
# Only needed if Hugging Face requests authentication for gated models:
$env:HF_TOKEN = "<your-read-only-huggingface-token>"
# Or store via CLI: voice\.venv-indic\Scripts\hf.exe auth login

voice\.venv-indic\Scripts\python.exe -c "from transformers import AutoModel; AutoModel.from_pretrained('ai4bharat/indic-conformer-600m-multilingual', trust_remote_code=True); print('IndicConformer cached')"

# Clear token from current shell once download finishes:
Remove-Item Env:HF_TOKEN -ErrorAction SilentlyContinue
```

#### 4c. Meta MMS-TTS Safetensors (`en`, `ta`, `kn`, ~415.6 MiB total)

Download **only** Safetensors weights and tokenizer/config files (skipping duplicate `pytorch_model.bin` weights):

```powershell
voice\.venv-indic\Scripts\python.exe -c "from huggingface_hub import snapshot_download; [print(r, snapshot_download(r, allow_patterns=['*.safetensors','*.json','*.txt'], ignore_patterns=['*.bin','*.h5','*.msgpack','*.ot'])) for r in ('facebook/mms-tts-eng','facebook/mms-tts-tam','facebook/mms-tts-kan')]"
```

Verify all 3 MMS-TTS models work offline (`HF_HUB_OFFLINE=1`):

```powershell
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"
voice\.venv-indic\Scripts\python.exe -c "from transformers import AutoTokenizer, VitsModel; [VitsModel.from_pretrained(m, local_files_only=True) and AutoTokenizer.from_pretrained(m, local_files_only=True) for m in ('facebook/mms-tts-eng','facebook/mms-tts-tam','facebook/mms-tts-kan')]; print('Offline MMS-TTS cache OK')"
Remove-Item Env:HF_HUB_OFFLINE, Env:TRANSFORMERS_OFFLINE -ErrorAction SilentlyContinue
```

### Step 5: Configure Fish Audio API Key (Optional for Online TTS)

`voice/app.py` reads `FISH_API_KEY` directly from the process environment (it does **not** auto-load `.env` files). Set your key only in the terminal session running the server—never hardcode, log, or commit it:

```powershell
$env:FISH_API_KEY = "<your-fish-audio-api-key>"

# Optional per-language speaker reference IDs:
# $env:FISH_VOICE_ID_EN = "<english-reference-id>"
# $env:FISH_VOICE_ID_TA = "<tamil-reference-id>"
# $env:FISH_VOICE_ID_KN = "<kannada-reference-id>"
```

If `FISH_API_KEY` is omitted, `POST /synthesize` in default `auto` mode automatically falls back to offline MMS-TTS (`s3-pro-free` is never switched to a paid model).

### Step 6: Optional Diagnostic eSpeak NG (Skip Unless Testing `mode="espeak"`)

```powershell
# Only install if you explicitly need diagnostic mode="espeak":
winget install --id eSpeak-NG.eSpeak-NG --exact --accept-source-agreements --accept-package-agreements
```

---

## Running & Stopping the Voice API Server

### Start the Server

Always launch with a **single Uvicorn worker (`--workers 1`)** so AI models are never loaded multiple times in memory.

From the repository root (`CropAdvisor\`):

```powershell
voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1
```

Or from inside `voice\`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8001 --workers 1
```

### Stop the Server Cleanly

Press **`Ctrl+C`** in the terminal running Uvicorn. FastAPI's `lifespan` handler sends `{"cmd": "shutdown"}` to both persistent `.venv-indic` child workers (`indic_worker.py` and `neural_tts_worker.py`) and waits for clean exit. A Win32 Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) also ensures child workers terminate if the parent exits unexpectedly.

### Verify Readiness

Once Uvicorn prints `Uvicorn running on http://127.0.0.1:8001`, wait ~50–60 seconds for background worker warmup (`GET /health` returns `503 warming_up` until ready, then `200 ok`):

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8001/health" | ConvertTo-Json -Depth 6
```

Interactive OpenAPI docs:
- Swagger UI: `http://127.0.0.1:8001/docs`
- OpenAPI JSON: `http://127.0.0.1:8001/openapi.json`

---

## Configuration & Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `VOICE_HOST` | `127.0.0.1` | Bind host when running `python voice/app.py`. |
| `VOICE_PORT` | `8001` | Bind port when running `python voice/app.py`. |
| `VOICE_MAX_UPLOAD_MB` | `15` | Maximum uploaded audio file size (`POST /transcribe`) in MiB. |
| `VOICE_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173` | Comma-separated explicit frontend origins allowed for CORS (`*` is ignored). |
| `VOICE_WHISPER_THREADS` | `min(6, max(4, cpu_count // 2))` | CPU threads for Whisper Small (`ctranslate2`). |
| `VOICE_WORKER_STARTUP_TIMEOUT_S` | `120` | Startup/respawn timeout (seconds) for STT and Neural TTS workers. |
| `VOICE_INFERENCE_TIMEOUT_S` | `60` | Timeout (seconds) per FFmpeg conversion or STT inference request. |
| `FISH_API_KEY` | *(unset)* | Server-side Bearer key for Fish Audio `s3-pro-free` (never passed to offline subprocesses). |
| `FISH_VOICE_ID_EN` / `TA` / `KN` | *(unset)* | Optional Fish Audio `reference_id` per language. |
| `FISH_VOICE_ID_DEFAULT` | *(unset)* | Optional fallback Fish Audio `reference_id`. |
| `FISH_TTS_MAX_TEXT_CHARS` | `1000` | Maximum characters allowed per `POST /synthesize` request (`1`–`5000` clamp). |
| `FISH_TTS_TIMEOUT_S` | `15` | Per-attempt HTTP timeout (seconds) for Fish Audio requests. |
| `FISH_TTS_TOTAL_TIMEOUT_S` | `25` | Bounded total timeout (seconds) across retries for `POST /synthesize`. |
| `FISH_TTS_MAX_RETRIES` | `2` | Retries on pre-connect errors/`429`/`503` in `online` mode (0 retries in `auto` mode when offline MMS-TTS is ready). |
| `FISH_TTS_MAX_CONCURRENCY` | `2` | Maximum simultaneous outbound Fish Audio TTS requests. |
| `VOICE_TTS_MODE` | `auto` | Default `POST /synthesize` mode (`auto`, `online`, `offline`, or diagnostic `espeak`). |
| `NEURAL_TTS_CACHE_SIZE` | `2` | Maximum MMS-TTS models retained in the LRU cache (`1`–`3`). |
| `NEURAL_TTS_THREADS` | `min(6, max(4, cpu_count // 2))` | PyTorch CPU intra-op threads for MMS-TTS (`interop=1`). |
| `OFFLINE_TTS_TIMEOUT_S` | `30` | Combined timeout (seconds) for MMS-TTS inference + FFmpeg MP3 encoding. |
| `ESPEAK_NG_PATH` | *(auto-detected)* | Optional explicit path to `espeak-ng.exe` (diagnostic `mode="espeak"` only). |
| `ESPEAK_VOICE_EN` / `TA` / `KN` | `en` / `ta` / `kn` | Diagnostic eSpeak NG voice names. |
| `ESPEAK_SPEED` / `ESPEAK_PITCH` | *(default)* | Diagnostic eSpeak NG speed (`-s`) / pitch (`-p`). |
| `OFFLINE_TTS_MAX_CONCURRENCY` | `2` | Maximum simultaneous diagnostic eSpeak NG subprocesses. |

### CORS Configuration Details

Configured in [app.py](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/voice/app.py):
- `allow_origins`: Explicit origins from `VOICE_CORS_ORIGINS` (defaults to ports `3000` and `5173` on `localhost` and `127.0.0.1`; wildcard `*` is stripped).
- `allow_credentials`: `false`
- `allow_methods`: `["GET", "POST", "OPTIONS"]`
- `allow_headers`: `["*"]`
- `expose_headers`: `["Content-Disposition", "Cache-Control", "X-TTS-Engine", "X-TTS-Provider", "X-TTS-Model", "X-TTS-Mode", "X-TTS-Fallback-Used", "X-TTS-Fallback-Reason"]`

---

## API Integration Reference

### 1. `GET /health`

Reports runtime dependencies, local model caches, live STT worker status/RAM, and online/offline TTS readiness without triggering inference or downloads.

- **`200 OK` (`"status": "ok"`):** Runtime dependencies, STT models, and persistent workers are ready (startup complete).
- **`503 Service Unavailable` (`"status": "warming_up"`):** Workers are still initializing/restarting (first ~50–60s after launch).
- **`503 Service Unavailable` (`"status": "degraded"`):** A required runtime dependency, STT cached model, or STT worker failed.

> Note: Missing `FISH_API_KEY` or a crashed `neural_tts_worker` is reported inside `tts` without breaking STT `200 ok` health.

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

---

### 2. `POST /transcribe`

Transcribes uploaded audio (`multipart/form-data`) using Whisper Small (`en` + language detection) and IndicConformer (`ta`, `kn`). Single-request concurrency (`asyncio.Semaphore(1)`) prevents CPU/RAM overload.

#### Request (`multipart/form-data`)

| Field | Type | Required | Description |
| --- | --- | --- | --- |
| `file` | File | Yes | Audio file (`.wav`, `.mp3`, `.m4a`, `.mp4`, `.aac`, `.ogg`, `.oga`, `.opus`, `.flac`, `.webm`, `.amr`, `.3gp`). Max **15 MB**. |
| `language` | String (Form) | No | Confirmed language (`en`, `ta`, or `kn`). Omit or leave blank for automatic detection. |

#### Success Response (`200 OK`)

```json
{
  "status": "success",
  "language": "ta",
  "engine": "indic-conformer",
  "text": "என்ன்னுடைய தக்காளிச் செடியின் இலைகள் மஞ்சள் நிறமாக மாறுகின்றன நான் என்ன செய்ய வேண்டும்"
}
```

*(For English, `"language": "en"` and `"engine": "whisper-small"`.)*

#### Low-Confidence Language Confirmation (`200 OK`)

Returned when `language` is omitted and confidence `< 60%`, margin between top two supported languages `< 15%`, or top Whisper language is outside `["en", "ta", "kn"]`:

```json
{
  "status": "confirmation_required",
  "language": "kn",
  "confidence": 37.61,
  "margin": 4.39,
  "needs_confirmation": true
}
```

#### Error Responses (`POST /transcribe`)

| HTTP Status | Cause |
| --- | --- |
| `400 Bad Request` | Empty file (0 bytes) or unreadable/corrupted audio stream. |
| `413 Payload Too Large` | Upload exceeds `VOICE_MAX_UPLOAD_MB` (15 MB). |
| `415 Unsupported Media Type` | Disallowed file extension or non-audio MIME type. |
| `422 Unprocessable Entity` | Missing `file` or invalid `language` value (must be `en`, `ta`, or `kn`). |
| `500 Internal Server Error` | Unexpected pipeline failure or missing runtime file. |
| `503 Service Unavailable` | Worker unavailable/warming up, or a previously timed-out Whisper inference is still finishing (`InferenceBusyError`). |
| `504 Gateway Timeout` | FFmpeg conversion or STT inference exceeded `VOICE_INFERENCE_TIMEOUT_S`. |

---

### 3. `POST /synthesize`

Synthesizes advisory text into MP3 audio (`audio/mpeg`).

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
| `text` | String | Yes | Non-empty text (`1` to `FISH_TTS_MAX_TEXT_CHARS`, default `1000` chars). |
| `language` | String | Yes | Target language (`en`, `ta`, or `kn`). |
| `mode` | String | No | `"auto"` (default), `"online"`, `"offline"`, or diagnostic `"espeak"` (`"espeak-ng"`). |

#### Routing Behavior by `mode`

| Mode | Behavior | External Network Requests | Fallback on Error |
| --- | --- | --- | --- |
| `auto` *(default)* | Single fast Fish Audio `s3-pro-free` attempt; falls back to `mms-tts` on failure | Up to 1 if `FISH_API_KEY` set | Automatic to **`mms-tts`** (never `espeak-ng`) |
| `online` | Fish Audio `s3-pro-free` only (with bounded retries & `Retry-After`) | Yes | None (returns `fallback_required: true` JSON) |
| `offline` | Meta MMS-TTS (`facebook/mms-tts-{eng,tam,kan}`) + FFmpeg only | **Zero** | None |
| `espeak` / `espeak-ng` | Explicit diagnostic eSpeak NG + FFmpeg | **Zero** | None |

#### Success Response (`200 OK`)

- **Content-Type:** `audio/mpeg`
- **Headers (CORS-exposed):**
  - `Cache-Control: no-store`, `Pragma: no-cache`, `Content-Disposition: inline; filename="speech.mp3"`
  - `X-TTS-Engine`: `"fish-audio"`, `"mms-tts"`, or `"espeak-ng"`
  - `X-TTS-Provider`: `"fish-audio"`, `"mms-tts"`, or `"espeak-ng"`
  - `X-TTS-Model`: `"s3-pro-free"` (online) or `"facebook/mms-tts-eng|tam|kan"` (offline; omitted for `espeak-ng`)
  - `X-TTS-Mode`: `"online"`, `"offline"`, or `"diagnostic-offline"`
  - `X-TTS-Fallback-Used`: `"true"` or `"false"`
  - `X-TTS-Fallback-Reason`: Fish Audio failure reason (present only when `X-TTS-Fallback-Used: true`)

#### Error Responses (`POST /synthesize`)

1. **Client Validation Error (`422 Unprocessable Entity`, `fallback_required: false`):**

```json
{
  "detail": "Text must not be empty.",
  "error_code": "tts_validation_error",
  "fallback_required": false
}
```

2. **Online TTS Unavailable (`429` / `502` / `503` / `504`, `fallback_required: true`):**
   - Returned in `mode="online"`, or in `mode="auto"` when offline MMS-TTS is also unavailable (`"offline_tts_available": false`):

```json
{
  "detail": "Online TTS provider is unavailable; offline TTS fallback is required.",
  "error_code": "tts_offline_fallback_required",
  "fallback_required": true,
  "provider": "fish-audio",
  "model": "s3-pro-free",
  "reason": "network_unavailable",
  "offline_tts_available": false
}
```

Possible `reason` values: `missing_api_key`, `network_unavailable`, `timeout`, `rate_limited`, `auth_failed`, `billing_or_quota`, `provider_error`.

3. **Explicit Offline / Diagnostic Unavailable (`503` or `504`):**

```json
{
  "detail": "Offline neural TTS synthesis timed out.",
  "error_code": "tts_offline_unavailable",
  "fallback_required": true,
  "offline_tts_available": false,
  "reason": "offline_tts_timeout"
}
```

---

## Frontend JavaScript Integration Examples

The examples below assume the Voice API runs locally at `http://127.0.0.1:8001` and your frontend origin is listed in `VOICE_CORS_ORIGINS` (for example `http://localhost:5173`).

### 1. Microphone Recording & Audio Upload (`POST /transcribe`)

```javascript
const VOICE_API_BASE = "http://127.0.0.1:8001";

async function recordMicrophoneClip(durationMs = 5000) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
    ? "audio/webm;codecs=opus"
    : "audio/webm";
  const recorder = new MediaRecorder(stream, { mimeType });
  const chunks = [];

  recorder.ondataavailable = (event) => {
    if (event.data.size > 0) chunks.push(event.data);
  };

  return new Promise((resolve, reject) => {
    recorder.onerror = (err) => {
      stream.getTracks().forEach((t) => t.stop());
      reject(err);
    };
    recorder.onstop = () => {
      stream.getTracks().forEach((t) => t.stop());
      resolve(new Blob(chunks, { type: "audio/webm" }));
    };
    recorder.start();
    setTimeout(() => recorder.stop(), durationMs);
  });
}

async function transcribeWithConfirmation(audioBlob, confirmedLanguage = null, promptUserForLanguage) {
  const formData = new FormData();
  formData.append("file", audioBlob, "recording.webm");
  if (confirmedLanguage) {
    formData.append("language", confirmedLanguage); // "en" | "ta" | "kn"
  }

  const response = await fetch(`${VOICE_API_BASE}/transcribe`, {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: "Transcription failed" }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }

  const data = await response.json();

  if (data.status === "confirmation_required") {
    // Ask farmer to confirm suggested language (en, ta, or kn), then re-submit
    const chosenLanguage = await promptUserForLanguage(data.language, data.confidence);
    return transcribeWithConfirmation(audioBlob, chosenLanguage, promptUserForLanguage);
  }

  return data; // { status: "success", language: "en"|"ta"|"kn", engine: "...", text: "..." }
}
```

### 2. Synthesizing & Playing MP3 Advice (`POST /synthesize`)

```javascript
async function speakAdvice(text, language, mode = "auto") {
  const response = await fetch(`${VOICE_API_BASE}/synthesize`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, language, mode }),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: "Synthesis failed" }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }

  const engine = response.headers.get("X-TTS-Engine");
  const ttsMode = response.headers.get("X-TTS-Mode");
  const fallbackUsed = response.headers.get("X-TTS-Fallback-Used") === "true";

  const mp3Blob = await response.blob();
  const audioUrl = URL.createObjectURL(mp3Blob);
  const audio = new Audio(audioUrl);

  audio.addEventListener("ended", () => URL.revokeObjectURL(audioUrl), { once: true });
  audio.addEventListener("error", () => URL.revokeObjectURL(audioUrl), { once: true });
  await audio.play();

  return { engine, ttsMode, fallbackUsed };
}
```

---

## Agricultural AI Backend Integration Flow

The Voice AI service is a **stateless speech microservice** (no database, user accounts, or crop knowledge base). In the CropAdvisor architecture:

1. **Speech-to-Text (`frontend/` or `backend/` -> `voice/`):**
   - Audio captured from the farmer is sent to `POST /transcribe` on `http://127.0.0.1:8001/transcribe`.
   - If `"status": "confirmation_required"` is returned, the UI confirms `"en"`, `"ta"`, or `"kn"` and re-submits the audio with `language` set.
   - The final response yields `{ "text": "<farmer query>", "language": "en" | "ta" | "kn" }`.
2. **Agricultural Advisory Generation (`backend/`):**
   - Your backend's advisory pipeline receives the confirmed `text` and `language` code, generates the farming recommendation **in that same language** (`en`, `ta`, or `kn`), and returns the localized advisory text alongside `language`.
3. **Text-to-Speech (`backend/` or `frontend/` -> `voice/`):**
   - Pass `{ "text": "<advisory text>", "language": "en" | "ta" | "kn", "mode": "auto" }` to `POST /synthesize`.
   - Note: `POST /synthesize` enforces `FISH_TTS_MAX_TEXT_CHARS` (default `1000` characters). Keep spoken advisory responses concise or split multi-paragraph advice by sentence before calling `/synthesize`.
   - Receive `audio/mpeg` MP3 bytes (`Cache-Control: no-store`) and play the audio back to the farmer.

---

## Remote, LAN & Offline Deployment Boundaries

- **`127.0.0.1:8001` is loopback-only:** Binding `--host 127.0.0.1` restricts access strictly to processes on the same laptop/desktop. Mobile phones, tablets, or separate machines cannot reach `127.0.0.1:8001`.
- **LAN / remote testing (if needed later):** Requires binding an accessible interface/reverse proxy with TLS (browsers restrict `navigator.mediaDevices.getUserMedia` to HTTPS or `localhost`) and explicitly adding the frontend origin to `VOICE_CORS_ORIGINS`.
- **Laptop offline vs. standalone offline mobile:**
  - All offline STT (`Whisper Small`, `IndicConformer`) and offline TTS (`Meta MMS-TTS` + `FFmpeg`) verification in this repository was performed on **Windows x64 desktop/laptop hardware** (~3.88 GB resident RAM across 3 Python processes, `voice/.venv` + `voice/.venv-indic`).
  - **Standalone offline mobile execution is NOT implemented** and cannot be assumed from laptop tests.

---

## Windows Troubleshooting Guide

| Symptom | Root Cause | Resolution |
| --- | --- | --- |
| `regex` import error or Windows Application Control block in `.venv-indic` | Newer `regex` wheels can trigger Windows Application Control policy | Keep `regex==2025.11.3` pinned from `voice/requirements-indic.txt`. Do **not** disable Windows security protections. |
| PowerShell blocks `Activate.ps1` (`running scripts is disabled`) | Default Windows PowerShell ExecutionPolicy | Do not weaken system security policies; run `voice\.venv\Scripts\python.exe` and `voice\.venv-indic\Scripts\python.exe` directly. |
| `ffmpeg` missing or `ffmpeg_ready: false` in `/health` | FFmpeg not installed or current terminal predates `PATH` edit | Install FFmpeg, add its `bin` folder to `PATH`, and open a **new** PowerShell window; verify with `ffmpeg -version`. |
| `GET /health` returns `503 warming_up` right after start | Models take ~50–60s to load in parallel | Wait ~60s and poll `GET /health` until `"status": "ok"` (`200`). |
| `GET /health` returns `503 degraded` with `missing_files` | Models not pre-cached locally while `local_files_only=True` is enforced | Run the Step 4 model download commands while online. |
| Hugging Face warning about symlinks (`HF_HUB_DISABLE_SYMLINKS_WARNING`) | Windows without Developer Mode uses file copies instead of symlinks | Harmless (models cache normally). Optionally set `$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"`. |
| Garbled Tamil/Kannada characters with `curl.exe` in PowerShell | PowerShell passes inline UTF-8 quotes incorrectly to native `curl.exe` | Write JSON to a UTF-8 file in `$env:TEMP\` and pass `--data-binary "@$env:TEMP\payload.json"`. |
| `[Errno 10048]` port `8001` already in use | Previous Uvicorn server still running | Stop the existing terminal with `Ctrl+C` or inspect with `netstat -ano \| findstr :8001`. |
| `504` on long `mode="offline"` Kannada/Tamil text | Synthesis + FFmpeg exceeded `OFFLINE_TTS_TIMEOUT_S` (30s) | Shorten/split paragraphs under ~300–500 chars or increase `OFFLINE_TTS_TIMEOUT_S`. |

### PowerShell Quick Verification Snippets (Outputs Saved Outside Repo)

```powershell
# 1. Check health using Invoke-WebRequest -UseBasicParsing
(Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8001/health").Content

# 2. Test English offline synthesis (saved to $env:TEMP)
$bodyEn = '{"text":"Water your tomato plants early in the morning.","language":"en","mode":"offline"}'
Invoke-WebRequest -UseBasicParsing -Method POST -Uri "http://127.0.0.1:8001/synthesize" `
  -ContentType "application/json" -Body $bodyEn -OutFile "$env:TEMP\mms_en.mp3"

# 3. Test Tamil & Kannada offline synthesis via UTF-8 temp JSON + curl.exe (saved to $env:TEMP)
'{"text":"மாலை நேரத்தில் வேப்ப எண்ணெய் தெளிக்கவும்.","language":"ta","mode":"offline"}' | Set-Content -Encoding utf8 "$env:TEMP\req_ta.json"
curl.exe -D "$env:TEMP\headers_ta.txt" -X POST http://127.0.0.1:8001/synthesize `
  -H "Content-Type: application/json; charset=utf-8" --data-binary "@$env:TEMP\req_ta.json" `
  --output "$env:TEMP\mms_ta.mp3"

'{"text":"ಸಂಜೆ ವೇಳೆಯಲ್ಲಿ ಬೇವಿನ ಎಣ್ಣೆ ಸಿಂಪಡಿಸಿ.","language":"kn","mode":"offline"}' | Set-Content -Encoding utf8 "$env:TEMP\req_kn.json"
curl.exe -D "$env:TEMP\headers_kn.txt" -X POST http://127.0.0.1:8001/synthesize `
  -H "Content-Type: application/json; charset=utf-8" --data-binary "@$env:TEMP\req_kn.json" `
  --output "$env:TEMP\mms_kn.mp3"
```

---

## Licensing & Attribution

| Component | Attribution | License & Restrictions |
| --- | --- | --- |
| **Whisper Small (`faster-whisper`)** | OpenAI Whisper / SYSTRAN `faster-whisper` | `MIT` |
| **IndicConformer (`ai4bharat/indic-conformer-600m-multilingual`)** | AI4Bharat | Governed by the model's Hugging Face repository license/gating terms |
| **Meta MMS-TTS (`facebook/mms-tts-{eng,tam,kan}`)** | Meta AI Massively Multilingual Speech (MMS) | **`CC-BY-NC-4.0` (Non-Commercial Only)** — attribution required; **must be replaced before commercial deployment** |
| **Fish Audio (`s3-pro-free`)** | Fish Audio API | Free-tier terms & fair-use rate limits; no zero-data-retention or production SLA on free tier |
| **eSpeak NG (`1.52.0`, optional diagnostic)** | eSpeak NG Project | **`GPL-3.0-or-later`** — external CLI dependency only; do not bundle binaries into this repo without GPLv3 compliance |

---

## Git Hygiene Verification

Root [.gitignore](file:///c:/Users/GINITH%20A/OneDrive/Desktop/CropAdvisor/.gitignore) excludes virtual environments (`.venv/`, `.venv-indic/`), secret files (`.env`, `.env.*`), model weight files (`*.pt`, `*.pth`, `*.onnx`, `*.safetensors`), and sample voice test files (`/voice/*.m4a`, `/voice/*.wav`, `/voice/indic_*.txt`, `/voice/kannada_transcript.txt`).

Before committing any changes, verify only source, requirements, and documentation files are tracked:

```powershell
git status
git ls-files voice
```

Keep temporary `.mp3` outputs and test JSON payloads in `$env:TEMP` rather than inside the repository.

---

## Final Teammate Setup & Verification Checklist

- [ ] Windows 10/11 x64 with **Python 3.11** installed (`py -3.11 --version`) and **10–12 GB** free disk space / **8+ GB** RAM (16 GB recommended).
- [ ] **FFmpeg** installed on `PATH` with `libmp3lame` (`ffmpeg -version`).
- [ ] Created `voice\.venv` and installed `voice\requirements.txt` (`pip check` clean).
- [ ] Created `voice\.venv-indic` and installed `voice\requirements-indic.txt` (`pip check` clean, `regex==2025.11.3` verified).
- [ ] Cached `Systran/faster-whisper-small` locally.
- [ ] Authenticated with Hugging Face if prompted and cached `ai4bharat/indic-conformer-600m-multilingual`.
- [ ] Cached Safetensors + tokenizer files for `facebook/mms-tts-eng`, `facebook/mms-tts-tam`, and `facebook/mms-tts-kan`, and verified offline loading.
- [ ] Set `$env:FISH_API_KEY` in the server terminal (optional; omit to test automatic offline fallback) without saving it to Git.
- [ ] Started server with `--workers 1`: `voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1`.
- [ ] Confirmed `GET /health` returns HTTP `200` with `"status": "ok"`, `worker_status` ready, and `tts.offline.available: true`.
- [ ] Tested `POST /transcribe` (`en`, `ta`, `kn` + low-confidence confirmation flow) and `POST /synthesize` (`auto` and `offline` modes saving MP3s to `$env:TEMP`).
- [ ] Verified `git status` shows no untracked secrets, models, or audio files.
