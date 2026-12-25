import { readFileSync } from "node:fs";
import test from "node:test";
import assert from "node:assert/strict";

import { splitTextForTts } from "../src/services/ttsChunker.js";
import { createTtsPlaybackController } from "../src/services/ttsPlayer.js";

const bundle = JSON.parse(
  readFileSync(new URL("../../offline/knowledge_bundle.json", import.meta.url), "utf8")
);

test("splitTextForTts handles empty and punctuation-only input", () => {
  assert.deepEqual(splitTextForTts("", "en"), []);
  assert.deepEqual(splitTextForTts("   \n\t  ", "ta"), []);
  assert.deepEqual(splitTextForTts("... ! ?", "kn"), []);
});

test("splitTextForTts preserves English abbreviations, decimals, order, and chunk limits", () => {
  const text =
    "Dr. Kumar recommends 2.5 ml per liter of neem oil. Inspect tomato leaves carefully for yellow spots and check soil drainage around the base! Remove severely infected leaves promptly. Monitor neighboring plants over the next 3 days to prevent spread.";
  const chunks = splitTextForTts(text, "en");
  assert.ok(chunks.length >= 2, `Expected >=2 chunks, got ${chunks.length}`);
  assert.ok(chunks[0].startsWith("Dr. Kumar recommends 2.5 ml"));
  for (const chunk of chunks) {
    assert.ok(chunk.length <= 250, `Chunk too long (${chunk.length}): ${chunk}`);
  }
  assert.equal(
    chunks.join(" ").replace(/\s+/g, " ").trim(),
    text.replace(/\s+/g, " ").trim()
  );
});

test("splitTextForTts preserves Tamil Unicode words and sentence order", () => {
  const text =
    "இது சேமிக்கப்பட்ட கண்காணிப்பு வழிகாட்டுதல் மட்டுமே. நோய் உறுதி செய்யப்படவில்லை. பாதிக்கப்பட்ட தளிர்களிலும் காய்களிலும் புழுக்கள் உள்ளனவா என்று பாருங்கள். சிகிச்சை முறையைத் தேர்ந்தெடுக்கும் முன் உள்ளூர் வேளாண் நிபுணரின் ஆலோசனையைப் பெறுங்கள். வயலைப் பரிசோதித்தபோது என்ன கவனித்தீர்கள்?";
  const chunks = splitTextForTts(text, "ta");
  assert.ok(chunks.length >= 2);
  for (const chunk of chunks) {
    assert.ok(chunk.length <= 250);
    // Ensure chunk does not start with a Tamil combining vowel/virama sign
    assert.doesNotMatch(chunk, /^[\u0B82\u0BBE-\u0BCD\u0BD7]/u);
  }
  assert.equal(chunks.join(" "), text);
});

test("splitTextForTts preserves Kannada Unicode words and sentence order", () => {
  const text =
    "ಇದು ಸಂಗ್ರಹಿಸಿದ ಪರಿಶೀಲನಾ ಮಾರ್ಗದರ್ಶನ ಮಾತ್ರ. ರೋಗವನ್ನು ಖಚಿತಪಡಿಸಿಲ್ಲ. ಹಾನಿಯಾದ ಚಿಗುರುಗಳು ಮತ್ತು ಕಾಯಿಗಳಲ್ಲಿ ಹುಳುಗಳ ಗುರುತುಗಳಿವೆಯೇ ನೋಡಿ. ಚಿಕಿತ್ಸಾ ಕ್ರಮ ಆಯ್ಕೆ ಮಾಡುವ ಮೊದಲು ಸ್ಥಳೀಯ ಕೃಷಿ ತಜ್ಞರ ಸಲಹೆ ಪಡೆಯಿರಿ. ಹೊಲವನ್ನು ಪರಿಶೀಲಿಸಿದಾಗ ಏನು ಗಮನಿಸಿದಿರಿ?";
  const chunks = splitTextForTts(text, "kn");
  assert.ok(chunks.length >= 2);
  for (const chunk of chunks) {
    assert.ok(chunk.length <= 250);
    // Ensure chunk does not start with a Kannada combining vowel/virama sign
    assert.doesNotMatch(chunk, /^[\u0C82\u0C83\u0CBE-\u0CCD\u0CD5\u0CD6]/u);
  }
  assert.equal(chunks.join(" "), text);
});

