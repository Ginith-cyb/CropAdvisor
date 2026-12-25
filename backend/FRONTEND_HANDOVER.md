# CropAdvisor — Frontend Integration Guide

## 1. Project architecture

CropAdvisor is a multilingual, voice-first agricultural advisory system.

Backend: Python, FastAPI, SQLite, Gemini, Open-Meteo and Google Authentication.

Supported languages:
- en: English
- ta: Tamil
- kn: Kannada

The backend accepts transcribed farmer questions and returns agricultural advice, follow-up questions, speech-ready text, weather information and report metadata.

Speech recording, speech-to-text, text-to-speech playback and frontend offline storage must be integrated with the relevant team members' components.

## 2. Local setup

Work from the CropAdvisor project root.

If the backend environment is not already installed:

    py -3.12 -m venv backend\.venv
    .\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

Create backend/.env from backend/.env.example if it does not exist.

Required local configuration:

    CROPADVISOR_ENV=development
    FRONTEND_ORIGIN=http://localhost:5173
    GEMINI_API_KEY=<private backend key>
    GOOGLE_CLIENT_ID=<Google web client ID>
    CROPADVISOR_COOKIE_SECURE=auto
    CROPADVISOR_COOKIE_SAMESITE=lax

Never commit backend/.env.

Start the backend:

    .\backend\.venv\Scripts\python.exe backend\run_server.py

Backend URL: http://localhost:8000
Frontend development URL: http://localhost:5173

Health endpoint: GET /health
Interactive API documentation: http://localhost:8000/docs
API specification: backend/openapi.json

Use localhost consistently in development rather than mixing localhost and 127.0.0.1 in browser URLs.

## 3. Frontend responsibilities

Implement:
- Agricultural opening animation and accessible interface.
- Google sign-in.
- New Chat, conversation list, rename and delete.
- Microphone recording and speech recognition integration.
- Language selection and detected-language confirmation.
- Agricultural advice and follow-up questions.
- Voice playback in the selected language.
- Farm location permission and manual selection.
- Weather display with timestamps and uncertainty.
- Offline knowledge synchronization.
- Report preview and English PDF download.
- Loading, retry, offline and error states.

Do not recreate Gemini classification, agricultural reasoning, session management or weather retrieval inside the frontend.

## 4. API communication

All protected API requests must include browser credentials.

Example JavaScript helper:

    const API = "http://localhost:8000";

    async function api(path, method = "GET", data) {
      const options = {
        method,
        credentials: "include"
      };

      if (data !== undefined) {
        options.headers = {
          "Content-Type": "application/json"
        };
        options.body = JSON.stringify(data);
      }

      const response = await fetch(API + path, options);

      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw Object.assign(
          new Error(error.detail || "Request failed"),
          { status: response.status }
        );
      }

      return response.json();
    }

Use a separate binary-download handler for PDF responses.

The frontend origin must match the configured FRONTEND_ORIGIN exactly.

## 5. Google authentication

Authentication routes:
- POST /auth/challenge
- POST /auth/google
- GET /auth/me
- POST /auth/logout
- POST /auth/logout-all

Login sequence:

1. Request POST /auth/challenge with credentials included.
2. Read the returned nonce.
3. Initialize Google Identity Services with the configured public Google Client ID and that nonce.
4. Receive the Google credential through Google's callback.
5. Send POST /auth/google with:

       {
         "credential": "<Google ID token>",
         "nonce": "<challenge nonce>"
       }

6. Call GET /auth/me to confirm the session.
7. Display the authenticated account.

The backend manages session cookies. Do not store Google ID tokens or session tokens in localStorage.

Obtain a fresh challenge after expiration or a consumed challenge. Challenges expire after five minutes.

A browser may hold up to eight pending login challenges. Repeated failed attempts can temporarily return HTTP 429. Respect any retry guidance and allow the pending challenges to expire before requesting more.

Login challenges are isolated by nonce, supporting multiple login tabs. Browser session state is shared between tabs.

Use the official Google sign-in interface. CropAdvisor must never collect the user's Google password.

The frontend needs the public Google Client ID, not the Gemini API key.

The /test-config endpoint belongs to the local authentication test harness only. It is not a normal production API endpoint.

## 6. Conversation endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /chats | List conversations |
| POST | /chats | Create conversation |
| GET | /chats/{conversation_id} | Conversation metadata |
| PATCH | /chats/{conversation_id} | Rename conversation |
| DELETE | /chats/{conversation_id} | Delete conversation |
| GET | /chats/{conversation_id}/messages | Stored advisory messages |
| GET | /chats/{conversation_id}/history | Complete conversation timeline |
| POST | /chats/{conversation_id}/messages | Submit farmer question |

Create a new conversation with:

    {}

Or provide a title:

    {"title": "My Farm"}

The backend generates an automatic title from the initial stored advisory question when the title remains New Chat.

Rename using:

    {"title": "Tomato cultivation"}

Chat list pagination:
- Default limit: 50.
- Maximum limit: 100.
- Response contains conversations and next_cursor.
- Send the returned cursor with the next request.
- Stop when next_cursor is null.
- Treat cursor values as opaque strings.

