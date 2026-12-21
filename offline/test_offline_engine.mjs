import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import {
  matchOfflineQuestion,
  verifyKnowledgeBundle,
  saveOfflineBundle,
  loadOfflineBundle,
  syncOfflineBundle
} from "./offline_engine.mjs";

const bundle = JSON.parse(readFileSync(
  new URL("./knowledge_bundle.json", import.meta.url), "utf8"
));

function memoryStorage() {
  const data = new Map();

  return {
    setItem: (key, value) => data.set(key, value),
    getItem: key => data.get(key) ?? null
  };
}

test("Knowledge bundle checksum", async () => {
  assert.equal(await verifyKnowledgeBundle(bundle), true);
});

test("All 18 multilingual records available", () => {
  assert.equal(bundle.entry_count, 18);

  for (const entry of bundle.entries) {
    for (const lang of ["en", "ta", "kn"]) {
      assert.ok(entry.offline_guidance[lang].advice);
    }
  }
});

for (const [language, script] of [
  ["en", /\p{Script=Latin}/u],
  ["ta", /\p{Script=Tamil}/u],
  ["kn", /\p{Script=Kannada}/u]
]) {
  test(language + " offline matching", () => {
    let successes = 0;

    for (const entry of bundle.entries) {
      const alias = entry.aliases[language][0];
      if (!alias) continue;

      const terms = entry.symptom_groups.flat()
        .filter(term => script.test(term));

      for (const symptom of terms) {
        const result = matchOfflineQuestion(
          alias + " " + symptom, language, bundle
        );

        if (result.status === "success") {
          assert.equal(result.entry_id, entry.id);
          assert.equal(result.language, language);
          assert.equal(result.report_eligible, false);
          assert.ok(result.speech_text);
          assert.ok(result.answer.sources[0].source_url);
          successes++;
          break;
        }
      }
    }

    assert.ok(successes > 0);
    console.log(language + " matched records:", successes);
  });
}

test("Unknown question rejected", () => {
  assert.equal(
    matchOfflineQuestion("What is Java?", "en", bundle).status,
    "unavailable"
  );
});

test("Ambiguous crop rejected", () => {
  assert.equal(
    matchOfflineQuestion("Tomato rice yellow leaves", "en", bundle).status,
    "unavailable"
  );
});

test("Chemical dosage and weather requests rejected", () => {
  for (const question of [
    "Tomato yellow leaves pesticide dosage",
    "Tomato yellow leaves weather forecast"
  ]) {
    assert.equal(
      matchOfflineQuestion(question, "en", bundle).status,
      "unavailable"
    );
  }
});

test("Modified bundle rejected", async () => {
  const changed = structuredClone(bundle);
  changed.entries[0].source_name = "Modified";

  assert.equal(await verifyKnowledgeBundle(changed), false);
});

test("Browser storage simulation", async () => {
  const storage = memoryStorage();

  assert.equal(await loadOfflineBundle(storage), null);
  await saveOfflineBundle(bundle, storage);

  const saved = await loadOfflineBundle(storage);
  assert.equal(saved.bundle_version, bundle.bundle_version);
});

test("Online synchronization", async () => {
  const storage = memoryStorage();

  await syncOfflineBundle("http://localhost:8000", storage,
    async (url, options) => {
      assert.equal(url, "http://localhost:8000/knowledge");
      assert.equal(options.credentials, "include");

      return new Response(JSON.stringify(bundle), { status: 200 });
    }
  );

  assert.ok(await loadOfflineBundle(storage));
});

test("Failed synchronization preserves previous bundle", async () => {
  const storage = memoryStorage();
  await saveOfflineBundle(bundle, storage);

  await assert.rejects(syncOfflineBundle(
    "http://localhost:8000",
    storage,
    async () => { throw new Error("Network unavailable"); }
  ));

  assert.ok(await loadOfflineBundle(storage));
});

import {
  listOfflineTopics,
  getOfflineTopicAdvice
} from "./offline_engine.mjs";

test("All 18 topics selectable in three languages", () => {
  for (const lang of ["en", "ta", "kn"]) {
    assert.equal(listOfflineTopics(bundle, lang).length, 18);
  }
});

test("All 54 localized topic responses accessible", () => {
  let total = 0;

  for (const entry of bundle.entries) {
    for (const lang of ["en", "ta", "kn"]) {
      const result = getOfflineTopicAdvice(entry.id, lang, bundle);

      assert.equal(result.status, "success");
      assert.equal(result.entry_id, entry.id);
      assert.equal(result.language, lang);
      assert.equal(result.report_eligible, false);
      assert.ok(result.speech_text);

      total++;
    }
  }

  assert.equal(total, 54);
});

test("Unknown topic rejected", () => {
  assert.equal(
    getOfflineTopicAdvice("unknown", "en", bundle).status,
    "unavailable"
  );
});

test("Suspected poisoning redirects to medical help", () => {
  const result = matchOfflineQuestion(
    "I swallowed pesticide", "en", bundle
  );

  assert.equal(result.response_kind, "emergency_medical");
  assert.equal(result.report_eligible, false);
  assert.ok(result.emergency_response);
});
