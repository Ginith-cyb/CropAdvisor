import React, { useMemo, useRef, useState } from "react";
import {
  listOfflineTopics,
  matchOfflineQuestion,
  resolveOfflineHistoryItem
} from "../services/offline.js";
import MessageCard from "./MessageCard.jsx";
import VoiceMicBar from "./VoiceMicBar.jsx";

function formatReviewStatus(status) {
  if (status === "source_checked_expert_review_pending") {
    return "Source-checked (expert review pending)";
  }
  return String(status || "").replace(/_/g, " ");
}

export default function OfflinePanel({
  bundle,
  language,
  onLanguageChange,
  speakingId,
  ttsStatus,
  onPlaySpeech,
  onStopSpeech,
  onVoiceStateChange
}) {
  const [filter, setFilter] = useState("");
  const [autoDetectVoice, setAutoDetectVoice] = useState(false);
  const [draftText, setDraftText] = useState("");
  const [history, setHistory] = useState([]);
  const seqRef = useRef(0);

  const nextId = (prefix) => {
    seqRef.current += 1;
    return `${prefix}-${seqRef.current}`;
  };

  const topics = useMemo(() => {
    if (!bundle) return [];
    const all = listOfflineTopics(bundle, language);
    const q = filter.trim().toLowerCase();
    if (!q) return all;
    return all.filter(
      (t) =>
        t.crop_name.toLowerCase().includes(q) ||
        t.category.toLowerCase().includes(q) ||
        t.entry_id.toLowerCase().includes(q)
    );
  }, [bundle, language, filter]);

  // Dynamically resolve stored offline record IDs and notices into the active language
  const localizedHistory = useMemo(
    () => history.map((item) => resolveOfflineHistoryItem(item, language, bundle)),
    [history, language, bundle]
  );

  const handlePlayOfflineSpeech = (entryId, text, lang) => {
    if (!onPlaySpeech) return;
    // Always pass explicit offline mode so offline advisory playback uses MMS-TTS only
    onPlaySpeech(entryId, text, lang, "offline");
  };

  const buildAssistantHistoryEntry = (result, idPrefix) => {
    if (result.response_kind === "offline_knowledge" && result.entry_id) {
      return {
        entry_id: nextId(`${idPrefix}-${result.entry_id}`),
        role: "assistant",
        kind: "offline_record",
        record_id: result.entry_id
      };
    }

    if (result.response_kind === "emergency_medical") {
      return {
        entry_id: nextId(idPrefix),
        role: "assistant",
        kind: "offline_emergency"
      };
    }

    if (result.response_kind === "unavailable" && result.routing_status) {
      return {
        entry_id: nextId(idPrefix),
        role: "assistant",
        kind: "offline_notice",
        routing_status: result.routing_status
      };
    }

    return {
      ...result,
      entry_id: nextId(idPrefix),
      role: "assistant"
    };
  };

  const handleOfflineQuestion = async (question, lang = language) => {
    if (onStopSpeech) onStopSpeech();
    const userItem = {
      entry_id: nextId("offline-u"),
      role: "user",
      content: question
    };
    const result = matchOfflineQuestion(question, lang, bundle);
    const botItem = buildAssistantHistoryEntry(result, "offline-a");
    setHistory((prev) => [...prev, userItem, botItem]);
  };

  const handleSelectTopic = (topic) => {
    if (!bundle) return;
    if (onStopSpeech) onStopSpeech();
    const userItem = {
      entry_id: nextId("offline-topic-u"),
      role: "user",
      content: `${topic.crop_name} — ${topic.category}`
    };
    const botItem = {
      entry_id: nextId(`offline-topic-a-${topic.entry_id}`),
      role: "assistant",
      kind: "offline_record",
      record_id: topic.entry_id
    };
    setHistory((prev) => [...prev, userItem, botItem]);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
      <div className="chat-scroll">
        <div className="offline-panel">
          <div className="status-banner warning">
            <p>
              <strong>Offline Crop Guidance Mode:</strong> Limited to{" "}
              {bundle?.entry_count || 18} source-checked agricultural records
              across 8 crops (agricultural expert review pending). Fresh weather
              forecasts, Gemini AI reasoning, and PDF report generation require
              an internet connection.
            </p>
          </div>

          {localizedHistory.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              {localizedHistory.map((item) => (
                <MessageCard
                  key={item.entry_id}
                  item={item}
                  speakingId={speakingId}
                  ttsStatus={ttsStatus}
                  onPlaySpeech={handlePlayOfflineSpeech}
                  onStopSpeech={onStopSpeech}
                  onAskFollowUp={(q) => handleOfflineQuestion(q, language)}
                />
              ))}
            </div>
          )}

          <div>
            <div
              style={{
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "0.75rem",
                flexWrap: "wrap",
                marginBottom: "0.65rem"
              }}
            >
              <h2 style={{ margin: 0, fontSize: "1.1rem", color: "var(--green-deep)" }}>
                Browse All {topics.length} Offline Crop Topics
              </h2>
              <input
                type="search"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
                placeholder="Filter by crop or category..."
                aria-label="Filter offline crop topics"
                style={{
                  padding: "0.45rem 0.75rem",
                  borderRadius: "var(--radius-sm)",
                  border: "1px solid var(--border-soft)",
                  background: "var(--bg-paper)"
                }}
              />
            </div>

            <div className="topic-grid">
              {topics.map((topic) => (
                <button
                  key={topic.entry_id}
                  type="button"
                  className="topic-card"
                  onClick={() => handleSelectTopic(topic)}
                >
                  <strong>{topic.crop_name}</strong>
                  <span>{topic.category.replace(/_/g, " ")}</span>
                  <span style={{ fontSize: "0.75rem" }}>
                    {formatReviewStatus(topic.review_status)}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <VoiceMicBar
        language={language}
        autoDetectVoice={autoDetectVoice}
        onToggleAutoDetect={setAutoDetectVoice}
        onLanguageConfirmed={onLanguageChange}
        onSubmitQuestion={handleOfflineQuestion}
        disabled={false}
        isBusy={false}
        onVoiceStateChange={onVoiceStateChange}
        draftText={draftText}
        onDraftTextChange={setDraftText}
      />
    </div>
  );
}