## 7. Submitting a farmer question

POST /chats/{conversation_id}/messages

Example:

    {
      "question": "My tomato leaves are turning yellow.",
      "language": "en",
      "request_id": "unique-request-id"
    }

Use crypto.randomUUID() or an equivalent unique identifier for each new logical question.

Question length: 1 to 6000 characters.
Request ID: 1 to 128 permitted characters (letters, digits, underscores and hyphens).
Language: en, ta or kn.

Request bodies use strict JSON validation and reject unknown fields. Send numeric coordinates as numbers and confirmed as a boolean, not as quoted strings.

An optional confirmed location may be supplied:

    {
      "question": "Will it rain tomorrow?",
      "language": "en",
      "request_id": "unique-weather-request",
      "location": {
        "latitude": 12.2958,
        "longitude": 76.6394,
        "confirmed": true
      }
    }

These coordinates are an example, not a default farmer location.

The backend handles classification, conversation context, knowledge retrieval, generation, safety validation and persistence.

Do not resend the full chat history with every question.

## 8. Response handling

Fields can vary by response type:

- status
- response_kind
- routing_status
- guidance_mode
- language
- request_id
- answer
- emergency_response
- safe_response
- speech_text
- weather_status
- weather
- weather_text
- message_id
- report_eligible
- messages_saved
- temporary_failure
- replayed

When an answer is present, it may contain:

- advice
- follow_up_question
- language
- intent
- guidance_mode
- sources

Typical guidance modes:
- knowledge_grounded: supported by retrieved agricultural records.
- general_ai_guidance: AI guidance without a matching local knowledge record.
- weather_grounded: uses validated weather data.
- offline_knowledge: uses limited local agricultural guidance.

Do not invent source references for general AI guidance.

Response kinds:
- generated: generated agricultural response.
- offline_knowledge: limited knowledge-based fallback.
- emergency_medical: prioritize the supplied emergency notice.
- safety_fallback: display the safe response, not rejected AI content.
- unavailable: inspect routing_status, weather_status and speech_text.

For clarification, display the supplied follow-up or notice.
For unrelated questions, display the agriculture-only redirection.
For missing location, open the farm-location confirmation interface.
For temporary failure, offer a controlled retry.

HTTP 200 alone does not mean that AI generation succeeded.

Use speech_text for voice playback when available. Otherwise use validated advice and follow_up_question from the appropriate response object.

Emergency responses use emergency_response.
Safety fallbacks use safe_response.
Both contain advice, follow_up_question and language.
Do not assume these response kinds contain an answer object.

Never automatically play speech again when replayed is true or status is already_completed, even if advice and follow_up_question are present.

Do not speak an English report instead of the selected-language advisory response.

## 9. Retry and history synchronization

If a request fails because of a network interruption, reuse the same request_id and exactly the same submitted payload when retrying that logical question.

Use a new request_id for a genuinely new question.

If the backend returns already_completed or a replayed response, reconcile it with existing UI messages without inserting duplicate messages or repeating voice playback automatically.

On HTTP 409, refresh the conversation and reconcile state before resubmission.

Preferred history restoration endpoint:

    GET /chats/{conversation_id}/history?limit=50

Response:
- entries
- next_cursor

Each history entry contains:
- entry_id: stable UI key.
- entry_type: message or memory.
- message_id or memory_id.
- role.
- content.
- language and intent (may be null).
- turn_kind.
- created_at.
- report_eligible.
- report_ready.

Some entries also contain answer and weather_snapshot.

Use entry_id rather than assuming message_id is available for all entries.

For historical weather snapshots, display the original date and historical label.

The legacy /messages endpoint returns messages and next_after. Use after=<next_after> to fetch subsequent pages.

## 10. Farm location and weather

Location endpoints:

- GET /locations/search?q=Mysuru&language=en
- GET /chats/{conversation_id}/location
- PATCH /chats/{conversation_id}/location
- DELETE /chats/{conversation_id}/location
- POST /weather

Request device location only with user permission.
Support manual location search and map-based selection.

Display candidate locations and require the farmer to confirm the correct farm location.

Save selected coordinates with:

    {
      "latitude": 12.2958,
      "longitude": 76.6394,
      "confirmed": true
    }

For a search candidate, include its returned selection_token to preserve the validated location label. Do not fabricate a selection token. If it expires, perform the search again.

Saved locations are scoped to the conversation.

Location search returns populated places in India. Valid manually confirmed global coordinates are accepted by the location and weather endpoints.

Location selection tokens expire after ten minutes. Request a fresh search result if the token expires.

The /weather endpoint accepts latitude, longitude and confirmed.

Weather display requirements:
- Display source, retrieval time, local timezone and relevant date.
- Distinguish historical model estimates from forecasts.
- Display recent and previous-week comparisons when available.
- Display future precipitation probabilities without guaranteeing rain.
- Maximum hourly precipitation probability is not whole-day rainfall probability.
- Modelled soil moisture is not an actual field measurement.
- Never show old weather as current.
- Stale cached data is for labelled display only, not fresh AI advice.

