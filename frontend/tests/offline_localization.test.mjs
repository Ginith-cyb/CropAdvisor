import { readFileSync } from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";

import {
  getOfflineEmergencyResponse,
  getOfflineNotice,
  getOfflineTopicAdvice,
  listOfflineTopics,
  matchOfflineQuestion
} from "../../offline/offline_engine.mjs";

const bundle = JSON.parse(
  readFileSync(new URL("../../offline/knowledge_bundle.json", import.meta.url), "utf8")
);

function resolveHistoryItem(item, language) {
  if (!item || item.role === "user") return item;
  if (item.kind === "offline_record" && item.record_id) {
    return {
      ...getOfflineTopicAdvice(item.record_id, language, bundle),
      entry_id: item.entry_id,
      record_id: item.record_id,
      role: "assistant"
    };
  }
  if (item.kind === "offline_notice" && item.routing_status) {
    return {
      ...getOfflineNotice(language, item.routing_status),
      entry_id: item.entry_id,
      role: "assistant"
    };
  }
  if (item.kind === "offline_emergency") {
    return {
      ...getOfflineEmergencyResponse(language),
      entry_id: item.entry_id,
      role: "assistant"
    };
  }
  return item;
}

test("switching EN -> TA -> KN -> EN updates advisory, follow-up, and speech_text from stable record_id", () => {
  const userMsg = { entry_id: "offline-topic-u-1", role: "user", content: "brinjal — pest_control" };
  const botMsg = { entry_id: "offline-topic-a-brinjal_pest_001-2", role: "assistant", kind: "offline_record", record_id: "brinjal_pest_001" };
  const entry = bundle.entries.find((e) => e.id === "brinjal_pest_001");

  for (const lang of ["en", "ta", "kn", "en"]) {
    const resolvedUser = resolveHistoryItem(userMsg, lang);
    const resolvedBot = resolveHistoryItem(botMsg, lang);

    // Original user message must remain untouched
    assert.equal(resolvedUser.content, "brinjal — pest_control");

    // Unique message ID preserved while record content switches cleanly
    assert.equal(resolvedBot.entry_id, "offline-topic-a-brinjal_pest_001-2");
    assert.equal(resolvedBot.record_id, "brinjal_pest_001");
    assert.equal(resolvedBot.language, lang);
    assert.equal(resolvedBot.answer.language, lang);
    assert.equal(resolvedBot.answer.advice, entry.offline_guidance[lang].advice);
    assert.equal(resolvedBot.answer.follow_up_question, entry.offline_guidance[lang].follow_up_question);
    assert.equal(
      resolvedBot.speech_text,
      `${entry.offline_guidance[lang].advice} ${entry.offline_guidance[lang].follow_up_question}`
    );
  }
});

test("all 18 offline topics return accurate localized content across EN, TA, and KN", () => {
  for (const lang of ["en", "ta", "kn"]) {
    const topics = listOfflineTopics(bundle, lang);
    assert.equal(topics.length, 18);
    for (const topic of topics) {
      const advice = getOfflineTopicAdvice(topic.entry_id, lang, bundle);
      const raw = bundle.entries.find((e) => e.id === topic.entry_id);
      assert.equal(advice.status, "success");
      assert.equal(advice.language, lang);
      assert.equal(advice.answer.advice, raw.offline_guidance[lang].advice);
      assert.equal(advice.answer.follow_up_question, raw.offline_guidance[lang].follow_up_question);
      assert.equal(advice.report_eligible, false);
    }
  }
});

test("voice/text matched offline questions localize consistently in EN, TA, and KN", () => {
  const cases = [
    { lang: "en", query: "brinjal fruit holes", expectedId: "brinjal_pest_001" },
    { lang: "ta", query: "கத்தரிக்காய் காய்களில் துளைகள்", expectedId: "brinjal_pest_001" },
    { lang: "kn", query: "ಬದನೆಕಾಯಿ ಕಾಯಿಗಳಲ್ಲಿ ರಂಧ್ರಗಳು", expectedId: "brinjal_pest_001" }
  ];

  for (const c of cases) {
    const res = matchOfflineQuestion(c.query, c.lang, bundle);
    assert.equal(res.status, "success");
    assert.equal(res.entry_id, c.expectedId);
    assert.equal(res.language, c.lang);
    assert.equal(
      res.answer.advice,
      bundle.entries.find((e) => e.id === c.expectedId).offline_guidance[c.lang].advice
    );
  }
});

test("unsupported offline questions use static localized notices without fabricating translations", () => {
  const enNotice = getOfflineNotice("en", "clarification_required");
  const taNotice = getOfflineNotice("ta", "clarification_required");
  const knNotice = getOfflineNotice("kn", "clarification_required");

  assert.equal(enNotice.language, "en");
  assert.equal(taNotice.language, "ta");
  assert.equal(knNotice.language, "kn");
  assert.notEqual(enNotice.speech_text, taNotice.speech_text);
  assert.notEqual(taNotice.speech_text, knNotice.speech_text);
});

test("switching EN -> TA -> KN -> EN updates emergency referral and speech_text while keeping user message", () => {
  const userMsg = {
    entry_id: "offline-u-1",
    role: "user",
    content: "I accidentally swallowed pesticide."
  };
  const emergencyMsg = {
    entry_id: "offline-a-2",
    role: "assistant",
    kind: "offline_emergency"
  };

  for (const lang of ["en", "ta", "kn", "en"]) {
    const resolvedUser = resolveHistoryItem(userMsg, lang);
    const resolvedEmergency = resolveHistoryItem(emergencyMsg, lang);

    assert.equal(resolvedUser.content, "I accidentally swallowed pesticide.");
    assert.equal(resolvedEmergency.entry_id, "offline-a-2");
    assert.equal(resolvedEmergency.status, "unavailable");
    assert.equal(resolvedEmergency.response_kind, "emergency_medical");
    assert.equal(resolvedEmergency.routing_status, "emergency_medical");
    assert.equal(resolvedEmergency.report_eligible, false);
    assert.equal(resolvedEmergency.language, lang);
    assert.equal(resolvedEmergency.emergency_response.language, lang);
    assert.equal(resolvedEmergency.speech_text, resolvedEmergency.emergency_response.advice);
    assert.doesNotMatch(resolvedEmergency.speech_text, /\?\?/);
  }
});
