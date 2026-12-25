# CropAdvisor

## Smart Farming. Smarter Decisions.

CropAdvisor is a voice-first, multilingual agricultural guidance web application designed for farmers in rural and low-connectivity regions.

It combines online AI-assisted agricultural guidance, weather information, English PDF reports and limited offline agricultural knowledge.

## Key Features

### Online Mode

- Google authentication.
- AI-assisted agricultural guidance using Gemini.
- Voice input and automatic language detection.
- English, Tamil and Kannada responses.
- Multilingual text-to-speech playback.
- Saved agricultural conversations.
- Farm location and weather forecasts using Open-Meteo.
- Weather-aware agricultural guidance.
- Downloadable English PDF reports.

### Offline Mode

- 18 source-checked agricultural knowledge records across 8 crops.
- 54 localized topic responses in English, Tamil and Kannada.
- Text and voice-based queries for supported crop and symptom combinations.
- Browseable agricultural topics.
- Locally cached speech recognition and speech synthesis models.
- Production service worker caching for the application interface.
- Multilingual emergency referral messages for suspected pesticide exposure.
- Offline access without Google authentication.

## Technology Stack

| Component | Technology |
| --- | --- |
| Frontend | React, Vite |
| Backend | Python, FastAPI, Uvicorn |
| Online AI | Gemini |
| English Speech Recognition | Faster-Whisper Small |
| Tamil and Kannada Speech Recognition | IndicConformer |
| Offline Text-to-Speech | Meta MMS-TTS |
| Online Text-to-Speech | Optional Fish Audio integration |
| Weather | Open-Meteo |
| Database | SQLite |
| Authentication | Google Identity Services |
| PDF Generation | ReportLab |
| Offline Knowledge | Versioned JSON knowledge bundle |
| Offline Application Cache | Service Worker and Cache Storage |

## Project Structure

```text
CropAdvisor/
  backend/       Authentication, AI, weather, reports and database
  frontend/      React UI and production offline caching
  offline/       Agricultural knowledge and offline matching
  shared/        Shared project resources
  voice/         Speech recognition and speech synthesis
  tests/         Project tests
  start-cropadvisor.ps1
  README.md
```

## Local Quick Start

For Windows computers where dependencies, environment files and voice model caches are already configured:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\start-cropadvisor.ps1
```

The launcher verifies local configuration, builds the production frontend when needed, starts the required services, checks service readiness and opens the application.

It avoids starting duplicate services on occupied ports.

### Local Service Addresses

| Service | Address |
| --- | --- |
| CropAdvisor | http://localhost:5173/ |
| Backend health | http://127.0.0.1:8000/health |
| Voice AI health | http://127.0.0.1:8001/health |
| Voice API documentation | http://127.0.0.1:8001/docs |

Voice models may take a minute or longer to initialize on a cold start. Temporary HTTP 503 responses during warm-up are expected; wait for the health endpoint to return HTTP 200.

To stop the application, press Ctrl+C in each running service window.

## First-Time Setup

Required software:

- Git.
- Python 3.12 for the backend.
- Python 3.11 for the voice environments.
- Node.js and npm.
- FFmpeg.

Run the following commands from the repository root.

### Backend Dependencies

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### Frontend Dependencies

```powershell
npm.cmd --prefix frontend ci
```

### Environment Configuration

Create local environment files from the provided examples:

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env.local
```

Only create these files if they do not already exist.

Configure the required Gemini API key and Google OAuth client ID in the backend environment file. Configure the corresponding Google client ID in the frontend environment file.

Ensure Google OAuth allows the local frontend origin:

```text
http://localhost:5173
```

Follow the configuration names in the provided environment examples.

Never commit actual API keys, local environment files, session data or private user information.

### Voice AI Setup

Follow the setup instructions in [voice/README.md](voice/README.md).

The voice service requires:

- Separate Python environments for Whisper and IndicConformer.
- Locally cached speech recognition models.
- Cached English, Tamil and Kannada MMS-TTS models.
- FFmpeg.

Complete the documented model downloads while connected to the internet before using the offline startup configuration.

The startup script does not automatically download models or install dependencies.

## Manual Service Startup

If automated startup is not required, use separate PowerShell terminals.

### Backend

```powershell
.\backend\.venv\Scripts\python.exe backend\run_server.py
```

### Voice AI

```powershell
$env:VOICE_WORKER_STARTUP_TIMEOUT_S = "300"
$env:OFFLINE_TTS_TIMEOUT_S = "120"
$env:HF_HUB_OFFLINE = "1"
$env:TRANSFORMERS_OFFLINE = "1"

.\voice\.venv\Scripts\python.exe -m uvicorn voice.app:app --host 127.0.0.1 --port 8001 --workers 1
```

### Production Frontend

```powershell
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend run preview -- --strictPort
```

## Offline Operation

Open the production application while connected to its local frontend server at least once, and allow the service worker to finish installing the production asset cache.

After successful caching, the application interface can reopen even when the frontend server and internet connection are unavailable.

The local Voice AI server must remain available for speech recognition and speech synthesis.

Offline agricultural matching relies on supported crops and symptom vocabulary. Unrecognized, ambiguous or restricted requests may return a limited-guidance notice.

Live weather, Google sign-in, Gemini responses and new PDF reports require online connectivity and the relevant services.

The local setup has been tested on Windows. It does not automatically provide standalone offline voice processing on a separate smartphone.

## Safety and Limitations

- CropAdvisor provides agricultural observation guidance, not confirmed diagnoses.
- Offline knowledge is limited to its stored records.
- Agricultural sources have been checked, but expert review remains pending where indicated.
- Unsupported pesticide dosage and chemical treatment requests are restricted.
- Emergency routing uses static medical referral notices, not medical diagnosis or treatment.
- Tamil and Kannada emergency wording requires qualified human review before public deployment.
- Weather forecasts are uncertain and should not be interpreted as guarantees.
- Browser responsive layouts have been tested, but real-device network deployment requires additional verification.

This project is a hackathon prototype and is not a substitute for qualified agricultural or medical professionals.

## Automated Testing

### Backend Regression Tests

```powershell
.\backend\.venv\Scripts\python.exe backend\run_offline_tests.py
```

### Voice AI Tests

```powershell
.\voice\.venv\Scripts\python.exe -m unittest voice/test_tts_service.py
```

### Frontend, Offline and PWA Tests

```powershell
npm.cmd --prefix frontend run build
node --test frontend/tests/pwa_sw.test.mjs frontend/tests/offline_localization.test.mjs frontend/tests/tts.test.mjs offline/test_offline_engine.mjs
```

## Demonstration

The integrated local application runs at:

http://localhost:5173/

An earlier hosted frontend demonstration is available at the previously recorded URL:

https://crop-advisor-jqyt.vercel.app

The hosted URL has not been verified as running the current integrated backend and Voice AI services. Use the local setup for the complete project demonstration.

## Mission

To improve access to agricultural information through multilingual voice interaction, weather intelligence and offline-capable farming guidance.

**CropAdvisor - Smart Farming. Smarter Decisions.**