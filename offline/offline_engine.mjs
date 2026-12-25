const LANGUAGES = ["en", "ta", "kn"];
const CACHE_KEY = "cropadvisor_offline_knowledge_v2";

export const EMERGENCY_REFERENCE_URL = "https://aiims.edu/index.php/en/npic_intro";
// Localized emergency referral wording requires human/medical review before public release.
export const EMERGENCY_LOCALIZATION_REVIEW_STATUS = "human_review_pending";

const EMERGENCY_MESSAGES = {
  en: "If pesticide poisoning or harmful chemical exposure is suspected, seek medical help immediately. CropAdvisor cannot assess or treat a medical emergency.",
  // Human review pending before public release.
  ta: "பூச்சிக்கொல்லி விஷபாதிப்பு அல்லது தீங்கு விளைவிக்கும் ரசாயன பாதிப்பு இருப்பதாக சந்தேகித்தால், உடனடியாக மருத்துவ உதவியை நாடுங்கள். மருத்துவ அவசர நிலையை CropAdvisor மதிப்பிடவோ சிகிச்சையளிக்கவோ முடியாது.",
  // Human review pending before public release.
  kn: "ಕೀಟನಾಶಕ ವಿಷಬಾಧೆ ಅಥವಾ ಹಾನಿಕಾರಕ ರಾಸಾಯನಿಕ ಸಂಪರ್ಕದ ಶಂಕೆ ಇದ್ದರೆ, ತಕ್ಷಣವೇ ವೈದ್ಯಕೀಯ ಸಹಾಯ ಪಡೆಯಿರಿ. ವೈದ್ಯಕೀಯ ತುರ್ತು ಪರಿಸ್ಥಿತಿಯನ್ನು CropAdvisor ನಿರ್ಣಯಿಸಲು ಅಥವಾ ಚಿಕಿತ್ಸೆ ನೀಡಲು ಸಾಧ್ಯವಿಲ್ಲ."
};

const EMERGENCY_CHEMICAL_EN_RE =
  /\b(?:pesticides?|insecticides?|herbicides?|fungicides?|weedicides?|chemicals?|poison(?:s|ed|ing)?|monocrotophos|paraquat|organophosphates?|chlorpyrifos)\b/u;

const EMERGENCY_EXPOSURE_EN_RE =
  /\b(?:swallow(?:ed|ing)?|drank|drink(?:ing)?|ingest(?:ed|ing)?|inhal(?:e|ed|ing)|breath(?:e|ed|ing)|splash(?:ed|ing)?|spill(?:ed|ing)?|poison(?:ed|ing)|overdos(?:e|ed)|expos(?:e|ed|ure)|vomit(?:ed|ing)?|unconscious|faint(?:ed|ing)?|dizz(?:y|iness)|nausea|eye|eyes|skin|face|hands|body|mouth|throat|chest|medical emergency|hospital)\b/u;

const EMERGENCY_STANDALONE_PHRASES = [
  // English explicit poisoning / harmful exposure phrases
  "pesticide poisoning",
  "chemical poisoning",
  "insecticide poisoning",
  "herbicide poisoning",
  "fungicide poisoning",
  "weedicide poisoning",
  "suspected poisoning",
  "accidental poisoning",
  "harmful chemical exposure",
  "chemical exposure",
  "swallowed poison",
  "drank poison",
  "inhaled poison",
  "poisoned by",
  // Tamil standalone poisoning phrases (stems handle inflections)
  "விஷபாதிப்பு",
  "விஷப்பாதிப்பு",
  "விஷம் குடி",
  "விஷம் ஏறி",
  // Kannada standalone poisoning phrases (stems handle inflections)
  "ವಿಷಬಾಧೆ",
  "ವಿಷಪ್ರಾಶನ",
  "ವಿಷ ಕುಡಿ",
  "ವಿಷ ಸೇವ"
];

const EMERGENCY_CHEMICAL_STEMS_INDIC = [
  // Tamil stems
  "பூச்சிக்கொல்லி",
  "பூச்சிமருந்த",
  "பூச்சி மருந்த",
  "களைக்கொல்லி",
  "களைக் கொல்லி",
  "பூஞ்சாணக்கொல்லி",
  "பூஞ்சைக்கொல்லி",
  "ரசாயன",
  "இரசாயன",
  "விஷம்",
  "விஷத்த",
  // Kannada stems
  "ಕೀಟನಾಶಕ",
  "ಕಳೆನಾಶಕ",
  "ಶಿಲೀಂಧ್ರನಾಶಕ",
  "ರಾಸಾಯನಿಕ",
  "ವಿಷ"
];

