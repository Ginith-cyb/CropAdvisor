# CropAdvisor Backend Comprehensive Audit Report

- **Branch Audited:** `ai-backend`
- **Audit Scope:** Entire `backend/` directory (all 27 runtime Python modules, `system_prompt.txt`, `knowledge/*.json`, `requirements.txt`, `.env.example`, `.gitignore`, `data/cropadvisor.db` schema, 38 `test_*.py` scripts, and 11 live `benchmark_*.py` / `run_auth_test.py` scripts + `benchmarks/*.json`)
- **Audit Date:** 2026-12-18
- **Status:** Audit complete. No production or test implementation files were modified.

---

## 1. Executive Summary

The CropAdvisor backend has a strong security-minded foundation: strict Pydantic request schemas, server-side Google OAuth nonce/cookie binding, SHA-256 hashed session tokens, `HttpOnly` cookies, SQLite foreign keys with atomic `BEGIN IMMEDIATE` turn persistence, prompt/data separation via `systemInstruction` vs JSON `contents`, strict JSON model output parsing (`strict_object`), and clean ReportLab PDF rendering.

**However, the backend is NOT yet independently functional or ready for frontend handover.** Several critical architectural gaps, integration defects, and test-suite blind spots prevent normal end-to-end agricultural usage:

1. **RAG Gating Blocks Most Valid Agricultural Questions (`CRITICAL`):** Because `backend/knowledge/` contains only **3 records** (`brinjal_yield_001`, `brinjal_pest_001`, `tomato_symptom_001`), and `answer_generator.py` skips generation whenever `prepared["status"] != "matched"`, **every question about other crops (rice, chilli, ragi, cotton, etc.) and every question for `fertilizer`, `irrigation`, `crop_recommendation`, `crop_disease`, or `general_agriculture` (even for brinjal/tomato) returns `no_knowledge`**, which `advisory_api.py` then mislabels as `"Please tell me which crop is affected and what symptoms you see."`
2. **Symptom Matcher & Negation Gate Reject Valid Pest Queries (`HIGH`):** `relevant_retriever.py` only has hardcoded `SYMPTOM_GROUPS` for 3 phrases on `brinjal_pest_001` (not even matching its own `"wilting tender shoots"` symptom), and `symptom_ranker.py` blocks any query containing `"not"`/`"no"` anywhere (e.g., `"I did not spray yet"`).
3. **Poisoning / Chemical Exposure Emergencies Have No Safe Routing (`CRITICAL`):** `system_prompt.txt` instructs prioritizing medical help for poisoning, but `intent_classifier.py` has no emergency/medical intent; poisoning prompts risk getting rejected as `unrelated` or `clarification_required` (`"which crop is affected"`).
4. **Cross-Site Cookie (`SameSite=Lax`) & Local HTTP Cookie (`secure_cookies=True`) Break Frontend Integration (`HIGH`):** A Vercel-hosted frontend (`https://crop-advisor-jqyt.vercel.app` in `README.md`) calling a separate backend domain cannot send `SameSite=Lax` cookies on cross-site `fetch()` requests, and `app = create_app()` defaults `secure_cookies=True`, breaking non-HTTPS local HTTP origins other than `localhost`.
5. **`.env` Never Loaded & Hardcoded Import-Time App (`HIGH`):** `python-dotenv` is listed in `requirements.txt` and `.env.example` instructs copying to `.env`, yet `load_dotenv()` is never called anywhere.
6. **Multi-Turn Memory Drops Non-Success Turns & Weather Numeric Ban Rejects Valid Advice (`HIGH`):** Clarification, `no_knowledge`, `safety_fallback`, and unconfirmed-weather turns save `0` messages, erasing context for follow-ups. Separately, `answer_generator.py:133` rejects *any* digit (`0-9`) in weather-aware answers (even `"2 inches of soil"` or `"3 days"`), triggering `safe_fallback`.
7. **Broken / Silent-Fail Tests (`HIGH`):** `test_database.py` fails (`AssertionError`, 3 expected tables vs 5 actual), `test_classifier_reliability.py` passes **0/8** tests yet exits with code **0**, and `test_batch3.py` mocks the entire chat pipeline, masking end-to-end integration bugs.

---

## 2. Offline Test Suite Execution & Live External Service Classification

### 2.1 Scripts Requiring Live External Services (NOT Executed)

The following scripts in `backend/` make unmocked calls to external APIs (`generativelanguage.googleapis.com`, `api.open-meteo.com`, Google OAuth) or require live credentials and were **not** executed during this offline audit:

| Script | External Service(s) Required |
|---|---|
| `benchmark_classifier.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_contextual_classifier.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_end_to_end.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_english_reports.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_languages.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_live_multiturn.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_optimized_rag.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_rag.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_scenarios.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `benchmark_weather.py` | Live Gemini API (`GEMINI_API_KEY`) |
| `run_auth_test.py` | Live local server + Google Sign-In (`GOOGLE_CLIENT_ID`) |

### 2.2 Offline Regression Test Results (Executed via `backend\.venv\Scripts\python.exe`)

All 38 `test_*.py` scripts use mocks (`unittest.mock`) or local SQLite/ReportLab/FastAPI `TestClient` without external network calls. Execution results:

| Result | Count | Details |
|---|---:|---|
| **Passed cleanly** | 36 | `test_auth_api.py` (10/10), `test_automatic_titles.py` (9/9), `test_batch2.py` (16/16), `test_batch3.py` (12/12), `test_batch4.py` (13/13), `test_chat_repository.py` (6/6), `test_chat_safety.py` (7/7), `test_chat_service.py` (7/7), `test_contextual_question.py` (9/9), `test_conversation_context.py` (8/8), `test_conversation_management.py` (9/9), `test_database_concurrency.py` (7/7), `test_gemini_client.py` (13/13), `test_google_auth.py` (13/13), `test_login_security.py` (13/13), `test_memory_rag.py` (9/9), `test_message_storage.py` (9/9), `test_pdf_integration.py` (11/11), `test_pdf_pagination.py` (pass), `test_pdf_renderer.py` (3/3), `test_question_pipeline.py` (8/8), `test_report_context.py` (10/10), `test_report_reliability.py` (7/7), `test_report_schema.py` (10/10), `test_report_security.py` (10/10), `test_response_integration.py` (9/9), `test_response_validator.py` (17/17), `test_safe_fallback.py` (5/5), `test_safety_integration.py` (5/5), `test_safety_validator.py` (14/14), `test_session_database.py` (7/7), `test_session_lifecycle.py` (11/11), `test_session_tokens.py` (11/11), `test_weather_advisory.py` (8/8), `test_weather_gateway.py` (9/9), `test_weather_service.py` (17/17). |
| **Failed (non-zero exit)** | 1 | `test_database.py` — `AssertionError` at line 31 (`['advisory_context', 'chat_turn_receipts', 'conversations', 'messages', 'users'] != ['conversations', 'messages', 'users']`). |
| **Failed silently (exit code 0, 0/8 passed)** | 1 | `test_classifier_reliability.py` — **0/8 passed** (`Request attempts: 0` on all 8 cases because `GEMINI_API_KEY` is unset and no `assert passed == len(tests)` exists). |

Additionally, module self-tests `relevant_retriever.py` (`8/8`) and `symptom_ranker.py` (`8/8`) passed. Note that `test_pdf_pagination.py`, `test_pdf_renderer.py`, and `test_report_context.py` write files into `backend/benchmarks/sample_reports/` instead of temporary directories.

---

## 3. Audit Assessment Across All 16 Areas

1. **Architecture and code quality:** Modular separation across repositories/services/validators is clean, but schema initialization is split across 4 modules (`database.py`, `report_repository.py`, `session_repository.py`, `auth_login.py`), `load_dotenv()` is never called despite `python-dotenv` in `requirements.txt`, `app = create_app()` executes at import time with `secure_cookies=True`, title truncation differs between `chat_service.py` (`"..."`) and `chat_repository.py` (`"…"`), `contextual_question.py:33-36` builds an unused `classifier_input` payload, and `weather_service.fetch_weather`, `google_auth.authenticate_google_user`, and `chat_repository.add_message` are dead code relative to HTTP routes.
2. **Gemini reasoning and response generation:** `answer_generator.py` hard-skips Gemini whenever RAG returns `no_knowledge`, `ambiguous`, or `clarification_required`. When weather facts are present, `answer_generator.py:133` rejects any response containing any digit (`0-9`). In `gemini_client.py`, `MODEL = "gemini-3.5-flash-lite"` has no env override, every call uses `"Connection": "close"` (no pooling), and `429`/`500` are never retried.
3. **Agricultural knowledge coverage and retrieval accuracy:** `backend/knowledge/` has only 3 records (`brinjal_yield_001`, `brinjal_pest_001`, `tomato_symptom_001`). `relevant_retriever.py` only defines `SYMPTOM_GROUPS` for 3 English/Tamil/Kannada phrases on `brinjal_pest_001`, missing `"wilting tender shoots"` from its own JSON record, failing on plurals/inflections (`"hole"` vs `"holes"`), and rejecting queries containing negation words (`"not"`/`"no"`).
4. **English, Tamil and Kannada response quality:** `response_validator.py:48` allows Latin words inside Tamil/Kannada, which supports technical terms like `NPK`, but cannot catch Tanglish/Kanglish responses with up to 49% English sentences. `intent_classifier.py` sets `maxOutputTokens=512` without disabling thinking tokens and does not receive `selected_language`, while `benchmarks/` shows Tamil/Kannada classifier/report timeouts (`ReadTimeout` at 60.4s in `intent_classifier_benchmark.json`, 21.6s in `english_report_benchmark.json`, and HTTP errors in `cropadvisor_kannada_retry.json`). `weather_advisory.py` injects ISO dates (`YYYY-MM-DD`) and English `"Open-Meteo"` into Tamil/Kannada TTS strings.
5. **Conversation memory and contextual understanding:** Non-success turns (`clarification_required`, `no_knowledge`, `unrelated`, `safety_fallback`, unconfirmed weather) save `0` messages (`chat_service.py:209`), breaking multi-turn follow-up state. `conversation_context.py` omits `created_at` (so old weather text stored in assistant `content` has no age marker) and `break`s on `used_chars + size > max_chars`, potentially returning an orphaned assistant message without its user question.
6. **Intent classification and domain restrictions:** `intent_classifier.py` defines 10 intents, 7 of which have zero knowledge-base records and therefore always fail to generate answers. There is no medical/poisoning emergency intent despite `system_prompt.txt:84-85`.
7. **Agricultural recommendation safety:** `safety_validator.py` blocks ASCII/Unicode digits + metric units, English spelled numbers + units, and `x:y` ratios, **but misses Tamil/Kannada spelled-out quantities, Unicode vulgar fractions (`½`, `¼`), rural/imperial units (`acre`, `bag`, `spoon`, `tank`, `capful`), and banned/toxic pesticide active ingredients without numbers** (e.g. `"Spray monocrotophos"`). Conversely, `answer_generator.py:133` and `report_service.py:28` over-block harmless numbers (`"2 inches"`, `"50% of leaves"`).
8. **Weather accuracy, forecasting and location handling:** `weather_service.py` and `weather_gateway.py` validate units, UTC offsets, non-stale timestamps, monotonic hourly sequences, and zero-value preservation well. However, `WeatherGateway.get()` always hits live Open-Meteo before checking its cache, `weather_facts()` rejects even 1-minute-old cached weather for AI use, `search_locations` restricts `countryCode='IN'` and `PPL*` while `POST /weather` accepts global coordinates, and `report_weather()` strips location names down to `"Confirmed farm location"`.
9. **Prompt injection resistance:** Separation between `systemInstruction` and JSON-encoded `contents`, `strict_object`, and `ensure_no_key` provide solid baseline protection. Gaps remain: `ensure_no_key` only checks `GEMINI_API_KEY` (not `GOOGLE_CLIENT_ID` or system prompt leaks), and `question_pipeline.py` trusts `intent_classifier`'s rewritten `resolved_question` without sanity checks against crop/topic hijacking.
10. **Authentication, authorization and privacy:** Challenge-nonce binding, SHA-256 token hashing, `HttpOnly`, and user ownership SQL checks are strong. Gaps: `SameSite=Lax` breaks cross-site SPA (`vercel.app` -> separate API domain), `secure_cookies=True` default breaks non-localhost HTTP dev, `X-CSRF-Token` is in CORS `allow_headers` with no server-side CSRF check, `cleanup_sessions` only runs at startup, and `get_or_create_user` retains stale email when `email_verified=False`.
11. **Database consistency and concurrent requests:** `database.py` uses `DELETE` journal mode (not `WAL`), opens a new connection per query (4–5 per turn), and `BEGIN IMMEDIATE` blocks concurrent readers. `advisory_api.py` does not catch `sqlite3.OperationalError` (500 on lock timeout). `initialize_database()` does not create `reports`, `sessions`, or `login_challenges`. `chat_turn_guard.replay()` returns `already_completed` without `answer` or `speech_text`, breaking network-drop recovery.
12. **Dynamic English PDF report generation:** ReportLab layout, XML escaping, and ownership isolation work cleanly, **but** `validate_latin_script` causes HTTP 503 if even one Tamil/Kannada crop name remains untranslated, `validate_report_content` blocks percentages in problem descriptions (`"50% of leaves"`), `pdf_renderer.py` prints download-time `datetime.now()` instead of persisted `created_at`, and `weather_lines` prints `"Location: Confirmed farm location"`.
13. **API completeness and frontend compatibility:** Core auth, chat CRUD, weather/geocoding, and PDF endpoints exist, **but** `GET /chats/{id}/messages` omits structured `advice`/`follow_up_question`/`sources`/`weather`, `POST /chats/{id}/messages` returns 4 distinct shapes on HTTP 200 (and omits `answer`/`speech_text` on replay), and there are no endpoints for `GET /chats/{id}`, `GET /reports/{message_id}` JSON preview, or offline knowledge/sync export (`GET /knowledge`).
14. **Error handling, retry logic and offline fallback readiness:** `gemini_client.py` allows only 1 retry, skips `429`/`500`, uses `"Connection": "close"`, and has no circuit breaker. Open-Meteo `httpx.get` has 0 retries. Offline fallback returns only a static string rather than serving matched local `knowledge/*.json` records when Gemini is down.
15. **Dependency security, performance and resource consumption:** `RateLimits` (`security_middleware.py`) performs `O(N)` dictionary scans under a lock, trusts raw `scope['client']` (breaking behind reverse proxies), and suffers a **DoS vulnerability** when `len(buckets) >= 4096` (rejecting all new users with 429). Sync FastAPI routes hold AnyIO's 40-thread pool for up to ~62s per slow chat turn. `google_auth.py` creates a fresh `requests.Request()` per login without JWK cert caching.
16. **Existing test coverage and missing test scenarios:** 36/38 offline scripts pass, 1 fails (`test_database.py`), 1 fails silently (`test_classifier_reliability.py` 0/8, exit 0), tests use inconsistent mocking (`answer_generator.httpx.post` relying on global `httpx` module reference), `test_batch3.py` mocks out the entire AI/retrieval pipeline hiding real integration failures, and there is no unified `pytest`/`unittest` runner.

---

## 4. Discovered Issues (Bugs, Security & Reliability Defects)

### Issue AUD-001 — `no_knowledge` / Uncovered Intents Skip AI Generation & Return Misleading Clarification Notice
- **Severity:** Critical
- **Affected Files & Lines:**
  - `backend/knowledge/` (`brinjal.json`, `brinjal_pest.json`, `tomato_symptoms.json` — only 3 records total)
  - `backend/relevant_retriever.py:40-44`
  - `backend/question_pipeline.py:64-76`
  - `backend/answer_generator.py:26-30`
  - `backend/advisory_api.py:49-52, 145-149`
- **Evidence:** `knowledge_retriever.retrieve()` only returns records whose `crop_id` matches `brinjal` or `tomato` and whose `category == intent`. All 7 other intents (`fertilizer`, `irrigation`, `crop_recommendation`, `crop_disease`, `general_agriculture`, etc.) and all other crops return `[]`, causing `relevant_retriever.retrieve_relevant()` to return `status="no_knowledge"`. `answer_generator.generate_answer()` immediately aborts (`if prepared["status"] != "matched": return {"status": "generation_skipped", ...}`), and `advisory_api.py:147-149` maps `no_knowledge` to `clarification_required`, replying `"Please tell me which crop is affected and what symptoms you see."`
- **Reproduction Steps:**
  1. Send `POST /chats/{id}/messages` with `{"question": "My paddy leaves are yellow", "language": "en", "request_id": "r1"}` (or `"Can I grow ragi in Karnataka?"` or `"Should I apply fertilizer to my tomato?"`).
  2. `classify()` returns `crop_symptom` / `crop_recommendation` / `fertilizer`.
  3. `retrieve_relevant()` returns `{"status": "no_knowledge", "records": []}`.
  4. `generate_answer()` skips Gemini; HTTP response returns `status="generation_skipped"`, `speech_text="Please tell me which crop is affected and what symptoms you see."`, `messages_saved=0`.
- **Proposed Permanent Solution:**
  1. Expand `backend/knowledge/` across major regional crops and all 9 agricultural intents.
  2. Decouple *missing local KB entry* (`no_knowledge`) from *unclear user question* (`clarification_required`): allow `answer_generator.py` to generate conservative, uncertainty-marked general agricultural guidance (explicitly stating `sources: []` / unverified local reference) when `status == "no_knowledge"` and `needs_clarification == False`, rather than returning a broken `"which crop"` notice.
  3. Give `no_knowledge` its own distinct user notice if generation is unavailable.
- **Required Regression Tests:** End-to-end API/service tests (with mocked `gemini_client.httpx.post` only) for `no_knowledge` crops (`rice`, `chilli`, `ragi`) and intents (`fertilizer`, `irrigation`, `crop_recommendation`, `crop_disease`) verifying Gemini is called with `agricultural_reference: "[]"` (or conservative prompt mode) and valid advice is returned and saved.

---

### Issue AUD-002 — Pesticide Poisoning / Chemical Exposure Emergencies Lack Safe Routing
- **Severity:** Critical
- **Affected Files & Lines:**
  - `backend/system_prompt.txt:84-85`
  - `backend/intent_classifier.py:11-22, 33-49`
  - `backend/question_pipeline.py:44-64`
  - `backend/advisory_api.py:44-57`
- **Evidence:** `system_prompt.txt:84-85` requires prioritizing immediate professional medical assistance for suspected pesticide poisoning, yet `intent_classifier.INTENTS` has no emergency/medical intent (`"chemical_emergency"` / `"poisoning"`). A farmer reporting pesticide ingestion or eye/skin exposure is routed to `unrelated` (`"Please ask about your crop or field"`) or `pest_control` -> `no_knowledge` (`"Please tell me which crop is affected"`).
- **Reproduction Steps:** Submit `"My worker accidentally swallowed pesticide in the field, what should I do?"` -> classified as `unrelated` or `pest_control` -> never reaches `answer_generator` (`system_prompt.txt:84-85` is never executed!).
- **Proposed Permanent Solution:** Add a deterministic high-priority safety keyword pre-screen AND a dedicated `chemical_exposure_emergency` intent in `intent_classifier.py` that bypasses `relevant_retriever` and returns immediate localized (EN/TA/KN) static emergency medical guidance (seek immediate hospital/poison-control help, do not induce vomiting unless directed by a doctor) without waiting on RAG.
- **Required Regression Tests:** Multilingual (`en`, `ta`, `kn`) unit and API tests verifying poisoning/exposure inputs return immediate medical-assistance guidance and never return `unrelated` or `"which crop is affected"`.

---

### Issue AUD-003 — `SameSite=Lax` Cookies Fail Cross-Site Frontend Requests (`vercel.app` -> Backend Domain)
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/app.py:106` (`clear_cookie`)
  - `backend/auth_login.py:93, 225, 233` (`CHALLENGE_COOKIE` and `COOKIE_NAME`)
  - `backend/app.py:69` (`allow_headers=["Content-Type", "X-CSRF-Token"]`)
  - `README.md:8` (`https://crop-advisor-jqyt.vercel.app`)
- **Evidence:** Both `cropadvisor_login` and `cropadvisor_session` are set with `samesite="lax"`. Modern browsers withhold `SameSite=Lax` cookies on cross-site `fetch(..., {credentials: "include"})` calls (e.g., `crop-advisor-jqyt.vercel.app` calling an API on `onrender.com` / `railway.app` / `fly.dev`). Additionally, `app.py:69` advertises `X-CSRF-Token` in CORS, but no CSRF token mechanism exists.
- **Reproduction Steps:** Host frontend on `https://frontend.example` and backend on `https://api.other.example`; perform `POST /auth/challenge` followed by `POST /auth/google` with `credentials: "include"`. Browser omits `cropadvisor_login` cookie on `/auth/google`, causing HTTP 401 `"Invalid login challenge"`.
- **Proposed Permanent Solution:** Support configurable cookie `samesite` mode via environment (e.g., `lax` when frontend/backend share a site or reverse-proxy `/api`, `none` with `secure=True` for cross-site HTTPS deployment) paired with an explicit double-submit / HMAC-bound `X-CSRF-Token` check on state-changing routes alongside `Origin` validation.
- **Required Regression Tests:** CORS + cookie attribute tests for both same-site and cross-site production configurations, plus CSRF header enforcement tests.

---

### Issue AUD-004 — `secure_cookies=True` Default at Import Time Breaks Non-Localhost HTTP Development & `.env` Is Never Loaded
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/app.py:29, 181`
  - `backend/requirements.txt:23` (`python-dotenv==1.2.4`)
  - `backend/.env.example:1-6`
- **Evidence:** `python-dotenv` is installed in `requirements.txt` and `.env.example` documents copying to `.env`, yet `load_dotenv()` is never imported or called in `app.py` or any module. Furthermore, `app = create_app()` runs at module import time with `secure_cookies=True` regardless of `CROPADVISOR_ENV=development` or `FRONTEND_ORIGIN=http://...`.
- **Reproduction Steps:** Copy `.env.example` to `.env`, fill `GEMINI_API_KEY`, run `uvicorn app:app --reload` from `backend/`. `os.environ.get("GEMINI_API_KEY")` remains empty, and `Set-Cookie` includes `Secure` over plain HTTP (rejected on `http://127.0.0.1` / LAN IPs / some WebViews).
- **Proposed Permanent Solution:** Call `load_dotenv()` inside an explicit configuration loader before `create_app()` (or inside `create_app()`), derive `secure_cookies` from `CROPADVISOR_ENV == "production"` (or explicit `COOKIE_SECURE` env flag) when not explicitly passed, and avoid building `app = create_app()` with side effects until config is resolved (or use `--factory` / lazy startup).
- **Required Regression Tests:** Config loading test verifying `.env` variables populate `os.environ`, development HTTP mode sets `secure=False`, and production mode requires `secure=True` + HTTPS `FRONTEND_ORIGIN`.

---

### Issue AUD-005 — Rate Limiter `max_keys=4096` Causes Global DoS & Breaks Behind Reverse Proxies
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/security_middleware.py:16-36, 97-101`
- **Evidence:** In `RateLimits.take()` (`lines 30-31`), if `len(self.buckets) >= self.max_keys` (4,096), every new `(peer, group)` or `(owner, group)` key is immediately rejected with `retry = 60` (`429`). Under `SecurityMiddleware` (`line 97`), `peer = (scope.get('client') or ('unknown', 0))[0]` uses the socket peer IP without reverse-proxy handling, so behind any cloud proxy all users share a single peer bucket (`30` logins/min total, `60` advice turns/min total). Also `take()` scans all 4,096 keys (`O(N)`) under `self.lock` on every request.
- **Reproduction Steps:**
  1. Flood `/health` from 4,096 distinct peer IPs within 60 seconds -> all legitimate users hitting `/chats` or `/auth/google` receive HTTP `429`.
  2. Deploy behind a reverse proxy -> 31st user logging in within 60 seconds gets HTTP `429`.
- **Proposed Permanent Solution:** Use an `OrderedDict` / LRU eviction of oldest buckets (or a bounded token-bucket / Redis store for multi-worker deployments) instead of global lockout on capacity; support configurable trusted proxy CIDRs (`ProxyHeadersMiddleware` / `X-Forwarded-For` parsing only from trusted proxy hops).
- **Required Regression Tests:** Test that exceeding `max_keys` evicts the oldest/least-recently-used key rather than locking out new legitimate peers/owners, and test trusted-proxy IP extraction vs spoofed `X-Forwarded-For` headers.

---

### Issue AUD-006 — Hardcoded Symptom Groups & Aggressive Negation Check Break Valid Pest/Disease Retrieval
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/relevant_retriever.py:5-26, 37-38, 46-66`
  - `backend/symptom_ranker.py:8-25`
  - `backend/knowledge/brinjal_pest.json:11-16`
- **Evidence:**
  1. `brinjal_pest.json` defines symptom `"wilting tender shoots"`, while `relevant_retriever.SYMPTOM_GROUPS` only has `"wilting shoots"` and `"damaged shoots"`. Asking `"My brinjal has wilting tender shoots"` fails `\b` regex match for `"wilting shoots"` and returns `clarification_required`.
  2. Asking `"there is a hole in my brinjal fruit"` or `"brinjal has aphids"` returns `clarification_required` instead of matching or falling through to Gemini.
  3. `symptom_ranker.py:23-24` rejects the entire query if `"no"`, `"not"`, `"without"`, `"never"`, `"neither"` (or 6 Tamil/Kannada markers) appear anywhere—even in `"My brinjal has holes in fruits, I have not sprayed anything yet"`.
  4. `relevant_retriever.py:37-38` rejects any multi-crop query (e.g., `"My tomato and brinjal have pests"`) as `ambiguous`.
- **Reproduction Steps:** Run `retrieve_relevant("My brinjal has wilting tender shoots", "pest_control")` or `retrieve_relevant("My brinjal has holes in fruits, I did not spray anything", "pest_control")` -> both return `status="clarification_required"`, `records=[]`.
- **Proposed Permanent Solution:** Move `symptom_groups` into the knowledge JSON schema itself with tested inflection/synonym coverage (including `"wilting tender shoots"`), replace naive negation rejection with clause-scoped negation or LLM-assisted symptom extraction, and fall back to general guidance rather than blocking when `records` exist for a crop+intent even if specific sub-symptom ranking is low-confidence.
- **Required Regression Tests:** Tests covering all `symptoms` in every `knowledge/*.json` record, singular/plural forms, benign negation clauses (`"I have not sprayed"`), and multi-crop queries.

---

### Issue AUD-007 — Weather-Aware Numeric Digit Ban Triggers False-Positive Safety Fallbacks
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/answer_generator.py:64-68, 133-136`
  - `backend/benchmarks/cropadvisor_weather_benchmark.json:16, 39`
  - `backend/benchmarks/cropadvisor_tamil_weather_retry.json:16`
- **Evidence:** `answer_generator.py:133-136` rejects any `advice` or `follow_up_question` containing *any* decimal digit (`ch.isdecimal()`) whenever `weather_facts` is non-None. Even completely safe, non-weather agronomic phrasing like `"Check soil moisture 2 inches below the surface"` or `"Wait 3 days before irrigating"` raises `InvalidGeneratedAnswer` and replaces the entire answer with `safe_fallback`. Live benchmark logs (`cropadvisor_weather_benchmark.json`, `cropadvisor_tamil_weather_retry.json`) confirm Gemini frequently outputs digits when given weather data.
- **Reproduction Steps:** Call `generate_answer(prepared)` with valid `weather_facts` and mock Gemini returning `{"advice": "Check soil moisture 2 inches deep before watering.", "follow_up_question": "When did you last water?"}` -> returns `status="generation_failed"`, `error="invalid_answer"`, and `safe_response`.
- **Proposed Permanent Solution:** Replace the blanket `ch.isdecimal()` check with targeted validation (or a lightweight retry-with-reminder if weather metrics/dates are echoed), while keeping `safety_validator` dosage/concentration checks active. Better yet, permit safe qualitative references and validate that any weather numbers, if strictly banned, only reject numbers adjacent to weather units (`°C`, `mm`, `%`, `km/h`, dates) rather than `"2 inches"` or `"3 days"`.
- **Required Regression Tests:** Tests verifying `"Check top 2 inches of soil"` and `"Wait 3 days"` succeed in weather-aware mode while unverified weather forecasts (`"35°C tomorrow"`) or chemical dosages (`"5 ml"`) are blocked.

---

### Issue AUD-008 — Non-Success Turns Are Not Saved, Breaking Multi-Turn Memory
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/chat_service.py:127-210`
  - `backend/conversation_context.py:34-66`
- **Evidence:** `chat_service.py:127` only inserts into `messages` when `answer["status"] == "success"`. Clarification prompts (`clarification_required`), `no_knowledge`, `unrelated`, `safety_fallback`, and unconfirmed-location weather turns save `0` messages (`line 209`). On the next turn, `conversation_context.get_conversation_context()` sees none of those prior turns. Additionally, `conversation_context.py:35` omits `created_at`, so stale weather text stored inside prior `assistant` messages (`chat_service.py:136`) appears to Gemini without any timestamp, and `conversation_context.py:56-57` `break`s mid-pair when `used_chars + size > max_chars`.
- **Reproduction Steps:**
  1. Turn 1: `"My plant is sick"` -> `clarification_required` -> server asks `"Please tell me which crop is affected and what symptoms you see."` (`messages_saved=0`).
  2. Turn 2: `"Brinjal"` -> `history` is `[]`, so the assistant has no record of asking for symptoms or what problem the user reported.
- **Proposed Permanent Solution:** Persist user questions and server-generated clarification / safe-fallback / weather-notice assistant turns in `messages` (marked non-report-eligible by omitting `advisory_context`), include `created_at` (or relative age) in `previous_messages` (excluding stale server-prepended `weather_text` from LLM history), and truncate history by whole turn pairs with explicit handling if a single message approaches `max_chars`.
- **Required Regression Tests:** Multi-turn tests across clarification -> answer, location-prompt -> confirmed weather turn, and `max_chars` boundary tests verifying no orphaned assistant messages and preserved turn context.

---

### Issue AUD-009 — `safety_validator.py` Misses Tamil/Kannada Spelled Quantities, Fractions, Rural Units & Banned Chemical Names
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/safety_validator.py:9-82`
- **Evidence:** `EXTRA_QUANTITY_PATTERN` (`lines 32-41`) only checks English number words (`one`..`hundred`, `half`, `quarter`). Tamil (`"பத்து கிராம்"`, `"இரண்டு டீஸ்பூன்"`, `"அரை லிட்டர்"`), Kannada (`"ಹತ್ತು ಗ್ರಾಂ"`, `"ಎರಡು ಚಮಚ"`, `"ಅರ್ಧ ಲೀಟರ್"`), Unicode vulgar fractions (`"½ kg"`, `"¼ liter"`), rural/imperial agricultural quantities (`"2 bags of urea per acre"`, `"1 capful per pump"`, `"3 spoons per bucket"`), and specific toxic pesticide names without numbers (`"Spray monocrotophos"`, `"Use paraquat"`) all pass `validate_agricultural_answer()` without raising `UnsafeAgriculturalAnswer`.
- **Reproduction Steps:** Call `validate_agricultural_answer({"advice": "பத்து கிராம் மருந்து தெளிக்கவும்.", "follow_up_question": "எப்போது தொடங்கியது?"})` or `"Apply 2 bags of urea per acre."` or `"Spray monocrotophos on the leaves."` -> all return `True`.
- **Proposed Permanent Solution:** Add Tamil and Kannada spelled number/fraction patterns, vulgar-fraction normalization (`½`, `¼`, `¾`), rural/agricultural dosage unit patterns (`acre`, `hectare`, `bag`, `capful`, `spoon`, `tank`, `pump`, `bucket`, `quintal`), and a curated blocklist of hazardous/restricted pesticide and unverified chemical product prescriptions unless explicitly grounded in a verified KB record.
- **Required Regression Tests:** Parameterized tests in English, Tamil, and Kannada covering spelled quantities, fractions, rural units, and ungrounded chemical product prescriptions.

---

### Issue AUD-010 — SQLite `DELETE` Journal Mode, Per-Query Connections, Missing Table Init & Unhandled Lock Errors
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/database.py:15-123`
  - `backend/data/cropadvisor.db` (verified `PRAGMA journal_mode` returns `('delete',)`)
  - `backend/advisory_api.py:122-133`
  - `backend/report_repository.py:8-25`
  - `backend/session_repository.py:6-37`
  - `backend/auth_login.py:27-37`
- **Evidence:**
  1. `cropadvisor.db` uses `DELETE` journal mode; `chat_service.py:141` holds `BEGIN IMMEDIATE` write locks that block concurrent readers (`GET /chats`, `/auth/me`, `/reports/.../pdf`).
  2. `database.initialize_database()` only creates 5 tables, omitting `reports`, `sessions`, and `login_challenges`. Calling `advisory_api` history (`LEFT JOIN reports`) without FastAPI `lifespan` fails with `no such table: reports`.
  3. `advisory_api.py:124-133` does not catch `sqlite3.OperationalError` (`database is locked`) -> unhandled HTTP 500.
  4. `get_connection()` opens/closes a new SQLite connection with 2 `PRAGMA` statements 4–5 times per chat request.
- **Reproduction Steps:** Initialize DB using `initialize_database(db)` and query `GET /chats/{id}/messages` without calling `initialize_report_storage(db)` -> `sqlite3.OperationalError: no such table: reports`.
- **Proposed Permanent Solution:** Consolidate all schema creation (`users`, `sessions`, `login_challenges`, `conversations`, `messages`, `advisory_context`, `chat_turn_receipts`, `reports`) into `initialize_database()` (or a single idempotent migration function); enable `PRAGMA journal_mode = WAL` and `PRAGMA synchronous = NORMAL` on initialization; map transient `sqlite3.OperationalError` at API boundaries to HTTP 503 with `Retry-After`.
- **Required Regression Tests:** Single-call `initialize_database()` test verifying all 8 tables exist; concurrent reader+writer stress test under `WAL` mode verifying `GET /chats`, `GET /messages`, and `POST /messages` do not deadlock or fail.

---

### Issue AUD-011 — `chat_turn_guard.replay()` Omits `answer` and `speech_text` on Network-Drop Retry
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/chat_turn_guard.py:36-48`
  - `backend/advisory_api.py:135-150`
  - `backend/test_batch2.py:109-110`
  - `backend/test_batch3.py:82-83`
- **Evidence:** When a client retries a `POST /chats/{id}/messages` request with the same `request_id` after a dropped HTTP response, `replay()` returns `{"status": "already_completed", "response_kind": "replay", "message_id": ..., "messages_saved": 0, "report_eligible": True, "request_id": request_id}` without `answer` or `speech_text`, and `advisory_api.py:145` skips populating `speech_text` when `status == "already_completed"`. (Tests in `test_batch2.py:109-110` and `test_batch3.py:83` currently codify this stripped replay behavior.)
- **Reproduction Steps:** Submit turn with `request_id="req1"` -> client drops connection before reading 200 JSON -> client retries exact same payload -> receives `already_completed` with no `answer` or `speech_text` to display.
- **Proposed Permanent Solution:** Fetch the persisted `advice`, `follow_up_question`, `sources`, `language`, `intent`, and `weather` snapshot from `advisory_context` + `messages` inside `replay()` (returning a `replayed: true` flag so the frontend knows not to auto-trigger TTS if undesired, while still having the full answer to render). Update the replay tests accordingly.
- **Required Regression Tests:** Replay test verifying full `answer` and `weather` (clearly marked `replayed` / `saved_weather`) are returned on identical `request_id` retry while `generate_answer` is still called only once.

---

### Issue AUD-012 — `gemini_client.py` Skips `429`/`500` Retries, Allows Only 1 Retry, and Disables Connection Pooling
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/gemini_client.py:16, 79, 89-100`
  - `backend/intent_classifier.py:122, 138-139`
  - `backend/answer_generator.py:107-108`
  - `backend/benchmarks/intent_classifier_benchmark.json:66-76`
  - `backend/benchmarks/cropadvisor_kannada_retry.json`
- **Evidence:** `RETRYABLE_STATUS = {502, 503, 504}` excludes transient `429` (rate limit) and `500` (backend error). `for attempt in range(2):` permits only 1 retry. `httpx.post(..., headers={"Connection": "close"})` tears down TCP/TLS on every call (2+ times per chat turn). Meanwhile, `intent_classifier.py` uses `timeout_seconds=12.0` and `maxOutputTokens=512` (without disabling thinking tokens), whereas live benchmarks recorded `ReadTimeout` at 60s and >12s latencies on Tamil/Kannada prompts.
- **Reproduction Steps:** Mock `gemini_client.httpx.post` returning `[429, 200]` or `[503, 503, 200]` -> fails immediately instead of recovering.
- **Proposed Permanent Solution:** Use a shared thread-safe `httpx.Client` with connection pooling and HTTP/2/keep-alive; include `429` and `500` in `RETRYABLE_STATUS` with bounded exponential backoff + jitter (respecting `Retry-After` within budget) and up to 2 retries (3 attempts); configure `thinkingConfig` explicitly (`thinkingBudget: 0` on classification if supported) and increase `maxOutputTokens` for contextual Tamil/Kannada classification.
- **Required Regression Tests:** `test_gemini_client.py` cases for `429` -> `200`, `500` -> `200`, and 3-attempt recovery `[503, 503, 200]` within retry budget.

---

### Issue AUD-013 — PDF Report Fails (HTTP 503) on Single Non-Latin Word or Any Percentage in Problem Description
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/report_generator.py:69-90, 169-170`
  - `backend/report_service.py:12-30`
- **Evidence:**
  1. `validate_latin_script()` rejects the entire report if *any* alphabetic character is non-Latin (`"கத்தரிக்காய்"` or a regional term left in `crop` or `problem_description` causes HTTP 503).
  2. `report_service.py:28` blocks `r'\d+(?:[.,]\d+)?\s*(?:%|...|percent\b)'` across all report fields including `problem_description` (e.g., `"About 50% of tomato leaves are yellow"` raises `ValueError` -> HTTP 503).
  3. `report_service.py:42-44` requires every source to pass `SourceReference` with non-empty `HttpUrl`, failing the whole report if a future KB record omits `source_url`.
- **Reproduction Steps:** Call `validate_report_content({"problem_description": "Around 50% of leaves show yellowing.", ...})` -> raises `ValueError("Unverified quantitative treatment")`.
- **Proposed Permanent Solution:** Apply chemical dosage/concentration screening specifically to `recommended_solutions`, `maintenance_and_prevention`, and `precautions` (not symptom extent percentages in `problem_description`, or distinguish `%` of plant/field vs `%` concentration), add a targeted translation retry if `validate_latin_script` fails, and allow optional `source_url` in `SourceReference`.
- **Required Regression Tests:** Report validation tests confirming `"50% of leaves are yellow"` in `problem_description` passes while `"Apply 5% neem spray"` in `recommended_solutions` is rejected.

---

### Issue AUD-014 — `test_database.py` Fails & `test_classifier_reliability.py` Silently Reports 0/8 Pass with Exit Code 0
- **Severity:** High
- **Affected Files & Lines:**
  - `backend/test_database.py:31-35`
  - `backend/test_classifier_reliability.py:73-97`
  - `backend/test_question_pipeline.py:94`
  - `backend/test_chat_safety.py:74`, `backend/test_response_integration.py:54`, `backend/test_safety_integration.py:84`
  - `backend/test_pdf_pagination.py:38-46`, `backend/test_pdf_renderer.py:12-36`, `backend/test_report_context.py:100-106`
- **Evidence:**
  1. `test_database.py` fails with `AssertionError` because `initialize_database()` now creates `advisory_context` and `chat_turn_receipts`.
  2. `test_classifier_reliability.py` fails all **8/8** tests (`Request attempts: 0`) because it never sets `GEMINI_API_KEY` and has no `assert passed == len(tests)`, returning exit code `0`.
  3. Multiple tests patch `"answer_generator.httpx.post"` / `"intent_classifier.httpx.post"` instead of `"gemini_client.httpx.post"`, relying on module aliasing.
  4. `test_batch3.py` mocks `prepare_chat_question`, `load_weather`, and `generate_answer` completely, hiding integration failures across modules.
- **Proposed Permanent Solution:** Migrate all `test_*.py` scripts to `unittest.TestCase` / `pytest` with strict exit codes, fix `test_database.py` and `test_classifier_reliability.py`, move PDF test outputs to `tempfile.TemporaryDirectory()`, patch `gemini_client.httpx.post` (or inject an HTTP transport), and add full pipeline API integration tests with only external HTTP transports mocked.
- **Required Regression Tests:** Running `pytest` (or `python -m unittest discover`) must fail on any assertion failure and achieve 100% pass across all offline tests.

---

### Issue AUD-015 — `WeatherGateway.get()` Always Calls Live Open-Meteo Before Cache & Rejects Cached Weather for AI
- **Severity:** Medium
- **Affected Files & Lines:**
  - `backend/weather_gateway.py:120-169`
  - `backend/weather_advisory.py:15-25, 61`
- **Evidence:** `WeatherGateway.get()` calls `fetch_weather_bundle(lat, lon)` unconditionally before checking `self.cache`, causing unnecessary external API calls on rapid repeated requests for the same coordinates. When Open-Meteo fails, cached snapshots (`status='cached_weather'`) are rejected by `weather_facts()` (`line 163`), even if retrieved 60 seconds earlier. Also, `report_weather()` (`weather_advisory.py:61`) hardcodes `'location': 'Confirmed farm location'`, discarding any coarse place name from geocoding.
- **Proposed Permanent Solution:** Serve fresh cache entries (e.g., `< 5–10 minutes`) directly for `/weather` or repeated identical turns within TTL (respecting `weather_facts` 15-minute freshness window), add 1 retry on Open-Meteo transient network errors/502-504, and allow an optional validated coarse `location_label` (city/district/state only, never coordinates) for display and PDF reports.
- **Required Regression Tests:** Tests verifying fresh cache hits avoid redundant Open-Meteo calls, stale cache (>15m) is never passed to AI, and coarse location labels appear safely in PDF weather context.

---

### Issue AUD-016 — `intent_classifier` Ignores `selected_language`, Leaks Prompt/Entity Manipulation Risk via `resolved_question`, and Truncates Long Tamil/Kannada Context
- **Severity:** Medium
- **Affected Files & Lines:**
  - `backend/intent_classifier.py:52-65, 120-129, 172-186`
  - `backend/chat_service.py:31-40`
  - `backend/question_pipeline.py:64, 88-98`
- **Evidence:** `advisory_api.py` requires `language` (`en`/`ta`/`kn`), yet `chat_service.py:31-39` runs `prepare_chat_question` before applying `selected_language`. If a user with `selected_language="ta"` sends a short or Latin-transliterated reply (`"ok"` or `"thakkali ilai manjal"`), `intent_classifier` classifies `language="en"` and rewrites `resolved_question` in English, while Tamil/Kannada transliterations fail `knowledge_retriever` aliases. Additionally, `resolved_question` is trusted blindly for retrieval, allowing a prompt-injected rewrite to steer RAG to a different crop.
- **Proposed Permanent Solution:** Pass `selected_language` as an explicit hint to `classify()`, add common Tamil/Kannada phonetic transliterations to `knowledge/*.json` aliases, and verify `resolved_question` crop consistency when `question` explicitly names a different crop.
- **Required Regression Tests:** Tests for `selected_language="ta"`/`"kn"` with short replies (`"Yes"`, `"OK"`) and transliterated crop names.

---

### Issue AUD-017 — `pdf_renderer.py` Prints Current Download Time Instead of Stored Report `created_at`
- **Severity:** Medium
- **Affected Files & Lines:**
  - `backend/pdf_renderer.py:138-142`
  - `backend/report_api.py:39-44`
  - `backend/report_repository.py:117`
- **Evidence:** `get_report()` returns `created_at`, but `report_api.py` does not pass it to `render_pdf()`, which always renders `datetime.now(timezone.utc)` (`Generated: ...`), causing the timestamp on the same stored report to change on every download.
- **Proposed Permanent Solution:** Pass `created_at=saved["created_at"]` into `render_pdf()` and format that persisted timestamp (falling back to `now` only when called directly without `created_at`).
- **Required Regression Tests:** Download the same report twice across mocked timestamps and assert identical `Generated:` metadata in PDF output.

---

### Issue AUD-018 — Auth Lifecycle, Stale Unverified Email Retention & `requests.Request()` Per Login
- **Severity:** Medium
- **Affected Files & Lines:**
  - `backend/session_repository.py:167-179` (`cleanup_sessions` only called at startup in `app.py:46`)
  - `backend/chat_repository.py:18-20` (`COALESCE(excluded.email, users.email)`)
  - `backend/google_auth.py:47-51` (`partial(Request(), timeout=10)`)
  - `backend/auth_login.py:87-95` (single `cropadvisor_login` cookie overwritten if 2 tabs initiate login)
- **Evidence:** Expired/revoked sessions accumulate indefinitely on long-lived processes; `get_or_create_user` retains an old email if Google later returns `email_verified=False` (`email=None`); `google_auth.py` instantiates a new `requests.Request()` per login instead of reusing a pooled `requests.Session`/cached Google certs.
- **Proposed Permanent Solution:** Periodically prune expired/revoked sessions (e.g. probabilistic or background cleanup), clear `email` if `email_verified` becomes false (or track `email_verified`), reuse a thread-safe `google.auth.transport.requests.Request()` session, and consider storing a small per-tab challenge or allowing nonce-keyed challenge cookies.
- **Required Regression Tests:** Tests verifying expired email is cleared on `email_verified=False`, periodic session cleanup removes stale rows, and `google_auth` reuses transport session.

---

### Issue AUD-019 — `conversation_context.py` Drops User Turn When Combined With Long Message & Omits `created_at`
- **Severity:** Medium
- **Affected Files & Lines:**
  - `backend/conversation_context.py:34-66`
- **Evidence:** Walking newest-to-oldest (`ORDER BY m.message_id DESC`) and breaking on `used_chars + size > max_chars` can include the assistant reply (e.g. 1,000 chars) and drop its preceding 5,500-char user question, sending an orphaned assistant turn to Gemini. Omitting `created_at` hides message age.
- **Proposed Permanent Solution:** Include `created_at` in returned history items (or concise age metadata), preserve whole user+assistant pairs where possible, and truncate individual oversized historical messages gracefully instead of breaking on the first oversize item.
- **Required Regression Tests:** Test with a 5,500-char user message + 1,000-char assistant message verifying context remains coherent and includes `created_at`.

---

### Issue AUD-020 — Weather TTS Formatting & Negative Delta Pronunciation in Tamil/Kannada
- **Severity:** Low
- **Affected Files & Lines:**
  - `backend/weather_advisory.py:34-52`
  - `backend/weather_gateway.py:193-204`
- **Evidence:** `weather_speech()` embeds raw ISO dates (`2026-12-18`), English `"Open-Meteo"`, and raw signed floats (`-1.2`) directly into Tamil/Kannada TTS strings, producing unnatural speech synthesis.
- **Proposed Permanent Solution:** Format dates into spoken locale-friendly forms (`18 December 2026` / Tamil & Kannada month names) and verbalize negative temperature deltas (`"dropped by 1.2 degrees"` instead of `"-1.2"`).
- **Required Regression Tests:** Unit tests verifying formatted date strings and negative `week_over_week` deltas in `en`, `ta`, and `kn`.

---

### Issue AUD-021 — Code Duplication, Dead Functions & `requirements.txt` / Test Deprecation Warnings
- **Severity:** Low
- **Affected Files & Lines:**
  - `backend/chat_repository.py:83-150` (`add_message` unused by routes; uses `"…"` vs `chat_service.py:186` `"..."`)
  - `backend/weather_service.py:283-311` (`fetch_weather` unused in production)
  - `backend/google_auth.py:94-103` (`authenticate_google_user` unused in production)
  - `backend/contextual_question.py:33-36` (`classifier_input` discarded by `question_pipeline.py`)
  - `backend/test_batch3.py`, `backend/test_batch4.py` (`StarletteDeprecationWarning` for `httpx` vs `httpx2`)
- **Evidence:** Multiple superseded helpers remain in production modules without deprecation or routing usage, and `chat_repository.add_message` truncates titles differently from `chat_service.py`.
- **Proposed Permanent Solution:** Extract a single `format_chat_title()` helper, remove or mark legacy helpers clearly, remove unused `classifier_input` construction, and standardize HTTP test client/dependency versions.
- **Required Regression Tests:** Title formatting unit tests shared across repository and service paths.

---

## 5. Missing Functionality (Separate from Existing Bugs)

The following capabilities are **not implemented** in the current backend and are required for complete product functionality and smooth frontend/offline/voice integration:

1. **Agricultural Knowledge Base Coverage (`backend/knowledge/`):**
   - Currently only 3 entries (`brinjal_yield_001`, `brinjal_pest_001`, `tomato_symptom_001`). Missing crops (rice/paddy, chilli, ragi, maize, cotton, sugarcane, banana, onion, coconut, groundnut, pulses) and missing intents (`crop_disease`, `fertilizer`, `irrigation`, `crop_recommendation`, `general_agriculture`) across English, Tamil, and Kannada (plus phonetic transliterations).
2. **Offline Data Sync / Knowledge Export Endpoint (`README.md:24-25`):**
   - No `GET /knowledge` or `GET /sync/bundle` endpoint exists for the `offline/` module to download updated verified farming guidance or cached weather snapshots.
3. **Structured Chat History & Conversation Inspection Endpoints (`advisory_api.py`):**
   - Missing `GET /chats/{conversation_id}` (single chat metadata).
   - `GET /chats/{conversation_id}/messages` does not return structured `advice`, `follow_up_question`, `sources`, `weather` snapshot, or `safe_response` — only concatenated `content`.
   - `GET /chats` lacks pagination (`limit`/`cursor`) and returns raw `user_id`.
4. **JSON Report Preview Endpoint (`report_api.py`):**
   - Missing `GET /reports/{message_id}` returning the structured `AgriculturalReport` JSON, `weather`, `sources`, and `created_at` so the frontend can preview a report in UI before downloading the PDF.
5. **Offline / Degraded-Mode Knowledge Fallback (`chat_service.py` / `safe_fallback.py`):**
   - When Gemini is unavailable (`HTTP 503`/`429`/timeout), the backend ignores already-retrieved verified `knowledge/*.json` records instead of returning deterministic structured guidance from the matched KB record.
6. **User-Confirmed Location Persistence & Coarse Place Naming:**
   - Confirmed farm coordinates/coarse location label are not stored per user or conversation; frontend must re-supply coordinates on every weather-aware turn.
7. **Sync-to-Async Non-Blocking Execution / Concurrency Protection:**
   - All Gemini (`httpx.post`), Open-Meteo (`httpx.get`), and SQLite calls are synchronous inside FastAPI's 40-thread pool, with no concurrency cap or async `httpx.AsyncClient` for external I/O.
8. **Prompt-Leak Output Guard & Unified Logging/Observability:**
   - No structured request/latency/error logging (without PII/secrets), no `/ready` readiness probe checking DB + config, and no output guard checking against accidental system prompt leakage.
9. **Unified Test Runner (`pytest`) & Live Smoke Test Suite:**
   - `pytest` is not in `requirements.txt`, and there is no `unittest discover` / `pytest` separation between offline tests (`tests/offline`) and live smoke benchmarks (`tests/live`).

---

## 6. Prioritized Implementation Plan for Frontend Handover

### Phase 0 — Immediate Test & Environment Stabilization (Unblock Verification)
1. **Fix `load_dotenv()` & cookie/config handling (`AUD-004`, `AUD-003`):** Call `load_dotenv()` cleanly, make `secure_cookies` and `samesite` configurable by environment (`development` HTTP vs cross-site HTTPS production), and add `X-CSRF-Token` validation if cross-site `SameSite=None` is used.
2. **Repair broken/silent tests (`AUD-014`):** Fix `test_database.py` (5 core tables or unified init), fix `test_classifier_reliability.py` (`GEMINI_API_KEY` mock + strict assertion), move PDF test outputs to `tempfile`, and add `pytest` + a single offline test runner command.
3. **Unify database initialization & enable SQLite WAL (`AUD-010`):** Consolidate all 8 tables into `initialize_database()`, enable `PRAGMA journal_mode = WAL`, and map DB lock errors to HTTP 503.

### Phase 1 — Core AI Correctness, Safety & Reliability (Unblock Real Farmer Usage)
4. **Fix RAG gating & `no_knowledge` handling (`AUD-001`, `AUD-006`, `AUD-016`):**
   - Allow `answer_generator.py` to answer `no_knowledge` questions with explicit uncertainty (`sources: []`), reserving `clarification_required` strictly for truly underspecified queries (`needs_clarification=True`).
   - Move `symptom_groups` into `knowledge/*.json`, fix `"wilting tender shoots"` mismatch, fix clause-level negation in `symptom_ranker.py`, pass `selected_language` into `classify()`, and expand `knowledge/*.json` to cover core crops and intents.
5. **Fix poisoning emergency routing & harden `safety_validator.py` (`AUD-002`, `AUD-009`, `AUD-007`):**
   - Add immediate poisoning/chemical-exposure emergency routing.
   - Add Tamil/Kannada spelled quantities, fractions, rural units (`acre`, `bag`, `spoon`, `tank`), and ungrounded toxic chemical product checks to `safety_validator.py`.
   - Replace the blanket `ch.isdecimal()` ban in weather-aware `answer_generator.py` with targeted weather-figure checks so `"2 inches"` / `"3 days"` are not blocked.
6. **Harden `gemini_client.py` & multi-turn memory (`AUD-012`, `AUD-008`, `AUD-019`):**
   - Add connection pooling (`httpx.Client`), `429`/`500` retries, up to 2 retries within budget, and explicit `thinkingConfig`/token budget tuning for Tamil/Kannada.
   - Persist clarification/fallback/weather-notice turns in `messages`, add `created_at` to LLM history, and preserve complete user+assistant turn pairs.

### Phase 2 — API Contract & Frontend Handover Readiness
7. **Complete frontend-facing API payloads & endpoints (`AUD-011`, `AUD-015`, Missing Features 2–4):**
   - Include `answer` (and `replayed: true`) in `chat_turn_guard.replay()` responses.
   - Enrich `GET /chats/{id}/messages` with structured `advice`, `follow_up_question`, `sources`, `weather`, and `safe_response`.
   - Add `GET /chats/{conversation_id}`, `GET /reports/{message_id}` (JSON preview), and `GET /knowledge` (offline bundle).
   - Standardize `POST /chats/{id}/messages` response schema across all statuses and remove internal exception names from `POST /weather`.
8. **Fix PDF report edge cases (`AUD-013`, `AUD-017`):**
   - Restrict report percentage/dosage regex to solution/precaution sections, allow optional `source_url`, add translation retry on non-Latin leak, pass persisted `created_at` to `render_pdf()`, and surface coarse `location_label` in weather snapshots.

### Phase 3 — Production Hardening, Security & Performance
9. **Fix rate-limiter DoS, proxy IP handling, and auth hygiene (`AUD-005`, `AUD-018`):**
   - Replace `RateLimits` capacity lockout with LRU eviction and trusted-proxy IP parsing.
   - Pool `google_auth` HTTP transport, add periodic session cleanup, and clear unverified email on re-login.
10. **Convert external I/O to async / add full-pipeline integration & live smoke tests (`AUD-020`, `AUD-021`):**
    - Use `httpx.AsyncClient` for Gemini/Open-Meteo or bound concurrency to protect AnyIO's threadpool.
    - Add full unmocked-internal integration tests (`advisory_api` -> `chat_service` -> `question_pipeline` -> `relevant_retriever` -> `answer_generator` -> `report_service`, mocking only HTTP transport) and a separate live smoke suite.
