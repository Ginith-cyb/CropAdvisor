import { VOICE_BASE } from "../config.js";

export async function checkVoiceHealth() {
  try {
    const response = await fetch(`${VOICE_BASE}/health`);
    const data = await response.json().catch(() => null);
    return {
      ok: response.ok,
      status: response.status,
      data
    };
  } catch {
    return {
      ok: false,
      status: 0,
      data: null
    };
  }
}

function extensionForMime(mimeType) {
  const lower = (mimeType || "").toLowerCase();
  if (lower.includes("webm")) return "webm";
  if (lower.includes("ogg")) return "ogg";
  if (lower.includes("mp4") || lower.includes("m4a")) return "m4a";
  if (lower.includes("wav")) return "wav";
  if (lower.includes("mpeg") || lower.includes("mp3")) return "mp3";
  return "webm";
}

export async function transcribeAudio(audioBlob, confirmedLanguage = null) {
  const formData = new FormData();
  const ext = extensionForMime(audioBlob.type);
  formData.append("file", audioBlob, `recording.${ext}`);
  if (confirmedLanguage) {
    formData.append("language", confirmedLanguage);
  }

  let response;
  try {
    response = await fetch(`${VOICE_BASE}/transcribe`, {
      method: "POST",
      body: formData
    });
  } catch {
    throw new Error(
      `Cannot reach Voice AI service at ${VOICE_BASE}. Ensure the voice server is running or type your question.`
    );
  }

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(
      err.detail || `Voice transcription failed (HTTP ${response.status})`
    );
  }

  return response.json();
}

export async function synthesizeSpeech(text, language, mode = "auto") {
  const trimmed = (text || "").trim();
  if (!trimmed) {
    throw new Error("No speech text available.");
  }

  let response;
  try {
    response = await fetch(`${VOICE_BASE}/synthesize`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: trimmed.slice(0, 1000),
        language,
        mode
      })
    });
  } catch {
    throw new Error(`Cannot reach Voice AI service at ${VOICE_BASE}.`);
  }

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new Error(
      err.detail || `Voice synthesis failed (HTTP ${response.status})`
    );
  }

  const blob = await response.blob();
  return {
    blob,
    engine: response.headers.get("X-TTS-Engine") || "unknown",
    ttsMode: response.headers.get("X-TTS-Mode") || mode,
    fallbackUsed: response.headers.get("X-TTS-Fallback-Used") === "true",
    fallbackReason: response.headers.get("X-TTS-Fallback-Reason") || null
  };
}

export function getSupportedAudioMimeType() {
  if (typeof MediaRecorder === "undefined") return null;
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/mp4"
  ];
  for (const type of candidates) {
    if (MediaRecorder.isTypeSupported(type)) return type;
  }
  return "";
}