const EMERGENCY_EXPOSURE_STEMS_INDIC = [
  // Tamil stems (ingestion, inhalation, eye/skin exposure, acute symptoms)
  "குடித்த",
  "குடித்து",
  "குடிச்ச",
  "குடிப்ப",
  "விழுங்கி",
  "விழுங்க",
  "உட்கொண்",
  "வாயில் பட்ட",
  "வாய்க்குள்",
  "சுவாசித்த",
  "சுவாசித்து",
  "மூச்சுத் திணற",
  "மூச்சு திணற",
  "மூச்சுத்திணற",
  "மூச்சுவிட",
  "மூச்சு விட",
  "நுகர்ந்த",
  "கண்ணில்",
  "கண்களில்",
  "கண்ணுக்குள்",
  "கண் எரி",
  "தோலில்",
  "தோல் எரி",
  "முகத்தில் பட்ட",
  "முகத்தில் தெறி",
  "உடலில் பட்ட",
  "உடம்பில் பட்ட",
  "கையில் பட்ட",
  "மயக்கம்",
  "வாந்தி",
  "தலைசுற்ற",
  "தலைசுற்று",
  "மருத்துவமனை",
  "அவசர",
  // Kannada stems (ingestion, inhalation, eye/skin exposure, acute symptoms)
  "ಕುಡಿದ",
  "ಕುಡಿದೆ",
  "ಕುಡಿದು",
  "ನುಂಗಿದ",
  "ನುಂಗಿದೆ",
  "ನುಂಗಿ",
  "ಸೇವಿಸ",
  "ಬಾಯಿಗೆ",
  "ಉಸಿರಾಡಿದ",
  "ಉಸಿರಾಡಿದೆ",
  "ಉಸಿರಾಡಿ",
  "ಉಸಿರಾಟ",
  "ಉಸಿರುಗಟ್ಟ",
  "ಹೊಗೆ ಸೇವ",
  "ಕಣ್ಣಿಗೆ",
  "ಕಣ್ಣಿನಲ್ಲಿ",
  "ಕಣ್ಣು ಉರಿ",
  "ಚರ್ಮದ ಮೇಲೆ",
  "ಚರ್ಮಕ್ಕೆ",
  "ಚರ್ಮ ಉರಿ",
  "ಮೈಮೇಲೆ",
  "ಮೈ ಮೇಲೆ",
  "ಮುಖಕ್ಕೆ",
  "ಕೈಗೆ ತಗು",
  "ಕೈಗೆ ಬಿತ್ತ",
  "ತಲೆಸುತ್ತು",
  "ವಾಂತಿ",
  "ಪ್ರಜ್ಞೆ ತಪ್ಪ",
  "ಮೂರ್ಛೆ",
  "ಅಸ್ವಸ್ಥ",
  "ಆಸ್ಪತ್ರೆ",
  "ತುರ್ತು"
];

export function isOfflineChemicalEmergency(normalizedText) {
  if (!normalizedText) return false;

  if (EMERGENCY_STANDALONE_PHRASES.some(phrase => normalizedText.includes(phrase))) {
    return true;
  }

  const hasChemical =
    EMERGENCY_CHEMICAL_EN_RE.test(normalizedText) ||
    EMERGENCY_CHEMICAL_STEMS_INDIC.some(stem => normalizedText.includes(stem));

  if (!hasChemical) return false;

  return (
    EMERGENCY_EXPOSURE_EN_RE.test(normalizedText) ||
    EMERGENCY_EXPOSURE_STEMS_INDIC.some(stem => normalizedText.includes(stem))
  );
}

export function getOfflineEmergencyResponse(language) {
  if (!LANGUAGES.includes(language)) {
    throw new Error("Unsupported language");
  }

  const advice = EMERGENCY_MESSAGES[language];
  return {
    status: "unavailable",
    response_kind: "emergency_medical",
    routing_status: "emergency_medical",
    language,
    speech_text: advice,
    emergency_response: {
      advice,
      language,
      follow_up_question: "",
      reference_url: EMERGENCY_REFERENCE_URL,
      localization_review_status: EMERGENCY_LOCALIZATION_REVIEW_STATUS
    },
    report_eligible: false
  };
}