test("splitTextForTts splits oversized unpunctuated sentences on word boundaries", () => {
  const words = Array.from({ length: 45 }, (_, i) => `word${i + 1}`);
  const text = words.join(" ");
  const chunks = splitTextForTts(text, "en", { maxChars: 160, hardMaxChars: 180 });
  assert.ok(chunks.length >= 2);
  for (const chunk of chunks) {
    assert.ok(chunk.length <= 160, `Expected <=160, got ${chunk.length}`);
  }
  assert.equal(chunks.join(" "), text);
});

function makeMockAudioFactory({ playDelayMs = 5, durationMs = 25, failOnPlay = false } = {}) {
  const created = [];
  const createAudio = (url) => {
    const audio = {
      url,
      paused: true,
      onended: null,
      onerror: null,
      onplaying: null,
      _timers: [],
      removeAttribute() {},
      load() {},
      pause() {
        this.paused = true;
        for (const t of this._timers) clearTimeout(t);
        this._timers = [];
      },
      play() {
        if (failOnPlay) {
          return Promise.reject(Object.assign(new Error("Autoplay blocked"), { name: "NotAllowedError" }));
        }
        return new Promise((resolve) => {
          const t1 = setTimeout(() => {
            this.paused = false;
            if (this.onplaying) this.onplaying();
            resolve();
            const t2 = setTimeout(() => {
              this.paused = true;
              if (this.onended) this.onended();
            }, durationMs);
            this._timers.push(t2);
          }, playDelayMs);
          this._timers.push(t1);
        });
      }
    };
    created.push(audio);
    return audio;
  };
  return { createAudio, created };
}

test("playback controller streams chunk 0 immediately, prefetches next with max 1 in flight, and revokes URLs", async () => {
  const states = [];
  const synthCalls = [];
  let inFlight = 0;
  let maxInFlight = 0;
  const createdUrls = [];
  const revokedUrls = [];

  const synthesize = async (chunk, lang, mode, { signal }) => {
    inFlight += 1;
    maxInFlight = Math.max(maxInFlight, inFlight);
    synthCalls.push({ chunk, lang, mode });
    try {
      await new Promise((r, rej) => {
        const t = setTimeout(r, 15);
        signal.addEventListener("abort", () => {
          clearTimeout(t);
          rej(Object.assign(new Error("Aborted"), { name: "AbortError" }));
        });
      });
      return {
        blob: { text: chunk },
        engine: "mms-tts",
        fallbackUsed: true,
        fallbackReason: "missing_api_key"
      };
    } finally {
      inFlight -= 1;
    }
  };

  const { createAudio } = makeMockAudioFactory({ playDelayMs: 5, durationMs: 30 });

  const controller = createTtsPlaybackController({
    synthesize,
    onStateChange: (s) => states.push(s),
    createObjectUrl: (blob) => {
      const url = `blob:mock/${createdUrls.length}`;
      createdUrls.push({ url, blob });
      return url;
    },
    revokeObjectUrl: (url) => revokedUrls.push(url),
    createAudio,
    chunkConfig: { firstChunkMaxChars: 80, maxChars: 100, minChars: 10, hardMaxChars: 120 }
  });

  const text =
    "First sentence is long enough to start quickly. Second sentence plays next seamlessly. Third sentence completes the advice.";
  await controller.play("msg-1", text, "en");

  assert.equal(maxInFlight, 1, "Must keep at most 1 synthesis request in flight");
  assert.ok(synthCalls.length >= 2);
  assert.equal(createdUrls.length, synthCalls.length);
  assert.equal(revokedUrls.length, createdUrls.length, "All blob URLs must be revoked");

  // Verify state transitions: starts with generating, never speaking before audio plays, ends with completed
  assert.equal(states[0].state, "generating");
  const firstSpeakingIdx = states.findIndex((s) => s.state === "speaking");
  assert.ok(firstSpeakingIdx > 0);
  assert.equal(states[states.length - 1].state, "completed");

  // Replay after completion must work cleanly
  await controller.play("msg-1", "Short replay.", "en");
  assert.equal(states[states.length - 1].state, "completed");
});