When weather is unavailable, show the backend notice instead of fabricated values.

## 11. Agricultural sources

Display source_name, source_url and review_status when supplied.

Source-checked knowledge is not necessarily expert-reviewed.

The frontend must not label a possible diagnosis as a confirmed disease.

Do not remove safety precautions to make the response shorter.

## 12. Offline support

GET /knowledge requires authentication and internet/backend connectivity for the initial download.

The exported knowledge bundle uses schema_version 2.

Bundle fields include:
- schema_version
- guidance_language
- alias_languages
- offline_guidance_languages
- entry_count
- omitted_entries
- review_notice
- entries
- bundle_version

The current bundle contains 18 entries covering eight crops, with English, Tamil and Kannada offline guidance.

Each entry includes crop_id, category, aliases, symptoms, possible causes, verified facts, recommended actions, precautions, symptom groups and source metadata.

Use entry.offline_guidance for localized offline guidance when available.

The bundle_version is SHA-256 of the canonical JSON bundle excluding bundle_version itself.

Canonical serialization uses:
- UTF-8 encoding.
- Recursively sorted object keys.
- Compact separators.
- Non-ASCII text preserved.
- No NaN values.

Treat bundle_version as a version/content integrity identifier, not proof of cryptographic authorship.

Cache the validated bundle and replace it only after successful synchronization.

Offline integration must:
- Match crop and symptom conservatively.
- Ask for clarification when ambiguous.
- Show source and review status.
- Explain that offline guidance has limited coverage.
- Use local speech playback only when supported.
- Avoid displaying unverified recommendations.

New Google login, arbitrary Gemini answers, fresh forecasts and new AI-generated reports require connectivity.

Previously downloaded reports may be usable offline.

Do not cache private authenticated API responses indiscriminately. Clear account-specific local data when switching users or logging out.

The offline bundle and backend fallback are implemented. Fully disconnected browser operation requires the frontend/offline member to complete local storage, app caching, local matching and device testing.

## 13. English PDF reports

A report can be requested only for a returned advisory message with report_eligible=true.

Use the assistant message_id, not conversation_id.

1. POST /reports/{message_id}
2. GET /reports/{message_id}
3. GET /reports/{message_id}/pdf

Check the report-generation status before attempting download.

The preview includes:
- message_id
- original_language
- report_language
- report
- weather
- sources
- created_at
- pdf_path

Reports are generated in English even if the conversation was in Tamil or Kannada.

Weather in a report is the stored advisory snapshot, not newly retrieved weather.

Show report generation/loading/error states.

PDF download:

    async function downloadReport(messageId) {
      const response = await fetch(
        API + "/reports/" + messageId + "/pdf",
        { credentials: "include" }
      );

      if (!response.ok) {
        throw new Error("Report download failed");
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "CropAdvisor_" + messageId + ".pdf";
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

## 14. Error handling

401: Restore authentication or request sign-in.
403: Check trusted origin and request permissions.
404: Resource missing or inaccessible.
409: Reload and reconcile conversation state.
413: Request exceeds permitted size.
422: Invalid request; correct the payload.
429: Slow down and respect retry limits.
503: Service temporarily unavailable; offer a bounded retry.

Do not show raw exceptions, credentials or internal prompts.

Prevent repeated button submissions while a request is pending.

## 15. Deployment requirements

Use HTTPS in production.

Recommended deployment: serve frontend and backend through the same public origin using a reverse proxy.

A separate unrelated frontend and backend domain must not be assumed to work with the configured SameSite cookie policy.

Set the production FRONTEND_ORIGIN and secure cookie configuration appropriately. Configure Google authorized JavaScript origins for the actual frontend URL.

Use the backend runner and configure only explicitly trusted reverse proxy IP addresses.

The current SQLite storage and workload/rate limits target a single backend worker. Provide persistent database storage and backups.

Do not introduce multiple workers or shared/network database storage without validating concurrency and distributed limits.

Never place the Gemini API key in the frontend bundle.

## 16. Integration acceptance checklist

- Google login and logout work in the actual frontend.
- One account cannot read another account's conversations or reports.
- New Chat creates an independent conversation.
- English, Tamil and Kannada speech input and playback work.
- Follow-up questions retain the correct crop context.
- Unseen agricultural questions receive guarded AI guidance.
- Unrelated questions are redirected.
- Confirmed farm location is used for weather.
- Weather outage shows a safe notice.
- Cached offline guidance is clearly labelled and limited.
- Report generation and English PDF download work.
- Retry does not duplicate messages.
- Browser refresh restores conversation history.
- Mobile location permissions and microphone permissions work.
- Production cookie configuration and deployment are verified.

## 17. Verification status

62/62 offline regression test files passed.
6/6 live novel-question tests passed.
Live multilingual AI, weather, PDF and Google login tests completed successfully.
Dependency consistency check passed.

These results establish a tested backend integration baseline, not a guarantee of complete scientific accuracy, production-scale performance or fully integrated frontend/voice/offline operation.
