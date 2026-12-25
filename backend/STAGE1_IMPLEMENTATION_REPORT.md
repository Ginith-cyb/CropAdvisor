# CropAdvisor Backend — Stage 1 Implementation Report

- **Branch:** `ai-backend`
- **Scope:** Phases 1–5 (Testing Infrastructure, AI Intelligence & Routing, Agricultural Knowledge Expansion, Emergency Response & Safety, Conversation Memory & Duplicate-Request Recovery)
- **Date:** 2026-12-18

---

## 1. Resolved Audit Issues

| Audit ID | Status | Summary of Resolution |
|---|---|---|
| **AUD-001** | **Resolved** | Valid agricultural queries with `no_knowledge` (uncovered crops or intents) now route to `answer_generator.py` in `"general_ai_guidance"` mode instead of skipping Gemini and returning `"which crop is affected"`. Source-grounded answers (`"knowledge_grounded"`) and general AI guidance (`"general_ai_guidance"`) are explicitly distinguished via `guidance_mode` and `sources`. |
| **AUD-002** | **Resolved** | Added deterministic chemical-exposure / poisoning emergency pre-screening in `question_pipeline.py` plus `chemical_exposure_emergency` in `intent_classifier.py`, bypassing RAG and returning immediate EN/TA/KN medical-assistance guidance (`safe_fallback.get_emergency_response`). |
| **AUD-006** | **Resolved** | Moved `symptom_groups` into `knowledge/*.json`, added `"wilting tender shoots"` and plural/singular English matching, added transliterated crop aliases, and replaced whole-query negation rejection in `symptom_ranker.py` with clause-scoped negation handling (ignoring benign statements like `"I have not sprayed"`). |
| **AUD-007** | **Resolved** | Replaced the blanket `ch.isdecimal()` check in weather-aware `answer_generator.py` with targeted `contains_weather_numbers()`, allowing safe agronomic numbers (`"2 inches"`, `"3 days"`) while continuing to reject weather metrics/dates. |
| **AUD-008** | **Resolved** | Added persistent `conversation_memory` table for clarification requests, location-confirmation prompts, `unrelated` notices, `emergency_medical`, and verified static `safe_fallback` replies (never rejected model advice), while keeping temporary infrastructure failures unstored (`temporary_failure: true`). |
| **AUD-009** | **Resolved** | Hardened `safety_validator.py` with Tamil and Kannada spelled quantities, Unicode vulgar fractions (`¼`, `½`, `¾`, etc.), regional/imperial units (`acre`, `hectare`, `bag`, `capful`, `spoon`, `tank`, `pump`, `bucket`, `quintal`, `oz`, `lb`, `gallon`), and unprohibited hazardous chemical prescriptions (`monocrotophos`, `paraquat`, etc.). Added `GOOGLE_CLIENT_ID` and prompt-leak sentinel checks to `model_output_guard.py`. |
| **AUD-011** | **Resolved** | Enhanced `chat_turn_guard.replay()` and `advisory_api.py` so `already_completed` duplicate-request recovery returns the persisted `answer` (`advice`, `follow_up_question`, `language`, `intent`, `sources`) with `replayed: true` while still omitting `speech_text` and stale `weather`. |
| **AUD-012** | **Partially Resolved** | Added thread-safe `httpx.Client` connection pooling (when `httpx.post` is unpatched), added `500` to `RETRYABLE_STATUS`, increased `timeout_seconds` to `18.0s` / `retry_budget_seconds` to `34.0s`, and raised contextual classifier `maxOutputTokens` to `768`. HTTP `429` remains non-retryable and `max_attempts=2` remains default to preserve existing `request_gemini` contracts. |
| **AUD-013** | **Partially Resolved** | Updated `report_service.validate_report_content()` so non-chemical observational symptom percentages (e.g. `"50% of leaves"`) in `problem_description` are permitted while chemical quantities/concentrations remain strictly blocked. Non-Latin retry and optional `source_url` remain for Stage 2. |
| **AUD-014** | **Resolved** | Fixed `test_database.py` schema expectation, fixed `test_classifier_reliability.py` credential patching and exit assertion (`0/8` silent failure eliminated), added exit assertion to `test_question_pipeline.py`, and created `run_offline_tests.py` separating offline tests from live benchmarks. |
| **AUD-016** | **Resolved** | Forwarded `selected_language` from `chat_service.py` -> `question_pipeline.py` -> `intent_classifier.py` so short follow-ups and ambiguous replies preserve the farmer's selected EN/TA/KN language, plus added phonetic transliterations to `knowledge/*.json`. |
| **AUD-019** | **Resolved** | `conversation_context.py` now merges `messages` and `conversation_memory` chronologically, includes `created_at` timestamps on context turns, and truncates an oversized newest message safely instead of dropping all context. |

