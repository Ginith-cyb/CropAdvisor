export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000"
).replace(/\/$/, "");

export const VOICE_BASE = (
  import.meta.env.VITE_VOICE_BASE_URL || "http://127.0.0.1:8001"
).replace(/\/$/, "");

export const GOOGLE_CLIENT_ID = (
  import.meta.env.VITE_GOOGLE_CLIENT_ID || ""
).trim();

export const SUPPORTED_LANGUAGES = [
  { code: "en", label: "English", native: "English" },
  { code: "ta", label: "Tamil", native: "தமிழ்" },
  { code: "kn", label: "Kannada", native: "ಕನ್ನಡ" }
];

export const LANGUAGE_LABELS = {
  en: "English",
  ta: "தமிழ் (Tamil)",
  kn: "ಕನ್ನಡ (Kannada)"
};