test("playback controller cancels in-flight fetch, revokes URLs, and stops cleanly on stop()", async () => {
  const states = [];
  let abortedCount = 0;
  const revokedUrls = [];

  const synthesize = async (chunk, _lang, _mode, { signal }) => {
    return new Promise((resolve, reject) => {
      const t = setTimeout(() => {
        resolve({ blob: { text: chunk }, engine: "mms-tts", fallbackUsed: true });
      }, 200);
      signal.addEventListener("abort", () => {
        clearTimeout(t);
        abortedCount += 1;
        reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
      });
    });
  };

  const { createAudio } = makeMockAudioFactory();
  const controller = createTtsPlaybackController({
    synthesize,
    onStateChange: (s) => states.push(s),
    createObjectUrl: () => "blob:mock/stop",
    revokeObjectUrl: (url) => revokedUrls.push(url),
    createAudio
  });

  const playPromise = controller.play("msg-2", "This will be cancelled while generating.", "en");
  await new Promise((r) => setTimeout(r, 20));
  controller.stop();
  await playPromise;

  assert.equal(abortedCount, 1);
  assert.ok(states.some((s) => s.state === "stopping"));
  assert.equal(states[states.length - 1].state, "idle");
  assert.ok(!states.some((s) => s.state === "speaking"), "Must never enter speaking after abort");
});

test("playback controller surfaces synthesis errors and prevents duplicate play for same active entry", async () => {
  const states = [];
  let callCount = 0;

  const synthesize = async () => {
    callCount += 1;
    await new Promise((r) => setTimeout(r, 20));
    throw new Error("Offline neural TTS synthesis timed out.");
  };

  const { createAudio } = makeMockAudioFactory();
  const controller = createTtsPlaybackController({
    synthesize,
    onStateChange: (s) => states.push(s),
    createObjectUrl: () => "blob:mock/err",
    revokeObjectUrl: () => {},
    createAudio
  });

  const p1 = controller.play("msg-3", "Test error handling.", "ta");
  const p2 = controller.play("msg-3", "Test error handling.", "ta"); // Duplicate trigger
  await Promise.all([p1, p2]);

  assert.equal(callCount, 1, "Duplicate play for same active entry must be ignored");
  const last = states[states.length - 1];
  assert.equal(last.state, "error");
  assert.equal(last.error, "Offline neural TTS synthesis timed out.");
  assert.ok(!states.some((s) => s.state === "speaking"));
});

test("splitTextForTts chunks longest offline EN/TA/KN records within timeout-safe 160-char bounds", () => {
  const targets = {
    en: "rice_pest_001",
    ta: "groundnut_disease_001",
    kn: "groundnut_disease_001"
  };

  for (const [lang, recordId] of Object.entries(targets)) {
    const entry = bundle.entries.find((e) => e.id === recordId);
    assert.ok(entry, `Missing record ${recordId}`);
    const g = entry.offline_guidance[lang];
    const full = `${g.advice} ${g.follow_up_question}`.trim();
    const chunks = splitTextForTts(full, lang);
    assert.ok(chunks.length >= 2, `Expected >=2 chunks for ${lang} ${recordId}`);
    for (const chunk of chunks) {
      assert.ok(chunk.length <= 160, `Chunk exceeded 160 chars for ${lang}: ${chunk.length}`);
    }
    assert.equal(chunks.join(" "), full);
  }
});