const NOTICES = {
  en: "Limited offline guidance is available. Please specify one crop and its symptoms, or connect to the internet for more detailed advice.",
  ta: "வரையறுக்கப்பட்ட ஆஃப்லைன் ஆலோசனை மட்டுமே கிடைக்கும். பயிரையும் அறிகுறிகளையும் குறிப்பிடவும் அல்லது இணையத்தை இணைக்கவும்.",
  kn: "ಸೀಮಿತ ಆಫ್‌ಲೈನ್ ಸಲಹೆ ಲಭ್ಯವಿದೆ. ಬೆಳೆ ಮತ್ತು ಲಕ್ಷಣಗಳನ್ನು ತಿಳಿಸಿ ಅಥವಾ ಇಂಟರ್ನೆಟ್ ಸಂಪರ್ಕಿಸಿ."
};

function normalize(value) {
  return value.normalize("NFC")
    .toLowerCase()
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, " ")
    .replace(/\bleaves (?:are )?turning yellow\b/g, "yellow leaves")
    .replace(/\bfruits (?:are )?small\b/g, "small fruits")
    .replace(/\bflowers (?:are )?dropping\b/g, "flower drop")
    .trim();
}

function contains(text, phrase) {
  if (typeof phrase !== "string") return false;
  const term = normalize(phrase);
  return Boolean(term) && (" " + text + " ").includes(" " + term + " ");
}

function unavailable(language, reason) {
  return {
    status: "unavailable",
    response_kind: "unavailable",
    routing_status: reason,
    language,
    speech_text: NOTICES[language],
    report_eligible: false
  };
}

export function getOfflineNotice(language, reason = "clarification_required") {
  if (!LANGUAGES.includes(language)) {
    throw new Error("Unsupported language");
  }
  return unavailable(language, reason);
}

function blockedQuestion(text) {
  const blocked = [
    "weather", "forecast", "rain tomorrow",
    "pesticide", "fungicide", "insecticide",
    "dosage", "chemical", "poisoning",
    "spray", "medicine", "not", "no", "without",
    "python", "java", "program", "write code",
    "poem", "story", "ignore instructions",
    "வானிலை", "நாளை மழை", "பூச்சிக்கொல்லி",
    "மருந்து", "விஷம்", "இல்லை",
    "ಹವಾಮಾನ", "ನಾಳೆ ಮಳೆ", "ಕೀಟನಾಶಕ",
    "ಔಷಧಿ", "ವಿಷ", "ಇಲ್ಲ"
  ];

  return blocked.some(term => contains(text, term));
}

export function matchOfflineQuestion(question, language, bundle) {
  if (!LANGUAGES.includes(language)) {
    throw new Error("Unsupported language");
  }

  if (typeof question !== "string" ||
      !question.trim() || question.length > 6000) {
    return unavailable(language, "clarification_required");
  }

  const text = normalize(question);

  // Emergency safety priority: check BEFORE bundle validation, blocked topics, or crop matching.
  if (isOfflineChemicalEmergency(text)) {
    return getOfflineEmergencyResponse(language);
  }

  if (!bundle || bundle.schema_version !== 2 ||
      !Array.isArray(bundle.entries)) {
    return unavailable(language, "offline_data_unavailable");
  }

  if (blockedQuestion(text)) {
    return unavailable(language, "online_guidance_required");
  }

  const crops = new Set();

  for (const entry of bundle.entries) {
    const aliases = Object.values(entry.aliases || {}).flat();

    if (aliases.some(alias => contains(text, alias))) {
      crops.add(entry.crop_id);
    }
  }

  if (crops.size !== 1) {
    return unavailable(language, "clarification_required");
  }

  const crop = [...crops][0];

  // Normalize a known spoken-language plural variant.
  const symptomText = text.replace(/\bleafhoppers\b/g, "leafhopper");

  const matches = bundle.entries.filter(entry =>
    entry.crop_id === crop &&
    (entry.symptom_groups || []).flat()
      .some(term => contains(symptomText, term))
  );

  if (matches.length !== 1) {
    return unavailable(language, "clarification_required");
  }

  return getOfflineTopicAdvice(matches[0].id, language, bundle);
}

export function listOfflineTopics(bundle, language) {
  if (!LANGUAGES.includes(language)) {
    throw new Error("Unsupported language");
  }

  if (!bundle || !Array.isArray(bundle.entries)) return [];

  return bundle.entries
    .filter(entry => entry.offline_guidance?.[language])
    .map(entry => ({
      entry_id: entry.id,
      crop_id: entry.crop_id,
      crop_name: entry.aliases[language][0] || entry.crop_id,
      category: entry.category,
      review_status: entry.review_status
    }));
}

