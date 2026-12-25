import {
  matchOfflineQuestion,
  listOfflineTopics,
  getOfflineTopicAdvice,
  getOfflineNotice,
  getOfflineEmergencyResponse,
  isOfflineChemicalEmergency,
  verifyKnowledgeBundle,
  saveOfflineBundle,
  loadOfflineBundle,
  syncOfflineBundle
} from "@offline/offline_engine.mjs";
import bundledKnowledge from "@offline/knowledge_bundle.json";
import { API_BASE } from "../config.js";

const PREF_KEY_PREFIX = "cropadvisor_pref_";

export async function initOfflineKnowledge() {
  let cached = await loadOfflineBundle();
  if (cached) {
    return { bundle: cached, source: "cached" };
  }

  const valid = await verifyKnowledgeBundle(bundledKnowledge);
  if (!valid) {
    throw new Error("Bundled offline knowledge failed integrity check.");
  }

  try {
    await saveOfflineBundle(bundledKnowledge);
  } catch {
    // Browser storage may be unavailable or full; return validated in-memory bundle.
  }

  return { bundle: bundledKnowledge, source: "bundled" };
}

export async function syncOnlineKnowledge() {
  return syncOfflineBundle(API_BASE);
}

export function clearAccountLocalData() {
  try {
    const keysToRemove = [];
    for (let i = 0; i < localStorage.length; i += 1) {
      const key = localStorage.key(i);
      if (key && key.startsWith(PREF_KEY_PREFIX)) {
        keysToRemove.push(key);
      }
    }
    keysToRemove.forEach((k) => localStorage.removeItem(k));
  } catch {
    // Ignore storage access errors.
  }
}

export function resolveOfflineHistoryItem(item, language, bundle) {
  if (!item || item.role === "user") {
    return item;
  }

  if (item.kind === "offline_record" && item.record_id) {
    const localized = getOfflineTopicAdvice(item.record_id, language, bundle);
    return {
      ...localized,
      entry_id: item.entry_id,
      record_id: item.record_id,
      role: "assistant"
    };
  }

  if (item.kind === "offline_notice" && item.routing_status) {
    const notice = getOfflineNotice(language, item.routing_status);
    return {
      ...notice,
      entry_id: item.entry_id,
      role: "assistant"
    };
  }

  if (item.kind === "offline_emergency") {
    const emergency = getOfflineEmergencyResponse(language);
    return {
      ...emergency,
      entry_id: item.entry_id,
      role: "assistant"
    };
  }

  return item;
}

export {
  matchOfflineQuestion,
  listOfflineTopics,
  getOfflineTopicAdvice,
  getOfflineNotice,
  getOfflineEmergencyResponse,
  isOfflineChemicalEmergency,
  verifyKnowledgeBundle
};