test("playback controller passes explicit offline mode on every chunk and aborts prefetch on playback error", async () => {
  const states = [];
  const modesSeen = [];
  let prefetchAborted = false;

  const synthesize = async (chunk, lang, mode, { signal }) => {
    modesSeen.push({ chunkLen: chunk.length, lang, mode });
    if (modesSeen.length === 2) {
      return new Promise((resolve, reject) => {
        const t = setTimeout(() => resolve({ blob: { text: chunk }, engine: "mms-tts" }), 200);
        signal.addEventListener("abort", () => {
          clearTimeout(t);
          prefetchAborted = true;
          reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
        });
      });
    }
    return { blob: { text: chunk }, engine: "mms-tts", fallbackUsed: false };
  };

  const createAudio = () => ({
    paused: true,
    ended: false,
    onended: null,
    onerror: null,
    onplaying: null,
    removeAttribute() {},
    load() {},
    pause() {
      this.paused = true;
    },
    play() {
      return new Promise((resolve) => {
        setTimeout(() => {
          this.paused = false;
          if (this.onplaying) this.onplaying();
          resolve();
          setTimeout(() => {
            if (this.onerror) this.onerror();
          }, 15);
        }, 5);
      });
    }
  });

  const controller = createTtsPlaybackController({
    synthesize,
    onStateChange: (s) => states.push(s),
    createObjectUrl: () => "blob:mock/offline",
    revokeObjectUrl: () => {},
    createAudio
  });

  const taText = bundle.entries.find((e) => e.id === "groundnut_disease_001").offline_guidance.ta.advice;
  await controller.play("offline-rec-1", taText, "ta", { mode: "offline" });

  assert.ok(modesSeen.length >= 2);
  assert.ok(modesSeen.every((m) => m.mode === "offline" && m.lang === "ta"));
  assert.equal(prefetchAborted, true, "In-flight prefetch must be aborted when current chunk fails");
  assert.equal(states[states.length - 1].state, "error");
});

test("playback controller leaves speaking state on chunk 2 timeout error", async () => {
  const states = [];
  let calls = 0;

  const synthesize = async (chunk) => {
    calls += 1;
    if (calls === 2) {
      throw new Error("Offline neural TTS synthesis timed out.");
    }
    return { blob: { text: chunk }, engine: "mms-tts", fallbackUsed: false };
  };

  const { createAudio } = makeMockAudioFactory({ playDelayMs: 5, durationMs: 25 });
  const controller = createTtsPlaybackController({
    synthesize,
    onStateChange: (s) => states.push(s),
    createObjectUrl: () => "blob:mock/timeout",
    revokeObjectUrl: () => {},
    createAudio
  });

  const knEntry = bundle.entries.find((e) => e.id === "groundnut_disease_001").offline_guidance.kn;
  await controller.play("offline-kn-1", `${knEntry.advice} ${knEntry.follow_up_question}`, "kn", {
    mode: "offline"
  });

  assert.ok(states.some((s) => s.state === "speaking"), "Chunk 0 should have played");
  const last = states[states.length - 1];
  assert.equal(last.state, "error");
  assert.equal(last.entryId, null);
  assert.equal(last.error, "Offline neural TTS synthesis timed out.");
});

test("playback controller cancels previous audio when language changes for same entry", async () => {
  const states = [];
  const calls = [];
  let firstAborted = false;

  const synthesize = async (chunk, lang, mode, { signal }) => {
    calls.push({ lang, mode });
    if (calls.length === 1) {
      return new Promise((resolve, reject) => {
        const t = setTimeout(() => resolve({ blob: { text: chunk }, engine: "mms-tts" }), 200);
        signal.addEventListener("abort", () => {
          clearTimeout(t);
          firstAborted = true;
          reject(Object.assign(new Error("Aborted"), { name: "AbortError" }));
        });
      });
    }
    return { blob: { text: chunk }, engine: "mms-tts", fallbackUsed: false };
  };

  const { createAudio } = makeMockAudioFactory({ playDelayMs: 2, durationMs: 10 });
  const controller = createTtsPlaybackController({
    synthesize,
    onStateChange: (s) => states.push(s),
    createObjectUrl: () => "blob:mock/langswitch",
    revokeObjectUrl: () => {},
    createAudio
  });

  const p1 = controller.play("rec-1", "English guidance text.", "en", { mode: "offline" });
  await new Promise((r) => setTimeout(r, 15));
  const p2 = controller.play("rec-1", "வணக்கம்.", "ta", { mode: "offline" });
  await Promise.all([p1, p2]);

  assert.equal(firstAborted, true);
  assert.deepEqual(calls.map((c) => c.lang), ["en", "ta"]);
  assert.equal(states[states.length - 1].state, "completed");
});
