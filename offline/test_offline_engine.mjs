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
  EMERGENCY_LOCALIZATION_REVIEW_STATUS,
  EMERGENCY_REFERENCE_URL,
  getOfflineEmergencyResponse,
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

  assert.equal(result.status, "unavailable");
  assert.equal(result.response_kind, "emergency_medical");
  assert.equal(result.routing_status, "emergency_medical");
  assert.equal(result.report_eligible, false);
  assert.ok(result.emergency_response);
  assert.equal(result.speech_text, result.emergency_response.advice);
});

test("Multilingual pesticide ingestion, inhalation, eye, and skin exposures trigger emergency routing", () => {
  const cases = [
    // Required ingestion examples
    { lang: "en", text: "I accidentally swallowed pesticide." },
    { lang: "ta", text: "நான் பூச்சிக்கொல்லியை தவறுதலாக குடித்துவிட்டேன்." },
    { lang: "kn", text: "ನಾನು ತಪ್ಪಾಗಿ ಕೀಟನಾಶಕವನ್ನು ಕುಡಿದಿದ್ದೇನೆ." },
    // Spoken/inflected and exposure-route variants
    { lang: "en", text: "I inhaled chemical spray fumes and feel dizzy." },
    { lang: "en", text: "Pesticide splashed into my eyes." },
    { lang: "en", text: "Herbicide spilled on my skin and hands." },
    { lang: "en", text: "I did not mean to drink pesticide in my tomato field." },
    { lang: "ta", text: "ரசாயன புகை சுவாசித்துவிட்டேன் மூச்சு திணறுகிறது" },
    { lang: "ta", text: "பூச்சிமருந்து கண்ணில் பட்டது எரிகிறது" },
    { lang: "ta", text: "களைக்கொல்லி தோலில் பட்டது" },
    { lang: "ta", text: "தக்காளி வயலில் பூச்சிக்கொல்லி குடிக்கவில்லை ஆனால் தம்பி குடித்துவிட்டான்" },
    { lang: "kn", text: "ರಾಸಾಯನಿಕ ಹೊಗೆ ಉಸಿರಾಡಿದ್ದೇನೆ ಉಸಿರಾಟದ ತೊಂದರೆ" },
    { lang: "kn", text: "ಕೀಟನಾಶಕ ಕಣ್ಣಿಗೆ ಬಿತ್ತು ಉರಿಯುತ್ತಿದೆ" },
    { lang: "kn", text: "ಕಳೆನಾಶಕ ಚರ್ಮದ ಮೇಲೆ ಚೆಲ್ಲಿದೆ" },
    { lang: "kn", text: "ಟೊಮೆಟೊ ಹೊಲದಲ್ಲಿ ಕೀಟನಾಶಕ ವಿಷಬಾಧೆ ಆಗಿದೆ" }
  ];

  const expectedScripts = {
    en: /\p{Script=Latin}/u,
    ta: /\p{Script=Tamil}/u,
    kn: /\p{Script=Kannada}/u
  };

  for (const c of cases) {
    const res = matchOfflineQuestion(c.text, c.lang, bundle);
    assert.equal(res.status, "unavailable", `Expected unavailable for: ${c.text}`);
    assert.equal(res.response_kind, "emergency_medical", `Expected emergency_medical for: ${c.text}`);
    assert.equal(res.routing_status, "emergency_medical", `Expected emergency_medical routing for: ${c.text}`);
    assert.equal(res.report_eligible, false);
    assert.equal(res.language, c.lang);
    assert.equal(res.emergency_response.language, c.lang);
    assert.equal(res.speech_text, res.emergency_response.advice);
    assert.equal(res.emergency_response.reference_url, EMERGENCY_REFERENCE_URL);
    assert.equal(
      res.emergency_response.localization_review_status,
      EMERGENCY_LOCALIZATION_REVIEW_STATUS
    );
    assert.doesNotMatch(res.emergency_response.advice, /\?\?/, `Corrupted placeholder in ${c.lang} emergency`);
    assert.match(res.emergency_response.advice, expectedScripts[c.lang]);
    assert.equal(res.answer, undefined);
  }
});

test("Emergency routing works even when knowledge bundle is missing or invalid", () => {
  const missingBundles = [null, undefined, {}, { schema_version: 1, entries: [] }];
  const inputs = [
    ["en", "I accidentally swallowed pesticide."],
    ["ta", "நான் பூச்சிக்கொல்லியை தவறுதலாக குடித்துவிட்டேன்."],
    ["kn", "ನಾನು ತಪ್ಪಾಗಿ ಕೀಟನಾಶಕವನ್ನು ಕುಡಿದಿದ್ದೇನೆ."]
  ];

  for (const badBundle of missingBundles) {
    for (const [lang, text] of inputs) {
      const res = matchOfflineQuestion(text, lang, badBundle);
      assert.equal(res.status, "unavailable");
      assert.equal(res.response_kind, "emergency_medical");
      assert.equal(res.routing_status, "emergency_medical");
      assert.equal(res.report_eligible, false);
      assert.equal(res.language, lang);
      assert.equal(res.speech_text, getOfflineEmergencyResponse(lang).speech_text);
    }
  }
});

test("Ordinary pesticide farming questions and question-mark inputs do not trigger emergency routing", () => {
  const nonEmergencies = [
    ["en", "Tomato yellow leaves pesticide dosage"],
    ["en", "Which pesticide should I spray for aphids on brinjal?"],
    ["en", "How to store insecticide safely on my farm?"],
    ["en", "Tomato leaves turning brown after chemical spray"],
    ["ta", "தக்காளி பூச்சிக்கொல்லி அளவு என்ன?"],
    ["ta", "நெல் பயிருக்கு பூச்சிமருந்து எப்போது தெளிக்க வேண்டும்?"],
    ["kn", "ಟೊಮೆಟೊ ಕೀಟನಾಶಕ ಪ್ರಮಾಣ ಎಷ್ಟು?"],
    ["kn", "ಭತ್ತಕ್ಕೆ ಕೀಟನಾಶಕ ಯಾವಾಗ ಸಿಂಪಡಿಸಬೇಕು?"],
    ["en", "????"],
    ["ta", "?????"],
    ["kn", "???"]
  ];

  for (const [lang, text] of nonEmergencies) {
    const res = matchOfflineQuestion(text, lang, bundle);
    assert.notEqual(
      res.response_kind,
      "emergency_medical",
      `False positive emergency for [${lang}]: ${text}`
    );
    assert.equal(res.status, "unavailable");
    assert.equal(res.report_eligible, false);
  }
});


test("Known plural symptom variants match safely", () => {
  for (const question of [
    "Rice leafhopper",
    "Rice leafhoppers",
    "There are leafhoppers on my rice plants."
  ]) {
    const result = matchOfflineQuestion(question, "en", bundle);
    assert.equal(result.status, "success");
    assert.equal(result.entry_id, "rice_pest_001");
    assert.equal(result.report_eligible, false);
  }

  const restricted = matchOfflineQuestion(
    "Rice leafhoppers pesticide dosage", "en", bundle
  );

  assert.equal(restricted.status, "unavailable");
  assert.equal(restricted.routing_status, "online_guidance_required");
});