---

## 2. Modified and Newly Created Files

### Modified Files (`backend/` only)
- `backend/advisory_api.py` — Exposes `guidance_mode`, `replayed`, `temporary_failure`, `emergency_response`, replay `answer`, distinct `no_knowledge` fallback notice, and `sqlite3.OperationalError` -> HTTP 503 handling.
- `backend/answer_generator.py` — Generates bounded low-risk advice for both `matched` and `no_knowledge`, enforces `guidance_mode` prompt rules, and replaces blanket digit ban with `contains_weather_numbers()`.
- `backend/chat_service.py` — Forwards `selected_language`, wires `emergency_medical` routing, persists conversational non-report turns into `conversation_memory` (distinguishing `temporary_failure`), and never stores rejected model advice.
- `backend/chat_turn_guard.py` — Includes `conversation_memory` in `revision()` and returns persisted `answer` + `replayed: True` on `replay()`.
- `backend/conversation_context.py` — Unions `messages` and `conversation_memory`, returns `created_at`, and handles oversized first-message truncation safely.
- `backend/database.py` — Added `conversation_memory` table and `idx_conversation_memory_conv` index (preserving all existing records).
- `backend/gemini_client.py` — Added connection pooling via shared `httpx.Client` (preserving `httpx.post` test mocking) and `500` in `RETRYABLE_STATUS`.
- `backend/intent_classifier.py` — Env-overridable `GEMINI_MODEL`, `chemical_exposure_emergency` intent, `selected_language` support, improved crop-switch/clarification rules, `768` contextual `maxOutputTokens`, and `18.0s` request timeout.
- `backend/knowledge_retriever.py` — Validates optional `symptom_groups` in knowledge JSON files.
- `backend/model_output_guard.py` — Screens `GOOGLE_CLIENT_ID` and internal system prompt markers in addition to `GEMINI_API_KEY`.
- `backend/question_pipeline.py` — Deterministic + classifier emergency routing, `selected_language` forwarding, and `guidance_mode` tagging (`knowledge_grounded` vs `general_ai_guidance`).
- `backend/relevant_retriever.py` — Updated self-test unindexed crop fixture (`tomato` -> `okra` for `no_knowledge` check after Tomato coverage expansion).
- `backend/report_service.py` — Allows observational symptom-extent percentages in `problem_description` while enforcing chemical safety gates.
- `backend/safe_fallback.py` — Added `EMERGENCY_RESPONSES` and `get_emergency_response(language)` for EN/TA/KN.
- `backend/safety_validator.py` — Added TA/KN spelled quantities, vulgar fractions, regional/imperial units, and unprohibited hazardous chemical blocking.
- `backend/symptom_ranker.py` — Clause-scoped negation handling and plural-tolerant ASCII symptom matching.
- `backend/weather_advisory.py` — Allows `load_weather()` for `no_knowledge` queries when a confirmed farm location is provided.
- `backend/knowledge/brinjal.json`, `backend/knowledge/brinjal_pest.json`, `backend/knowledge/tomato_symptoms.json` — Added transliterated aliases, `symptom_groups`, and `tomato_disease_001` (TNAU).
- `backend/test_classifier_reliability.py`, `backend/test_database.py`, `backend/test_question_pipeline.py` — Fixed schema expectations, credential mocking, and strict exit-code assertions.

### Newly Created Files (`backend/` only)
- `backend/run_offline_tests.py` — Unified offline regression runner excluding live external scripts and failing on non-zero exit or `Total passed: X/Y` mismatches.
- `backend/knowledge/rice.json`, `backend/knowledge/ragi.json`, `backend/knowledge/maize.json`, `backend/knowledge/chilli.json`, `backend/knowledge/groundnut.json`, `backend/knowledge/pigeon_pea.json` — Verified agricultural knowledge records.
- `backend/test_phase2_routing.py`, `backend/test_phase3_knowledge.py`, `backend/test_phase4_safety_emergency.py`, `backend/test_phase5_memory_replay.py` — Phase-specific regression test suites.
- `backend/STAGE1_PROGRESS.md`, `backend/STAGE1_IMPLEMENTATION_REPORT.md` — Progress tracker and this report.

