# CropAdvisor - Offline Data Module

## Overview

This module provides limited agricultural guidance when online AI services are unavailable.

It uses the existing backend knowledge bundle and requires no additional AI models or npm dependencies.

## Files

- knowledge_bundle.json: exported multilingual knowledge dataset.
- offline_engine.mjs: matching, topic selection, storage and synchronization.
- test_offline_engine.mjs: automated regression tests.

## Coverage

- 18 knowledge records across eight crops.
- English, Tamil and Kannada.
- 54 localized responses.
- Automatic matching verified for 11 records per language.
- All 18 records accessible through explicit topic selection.

The knowledge is source-checked, but agricultural expert review remains necessary.

## Frontend integration

Import these functions from offline_engine.mjs using the appropriate relative path:

    matchOfflineQuestion
    listOfflineTopics
    getOfflineTopicAdvice
    verifyKnowledgeBundle
    saveOfflineBundle
    loadOfflineBundle
    syncOfflineBundle

### Initial setup

Load the bundled knowledge_bundle.json as a local application asset.

Validate it using verifyKnowledgeBundle before using it.

Save the validated data using:

    await saveOfflineBundle(bundle);

Restore it using:

    const bundle = await loadOfflineBundle();

### Online synchronization

After successful authentication:

    await syncOfflineBundle("http://localhost:8000");

Use the actual backend URL in production.

This fetches GET /knowledge with browser credentials and validates the bundle before saving it.

A failed synchronization preserves the previous valid bundle.

The checksum verifies content consistency. It is not a digital signature or proof of authenticity.

### Offline voice question handling

Pass the recognized question and selected language:

    const result = matchOfflineQuestion(question, language, bundle);

Supported languages: en, ta, kn.

Display the offline label, advice, follow-up question and supplied agricultural source when available.

Use result.speech_text for speech playback when local voice playback is available.

If result.status is unavailable, display its notice. Do not invent an answer.

For response_kind emergency_medical, prioritize the emergency notice.

### Manual crop and topic selection

    const topics = listOfflineTopics(bundle, language);

Display the localized crop name and category.

After the farmer selects a topic:

    const result = getOfflineTopicAdvice(
      selectedEntryId,
      language,
      bundle
    );

Manual selection makes all 18 records accessible.

Do not present a selected topic as a confirmed diagnosis.

## Offline mode rules

- Prefer online advisory services when connectivity is available.
- Use offline guidance when disconnected or explicitly selected.
- Do not use offline guidance to bypass authentication failures or replace a backend safety rejection.
- Use conservative matching and clarification for ambiguous questions.
- Label all offline responses clearly.
- Preserve source references and review status.
- Do not generate unsupported chemical recommendations.
- Do not invent live weather data.
- Do not create fake report IDs or claim offline responses were saved to the server.
- Do not store authentication tokens or private conversations in the knowledge cache.

Keyword matching and safety routing are limited and are not exhaustive.

## Frontend responsibilities

The frontend team must integrate:

- Offline and online status indicators.
- Browser app shell caching for disconnected page loading.
- Offline crop and topic selection interface.
- Voice recognition and playback using the voice team's components.
- Recovery when browser storage is unavailable.
- Actual browser testing with internet disconnected.

The offline module does not provide unrestricted Gemini functionality, fresh forecasts, new Google authentication or AI-generated PDF reports while disconnected.

## Running tests

From the repository root:

    node --test offline/test_offline_engine.mjs

## Verification

16/16 automated tests passed.

Tests cover multilingual matching, ambiguity, unsupported questions, checksum integrity, storage simulation, synchronization, failed sync recovery, topic selection and emergency routing.

Browser storage was simulated in automated tests. Full disconnected browser and voice integration remain frontend acceptance checks.

## Handover status

Offline data module complete and ready for frontend integration.
