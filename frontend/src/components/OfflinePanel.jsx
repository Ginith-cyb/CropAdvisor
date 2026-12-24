import React, { useMemo, useState } from "react";
import {
  getOfflineTopicAdvice,
  listOfflineTopics,
  matchOfflineQuestion
} from "../services/offline.js";
import MessageCard from "./MessageCard.jsx";
import VoiceMicBar from "./VoiceMicBar.jsx";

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

  const handleOfflineQuestion = async (question, lang = language) => {
    if (!bundle) return;
    if (onStopSpeech) onStopSpeech();
    const userItem = {
      entry_id: `offline-u-${Date.now()}`,
      role: "user",
      content: question
    };
    const result = matchOfflineQuestion(question, lang, bundle);
    const botItem = {
      entry_id: `offline-a-${Date.now()}`,
      role: "assistant",
      ...result
    };
    setHistory((prev) => [...prev, userItem, botItem]);
  };

  const handleSelectTopic = (topic) => {
    if (!bundle) return;
    if (onStopSpeech) onStopSpeech();
    const result = getOfflineTopicAdvice(topic.entry_id, language, bundle);
    setHistory((prev) => [
      ...prev,
      {
        entry_id: `offline-topic-u-${Date.now()}`,
        role: "user",
        content: `${topic.crop_name} — ${topic.category}`
      },
      {
        entry_id: `offline-topic-a-${Date.now()}`,
        role: "assistant",
        ...result
      }
    ]);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", height: "100%", overflow: "hidden" }}>
      <div className="chat-scroll">
        <div className="offline-panel">
          <div className="status-banner warning">
            <p>
              <strong>Offline Crop Guidance Mode:</strong> Limited to{" "}
              {bundle?.entry_count || 18} pre-cached agricultural records across
              8 crops. Source-checked, but agricultural expert review remains
              necessary. Fresh weather forecasts, Gemini AI reasoning, and PDF
              report generation require an internet connection.
            </p>
          </div>

          {history.length > 0 && (
            <div style={{ display: "flex", flexDirection: "column", gap: "0.85rem" }}>
              {history.map((item) => (
                <MessageCard
                  key={item.entry_id}
                  item={item}
                  speakingId={speakingId}
                  ttsStatus={ttsStatus}
                  onPlaySpeech={onPlaySpeech}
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
                    {topic.review_status.replace(/_/g, " ")}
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
        disabled={!bundle}
        isBusy={false}
        onVoiceStateChange={onVoiceStateChange}
        draftText={draftText}
        onDraftTextChange={setDraftText}
      />
    </div>
  );
}