---

## 3. AI Architecture Improvements

1. **Dual-Mode Advisory Generation (`knowledge_grounded` vs `general_ai_guidance`):** Valid farming queries no longer hit a dead end when local JSON coverage lacks a crop/intent match; Gemini supplies low-risk, observation-first guidance while explicitly distinguishing verified KB sources (`sources: [...]`) from unreferenced general AI guidance (`sources: []`).
2. **Deterministic + Classifier Safety First:** Suspected pesticide poisoning / chemical exposure triggers immediate deterministic emergency routing (with LLM intent fallback), returning medically oriented EN/TA/KN guidance without waiting on RAG or risking `"which crop"` prompts.
3. **Language & Context Continuity:** `selected_language` flows through classification and generation; `conversation_memory` keeps clarification, safe-fallback, emergency, and location-confirmation turns available to multi-turn reasoning without polluting `messages` or enabling PDF reports on non-advisory turns.
4. **Targeted Output Guards:** Weather-aware answers allow safe agronomic numbers (`"2 inches"`, `"3 days"`) while still blocking numeric weather values/dates; `safety_validator` and `model_output_guard` enforce multilingual chemical and secret/prompt-leak protections.

---

## 4. Knowledge Coverage and Verified Sources

All 8 target crops are now indexed in `backend/knowledge/` with EN/TA/KN native aliases, transliterated aliases, `symptom_groups` (for `pest_control`/`crop_disease`), verified URLs, verification dates, and `review_status: "source_checked_expert_review_pending"` (no fabricated expert approval):

| Crop | Record IDs | Categories | Verified Source & URL | Last Verified |
|---|---|---|---|---|
| **Brinjal** | `brinjal_yield_001`, `brinjal_pest_001` | `crop_yield`, `pest_control` | ICAR-IIVR (`https://icariivr.org.in/brinjal/`), TNAU (`https://agritech.tnau.ac.in/ta/aas/brinjal_ex.html`) | 2026-12-16 |
| **Tomato** | `tomato_symptom_001`, `tomato_disease_001` | `crop_symptom`, `crop_disease` | MSU Extension (`https://extension.msstate.edu/publications/tomato-troubles-common-problems-tomatoes`), TNAU (`https://agritech.tnau.ac.in/crop_protection/tomato_pests.html`) | 2026-12-16 / 2026-12-18 |
| **Rice** | `rice_disease_001`, `rice_pest_001`, `rice_irrigation_001` | `crop_disease`, `pest_control`, `irrigation` | TNAU (`https://agritech.tnau.ac.in/crop_protection/rice/rice_blast.html`, `https://agritech.tnau.ac.in/crop_protection/rice_diseases.html`, `https://agritech.tnau.ac.in/agriculture/crop_production_varieties.html`) | 2026-12-18 |
| **Ragi** | `ragi_disease_001`, `ragi_pest_001`, `ragi_yield_001` | `crop_disease`, `pest_control`, `crop_yield` | TNAU (`https://agritech.tnau.ac.in/crop_protection/ragi_diseases.html`, `https://agritech.tnau.ac.in/crop_protection/ragi_pests.html`, `https://agritech.tnau.ac.in/agriculture/crop_production_varieties.html`) | 2026-12-18 |
| **Maize** | `maize_pest_001`, `maize_yield_001` | `pest_control`, `crop_yield` | TNAU (`https://agritech.tnau.ac.in/crop_protection/maize_pests.html`, `https://agritech.tnau.ac.in/agriculture/crop_production_varieties.html`) | 2026-12-18 |
| **Chilli** | `chilli_pest_001`, `chilli_disease_001` | `pest_control`, `crop_disease` | TNAU (`https://agritech.tnau.ac.in/crop_protection/chilli_pests_diseases.html`) | 2026-12-18 |
| **Groundnut** | `groundnut_disease_001`, `groundnut_yield_001` | `crop_disease`, `crop_yield` | TNAU (`https://agritech.tnau.ac.in/crop_protection/groundnut_pests_diseases.html`, `https://agritech.tnau.ac.in/agriculture/crop_production_varieties.html`) | 2026-12-18 |
| **Pigeon pea** | `pigeon_pea_pest_001`, `pigeon_pea_yield_001` | `pest_control`, `crop_yield` | TNAU (`https://agritech.tnau.ac.in/crop_protection/redgram_pests_diseases.html`, `https://agritech.tnau.ac.in/agriculture/crop_production_varieties.html`) | 2026-12-18 |