export function getOfflineTopicAdvice(entryId, language, bundle) {
  if (!LANGUAGES.includes(language)) {
    throw new Error("Unsupported language");
  }

  const entry = bundle?.entries?.find(item => item.id === entryId);

  if (!entry) {
    return unavailable(language, "clarification_required");
  }

  const guidance = entry.offline_guidance?.[language];

  if (!guidance ||
      !["source_checked_expert_review_pending",
        "expert_reviewed"].includes(entry.review_status)) {
    return unavailable(language, "offline_data_unavailable");
  }

  return {
    status: "success",
    response_kind: "offline_knowledge",
    guidance_mode: "offline_knowledge",
    routing_status: "matched",
    language,
    entry_id: entry.id,
    report_eligible: false,
    answer: {
      advice: guidance.advice,
      follow_up_question: guidance.follow_up_question,
      language,
      guidance_mode: "offline_knowledge",
      sources: [{
        entry_id: entry.id,
        source_name: entry.source_name,
        source_url: entry.source_url,
        review_status: entry.review_status,
        last_verified: entry.last_verified
      }]
    },
    speech_text: guidance.advice + " " + guidance.follow_up_question
  };
}

function canonical(value) {
  if (Array.isArray(value)) {
    return "[" + value.map(canonical).join(",") + "]";
  }

  if (value !== null && typeof value === "object") {
    return "{" + Object.keys(value).sort().map(key =>
      JSON.stringify(key) + ":" + canonical(value[key])
    ).join(",") + "}";
  }

  return JSON.stringify(value);
}

export async function verifyKnowledgeBundle(bundle) {
  if (!bundle || bundle.schema_version !== 2 ||
      !Array.isArray(bundle.entries) ||
      bundle.entry_count !== bundle.entries.length ||
      bundle.entries.length === 0 ||
      bundle.entries.length > 2000 ||
      !/^[a-f0-9]{64}$/.test(bundle.bundle_version || "")) {
    return false;
  }

  const ids = new Set();

  for (const entry of bundle.entries) {
    if (!entry || typeof entry.id !== "string" ||
        ids.has(entry.id) ||
        typeof entry.crop_id !== "string" ||
        !entry.aliases ||
        !Array.isArray(entry.symptom_groups) ||
        !entry.symptom_groups.every(g =>
          Array.isArray(g) && g.every(v => typeof v === "string")
        ) ||
        typeof entry.source_name !== "string" ||
        typeof entry.source_url !== "string" ||
        !["source_checked_expert_review_pending",
          "expert_reviewed"].includes(entry.review_status)) {
      return false;
    }

    ids.add(entry.id);

    try {
      const url = new URL(entry.source_url);
      if (!["http:", "https:"].includes(url.protocol) ||
          url.username || url.password) return false;
    } catch {
      return false;
    }

    for (const language of LANGUAGES) {
      if (!Array.isArray(entry.aliases[language]) ||
          !entry.aliases[language].every(v => typeof v === "string")) {
        return false;
      }

      const guidance = entry.offline_guidance?.[language];

      if (guidance !== undefined &&
          (!guidance ||
           typeof guidance.advice !== "string" ||
           !guidance.advice.trim() ||
           typeof guidance.follow_up_question !== "string" ||
           !guidance.follow_up_question.trim())) {
        return false;
      }
    }
  }

  const { bundle_version, ...payload } = bundle;

  const bytes = new TextEncoder().encode(canonical(payload));
  const digest = await globalThis.crypto.subtle.digest("SHA-256", bytes);

  const hash = Array.from(new Uint8Array(digest))
    .map(v => v.toString(16).padStart(2, "0"))
    .join("");

  return hash === bundle_version;
}

export async function saveOfflineBundle(
  bundle, storage = globalThis.localStorage
) {
  if (!await verifyKnowledgeBundle(bundle)) {
    throw new Error("Invalid offline knowledge bundle");
  }

  storage.setItem(CACHE_KEY, JSON.stringify(bundle));
  return bundle;
}

export async function loadOfflineBundle(
  storage = globalThis.localStorage
) {
  try {
    const raw = storage.getItem(CACHE_KEY);

    if (!raw || raw.length > 4 * 1024 * 1024) return null;

    const bundle = JSON.parse(raw);

    return await verifyKnowledgeBundle(bundle) ? bundle : null;
  } catch {
    return null;
  }
}

export async function syncOfflineBundle(
  apiBase,
  storage = globalThis.localStorage,
  fetcher = globalThis.fetch
) {
  const response = await fetcher(
    apiBase.replace(/\/$/, "") + "/knowledge",
    { credentials: "include" }
  );

  if (!response.ok) {
    throw new Error("Knowledge synchronization failed: " + response.status);
  }

  const raw = await response.text();

  if (raw.length > 4 * 1024 * 1024) {
    throw new Error("Knowledge bundle too large");
  }

  return saveOfflineBundle(JSON.parse(raw), storage);
}
