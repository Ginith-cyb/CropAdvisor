/**
 * Language-aware, Unicode-safe sentence chunker for multilingual TTS (EN, TA, KN).
 *
 * Splits long advisory responses into short, speakable segments (~150-220 chars)
 * so first-chunk playback starts quickly, subsequent chunks prefetch while playing,
 * and CPU-bound MMS-TTS inference stays well below worker timeouts.
 */

export const DEFAULT_TTS_CHUNK_CONFIG = Object.freeze({
  firstChunkMinChars: 35,
  firstChunkMaxChars: 120,
  maxChars: 160,
  minChars: 25,
  hardMaxChars: 180
});

const SUPPORTED_LOCALES = {
  en: "en",
  ta: "ta",
  kn: "kn"
};

const ABBREVIATION_END_RE =
  /(?:^|[\s(])(?:Dr|Mr|Mrs|Ms|Prof|Sr|Jr|St|vs|etc|eg|ie|e\.g|i\.e|Fig|No|approx|kg|gm|mg|ml|ha|cm|mm|km|[A-Z])\.$/i;

const LIST_NUMBER_ONLY_RE = /^\d+\.$/;
const SPEAKABLE_CONTENT_RE = /[\p{L}\p{N}]/u;

function normalizeLocale(language) {
  const code = String(language || "en").trim().toLowerCase();
  return SUPPORTED_LOCALES[code] || "en";
}

function clampInt(value, fallback, min, max) {
  const parsed = Number.parseInt(String(value ?? ""), 10);
  if (!Number.isFinite(parsed)) return fallback;
  return Math.min(max, Math.max(min, parsed));
}

export function resolveTtsChunkConfig(overrides = {}) {
  const maxChars = clampInt(
    overrides.maxChars,
    DEFAULT_TTS_CHUNK_CONFIG.maxChars,
    100,
    400
  );
  const firstChunkMaxChars = clampInt(
    overrides.firstChunkMaxChars,
    DEFAULT_TTS_CHUNK_CONFIG.firstChunkMaxChars,
    80,
    maxChars
  );
  const firstChunkMinChars = clampInt(
    overrides.firstChunkMinChars,
    DEFAULT_TTS_CHUNK_CONFIG.firstChunkMinChars,
    10,
    firstChunkMaxChars
  );
  const minChars = clampInt(
    overrides.minChars,
    DEFAULT_TTS_CHUNK_CONFIG.minChars,
    1,
    Math.min(80, maxChars)
  );
  const hardMaxChars = clampInt(
    overrides.hardMaxChars,
    Math.max(maxChars + 20, DEFAULT_TTS_CHUNK_CONFIG.hardMaxChars),
    maxChars,
    450
  );
  return {
    firstChunkMinChars,
    firstChunkMaxChars,
    maxChars,
    minChars,
    hardMaxChars
  };
}

/**
 * Clean light markdown artifacts and normalize whitespace without corrupting Unicode scripts.
 */
export function normalizeTextForSpeech(text) {
  if (typeof text !== "string") return "";
  return text
    .replace(/\r\n?/g, "\n")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/(^|\n)\s{0,3}#{1,6}\s+/g, "$1")
    .replace(/(^|\n)\s*[-*•]\s+/g, "$1")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

function splitParagraphWithSegmenter(paragraph, locale) {
  if (typeof Intl !== "undefined" && typeof Intl.Segmenter === "function") {
    const segmenter = new Intl.Segmenter(locale, { granularity: "sentence" });
    const rawSegments = [];
    for (const part of segmenter.segment(paragraph)) {
      const s = part.segment.trim();
      if (s) rawSegments.push(s);
    }
    return rawSegments;
  }

  // Fallback regex sentence splitter for runtimes without Intl.Segmenter
  const matches = paragraph.match(/[^.!?।\u0964\u0965…]+(?:[.!?।\u0964\u0965…]+|$)/g);
  return (matches || [paragraph]).map((s) => s.trim()).filter(Boolean);
}

function splitDandaBoundaries(segment) {
  // Ensure Devanagari/Indic danda & double danda also split cleanly if Segmenter kept them together
  const parts = segment.split(/(?<=[।\u0964\u0965])\s+/u);
  return parts.map((p) => p.trim()).filter(Boolean);
}

function mergeFalseSentenceBreaks(segments) {
  const merged = [];
  for (const seg of segments) {
    if (merged.length === 0) {
      merged.push(seg);
      continue;
    }
    const prev = merged[merged.length - 1];
    if (ABBREVIATION_END_RE.test(prev) || LIST_NUMBER_ONLY_RE.test(prev)) {
      merged[merged.length - 1] = `${prev} ${seg}`;
    } else {
      merged.push(seg);
    }
  }
  return merged;
}

function splitGraphemeClusters(str, locale) {
  if (typeof Intl !== "undefined" && typeof Intl.Segmenter === "function") {
    const seg = new Intl.Segmenter(locale, { granularity: "grapheme" });
    return Array.from(seg.segment(str), (item) => item.segment);
  }
  return Array.from(str);
}

function packTokens(tokens, separator, maxChars, locale) {
  const out = [];
  let current = "";

  for (const token of tokens) {
    const clean = token.trim();
    if (!clean) continue;

    if (!current) {
      if (clean.length <= maxChars) {
        current = clean;
      } else {
        // Token alone exceeds maxChars: split safely on grapheme boundaries
        const clusters = splitGraphemeClusters(clean, locale);
        let piece = "";
        for (const ch of clusters) {
          if (piece && piece.length + ch.length > maxChars) {
            out.push(piece);
            piece = ch;
          } else {
            piece += ch;
          }
        }
        if (piece) current = piece;
      }
      continue;
    }

    const candidate = `${current}${separator}${clean}`;
    if (candidate.length <= maxChars) {
      current = candidate;
    } else {
      out.push(current);
      if (clean.length <= maxChars) {
        current = clean;
      } else {
        const clusters = splitGraphemeClusters(clean, locale);
        let piece = "";
        for (const ch of clusters) {
          if (piece && piece.length + ch.length > maxChars) {
            out.push(piece);
            piece = ch;
          } else {
            piece += ch;
          }
        }
        current = piece;
      }
    }
  }

  if (current) out.push(current);
  return out;
}

/**
 * Split an oversized single sentence at clause punctuation or word boundaries.
 */
function splitOversizedSentence(sentence, maxChars, locale) {
  if (sentence.length <= maxChars) return [sentence];

  // Try clause delimiters followed by whitespace (avoids splitting numbers like 1,000)
  const clauses = sentence
    .split(/(?<=[,;:\u2014\u2013])\s+/u)
    .map((c) => c.trim())
    .filter(Boolean);

  if (clauses.length > 1) {
    const packed = [];
    let current = "";
    for (const clause of clauses) {
      if (clause.length > maxChars) {
        if (current) {
          packed.push(current);
          current = "";
        }
        const wordChunks = packTokens(clause.split(/\s+/), " ", maxChars, locale);
        packed.push(...wordChunks);
        continue;
      }
      if (!current) {
        current = clause;
      } else if (`${current} ${clause}`.length <= maxChars) {
        current = `${current} ${clause}`;
      } else {
        packed.push(current);
        current = clause;
      }
    }
    if (current) packed.push(current);
    return packed;
  }

  return packTokens(sentence.split(/\s+/), " ", maxChars, locale);
}

/**
 * Split response text into ordered, language-aware, Unicode-safe TTS chunks.
 */
export function splitTextForTts(text, language = "en", options = {}) {
  const cleaned = normalizeTextForSpeech(text);
  if (!cleaned || !SPEAKABLE_CONTENT_RE.test(cleaned)) {
    return [];
  }

  const locale = normalizeLocale(language);
  const cfg = resolveTtsChunkConfig(options);

  const paragraphs = cleaned
    .split(/\n+/)
    .map((p) => p.trim())
    .filter(Boolean);

  const sentences = [];
  for (const para of paragraphs) {
    const segs = splitParagraphWithSegmenter(para, locale)
      .flatMap(splitDandaBoundaries);
    const merged = mergeFalseSentenceBreaks(segs);
    for (const s of merged) {
      if (s.length <= cfg.maxChars) {
        sentences.push(s);
      } else {
        sentences.push(...splitOversizedSentence(s, cfg.maxChars, locale));
      }
    }
  }

  const speakableSentences = sentences.filter((s) => SPEAKABLE_CONTENT_RE.test(s));
  if (speakableSentences.length === 0) return [];

  const chunks = [];
  let current = "";

  for (const sentence of speakableSentences) {
    const isFirstChunk = chunks.length === 0;
    const packLimit = isFirstChunk ? cfg.firstChunkMaxChars : cfg.maxChars;

    if (!current) {
      current = sentence;
      continue;
    }

    const candidate = `${current} ${sentence}`;
    if (candidate.length <= packLimit) {
      current = candidate;
    } else {
      chunks.push(current);
      current = sentence;
    }
  }

  if (current) {
    // Merge a tiny trailing fragment into the previous chunk if safely under hardMaxChars.
    if (
      chunks.length > 0 &&
      current.length < cfg.minChars &&
      `${chunks[chunks.length - 1]} ${current}`.length <= cfg.hardMaxChars
    ) {
      chunks[chunks.length - 1] = `${chunks[chunks.length - 1]} ${current}`;
    } else {
      chunks.push(current);
    }
  }

  return chunks;
}