---

## 5. Actual Test Results

- **Full Offline Regression Suite (`backend\.venv\Scripts\python.exe backend\run_offline_tests.py`):**
  - **42 / 42 test files passed** (`ExitCode 0`), excluding the 11 live external scripts (`benchmark_*.py`, `run_auth_test.py`).
  - Newly added phase tests all passed: `test_phase2_routing.py`, `test_phase3_knowledge.py`, `test_phase4_safety_emergency.py`, `test_phase5_memory_replay.py`.
  - Previously broken tests now pass: `test_database.py`, `test_classifier_reliability.py`, `test_question_pipeline.py`.
- **Module Self-Tests:** `relevant_retriever.py` (`8/8`) and `symptom_ranker.py` (`8/8`) passed.
- **Database Preservation Check:** `backend/data/cropadvisor.db` verified `PRAGMA integrity_check == ok` with zero records altered.

---

## 6. Remaining Issues and Limitations

The following items from `backend/FINAL_BACKEND_AUDIT.md` remain intentionally outside Stage 1 (Phases 1–5) scope:
1. **Cross-Site Auth & Env Configuration (`AUD-003`, `AUD-004`, `AUD-018`):** `load_dotenv()` is still not called on startup, `secure_cookies=True` defaults at module import time, `SameSite=Lax` blocks cross-site `vercel.app` -> separate-domain API requests unless proxied or paired with `SameSite=None` + `X-CSRF-Token` validation, `cleanup_sessions` runs only on startup, and `google_auth` creates a fresh `requests.Request()` per login.
2. **Rate Limiter & Proxy IP Handling (`AUD-005`):** `RateLimits` still locks out new keys at `max_keys=4096` and relies on raw `scope['client']` without trusted-proxy header handling.
3. **Database & Weather Concurrency/Caching (`AUD-010`, `AUD-015`):** SQLite still defaults to `DELETE` journal mode, schema init remains split across 4 modules for `reports`/`sessions`/`login_challenges`, `WeatherGateway.get()` still hits Open-Meteo before checking fresh cache, and `report_weather()` uses `"Confirmed farm location"` without a coarse place label.
4. **PDF & TTS Polish (`AUD-013` remainder, `AUD-017`, `AUD-020`, `AUD-021`):** `pdf_renderer.py` still prints download-time `datetime.now()` rather than stored `created_at`, `validate_latin_script` has no automatic translation retry, `SourceReference` requires `HttpUrl`, and Tamil/Kannada weather TTS uses ISO dates.
5. **Frontend / Offline Integration Endpoints:** Missing `GET /chats/{conversation_id}`, `GET /reports/{message_id}` (JSON preview), `GET /knowledge` (offline bundle export), structured `advice`/`sources`/`weather` in `GET /chats/{id}/messages`, and async non-blocking `httpx.AsyncClient` I/O.
6. **Live Verification Not Run:** Live Gemini classification/generation/report quality across EN/TA/KN and live Open-Meteo weather calls require executing the excluded `benchmark_*.py` scripts with live credentials.

---

## 7. Recommended Next Implementation Stage (Stage 2)

1. **Auth, Env & Deployment Readiness:** Add `load_dotenv()`, configurable `SameSite`/`Secure` cookies + `X-CSRF-Token` verification, trusted-proxy IP extraction, LRU rate-limit eviction, pooled `google_auth` transport, and periodic session cleanup.
2. **Database & Async Performance:** Consolidate all 8 tables into `database.initialize_database()`, enable SQLite `WAL` mode, add fresh-cache fast path in `WeatherGateway.get()`, and migrate external HTTP calls to `httpx.AsyncClient`.
3. **Frontend & Offline Handover Endpoints:** Add `GET /chats/{id}`, structured message details on `GET /chats/{id}/messages`, `GET /reports/{message_id}` JSON preview, `GET /knowledge` sync endpoint, and `created_at` + coarse `location_label` in PDF reports.
4. **Live Smoke Validation:** Run targeted live `benchmark_*.py` checks in EN/TA/KN once `.env` credentials are configured.
