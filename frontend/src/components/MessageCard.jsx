import React from "react";
import { FileTextIcon, MapPinIcon, VolumeIcon } from "./Icons.jsx";

function formatGuidanceMode(mode) {
  switch (mode) {
    case "knowledge_grounded":
      return "Knowledge-Grounded";
    case "general_ai_guidance":
      return "General AI Guidance";
    case "weather_grounded":
      return "Weather-Grounded";
    case "offline_knowledge":
      return "Offline Knowledge";
    default:
      return mode || "Advisory";
  }
}

function WeatherSnapshotCard({ weather }) {
  if (!weather) return null;
  return (
    <div className="weather-inline-card">
      <strong>Weather Context</strong>
      {weather.location_label && <span> — {weather.location_label}</span>}
      <div className="small-note" style={{ marginTop: "0.25rem" }}>
        {weather.relevant_date && <span>Date: {weather.relevant_date} • </span>}
        {weather.is_historical ? (
          <span>Historical model estimate • </span>
        ) : (
          <span>Forecast / current • </span>
        )}
        {weather.source && <span>Source: {weather.source} • </span>}
        {weather.retrieved_at && <span>Retrieved: {weather.retrieved_at}</span>}
      </div>
      {weather.summary && (
        <p style={{ margin: "0.35rem 0 0" }}>{weather.summary}</p>
      )}
    </div>
  );
}

export default function MessageCard({
  item,
  speakingId,
  ttsStatus,
  onPlaySpeech,
  onStopSpeech,
  onAskFollowUp,
  onOpenLocation,
  onRetryFailed,
  onOpenReport
}) {
  if (item.role === "user") {
    return (
      <div className="message-row user">
        <div className="bubble">
          <p className="advice-text">{item.content}</p>
        </div>
      </div>
    );
  }

  const responseKind = item.response_kind || item.turn_kind || "generated";
  const answer = item.answer || null;
  const emergency = item.emergency_response || null;
  const safeResp = item.safe_response || null;
  const isEmergency = responseKind === "emergency_medical";
  const isSafetyFallback = responseKind === "safety_fallback";
  const isUnavailable = responseKind === "unavailable";
  const isOffline =
    responseKind === "offline_knowledge" ||
    item.guidance_mode === "offline_knowledge";

  const adviceText =
    emergency?.advice ||
    safeResp?.advice ||
    answer?.advice ||
    item.content ||
    item.speech_text ||
    "";

  const followUp =
    emergency?.follow_up_question ||
    safeResp?.follow_up_question ||
    answer?.follow_up_question ||
    "";

  const precautions = answer?.precautions || item.precautions || [];
  const sources = answer?.sources || [];
  const guidanceMode = answer?.guidance_mode || item.guidance_mode;

  const speechText =
    item.speech_text ||
    [adviceText, followUp].filter(Boolean).join(" ").trim();
  const speechLang =
    emergency?.language ||
    safeResp?.language ||
    answer?.language ||
    item.language ||
    "en";

  const isThisTtsEntry = ttsStatus
    ? ttsStatus.entryId === item.entry_id
    : speakingId === item.entry_id;
  const thisTtsState = isThisTtsEntry ? ttsStatus?.state || "speaking" : "idle";
  const isThisTtsActive =
    thisTtsState === "generating" ||
    thisTtsState === "speaking" ||
    thisTtsState === "stopping";
  const voiceButtonLabel =
    thisTtsState === "generating"
      ? "Stop (Generating...)"
      : thisTtsState === "stopping"
        ? "Stopping..."
        : thisTtsState === "speaking"
          ? "Stop Voice"
          : "Play Voice";
  const needsLocation =
    item.routing_status === "missing_location" ||
    item.routing_status === "location_required";
  const canRetry =
    Boolean(item.retryPayload) &&
    (item.temporary_failure || item.isNetworkError);

  return (
    <div className="message-row assistant">
      <div className="bubble">
        <div className="bubble-meta">
          {guidanceMode && (
            <span
              className={`mode-badge ${isOffline ? "offline" : ""} ${
                isEmergency ? "emergency" : ""
              }`}
            >
              {formatGuidanceMode(guidanceMode)}
            </span>
          )}
          {isEmergency && (
            <span className="mode-badge emergency">Medical Emergency</span>
          )}
          {isSafetyFallback && (
            <span className="mode-badge offline">Safety Notice</span>
          )}
          {item.replayed && (
            <span className="small-note">(Restored from previous request)</span>
          )}
        </div>

        {isEmergency && (
          <div className="emergency-box" role="alert">
            <strong>Immediate Medical Attention Required</strong>
            <p className="advice-text">{adviceText}</p>
            {emergency?.reference_url && (
              <p className="small-note" style={{ marginTop: "0.35rem", marginBottom: 0 }}>
                Reference:{" "}
                <a
                  href={emergency.reference_url}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  {emergency.reference_url}
                </a>
                {emergency.localization_review_status === "human_review_pending" &&
                  speechLang !== "en" &&
                  " — Localized wording pending human review"}
              </p>
            )}
          </div>
        )}

        {!isEmergency && adviceText && (
          <p className="advice-text">{adviceText}</p>
        )}

        {Array.isArray(precautions) && precautions.length > 0 && (
          <div className="sources-box">
            <strong>Precautions:</strong>
            <ul>
              {precautions.map((p, idx) => (
                <li key={idx}>{p}</li>
              ))}
            </ul>
          </div>
        )}

        {item.weather_text && (
          <div className="weather-inline-card">
            <p style={{ margin: 0 }}>{item.weather_text}</p>
          </div>
        )}
        <WeatherSnapshotCard weather={item.weather || item.weather_snapshot} />

        {followUp && (
          <div className="followup-box">
            <span>{followUp}</span>
            {onAskFollowUp && (
              <button
                type="button"
                className="btn-secondary btn-sm"
                onClick={() => onAskFollowUp(followUp)}
              >
                Reply to follow-up
              </button>
            )}
          </div>
        )}

        {sources.length > 0 && (
          <div className="sources-box">
            <strong>Agricultural Sources</strong>
            <span className="small-note">
              {" "}
              (Source-checked; expert review status shown per record)
            </span>
            <ul>
              {sources.map((src, idx) => (
                <li key={src.entry_id || idx}>
                  {src.source_url ? (
                    <a
                      href={src.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      {src.source_name || src.source_url}
                    </a>
                  ) : (
                    <span>{src.source_name || "Agricultural Reference"}</span>
                  )}
                  {src.review_status && (
                    <span className="small-note">
                      {" "}
                      —{" "}
                      {src.review_status === "source_checked_expert_review_pending"
                        ? "Source-checked (expert review pending)"
                        : src.review_status.replace(/_/g, " ")}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}

        {isUnavailable && item.weather_status && (
          <p className="small-note" style={{ marginTop: "0.5rem" }}>
            Weather status: {item.weather_status}
          </p>
        )}

        <div className="bubble-actions">
          {speechText && (
            <button
              type="button"
              className="btn-secondary btn-sm"
              disabled={thisTtsState === "stopping"}
              onClick={() =>
                isThisTtsActive
                  ? onStopSpeech()
                  : onPlaySpeech(item.entry_id, speechText, speechLang)
              }
            >
              <VolumeIcon size={16} />
              {voiceButtonLabel}
            </button>
          )}

          {needsLocation && onOpenLocation && (
            <button
              type="button"
              className="btn-primary btn-sm"
              onClick={onOpenLocation}
            >
              <MapPinIcon size={16} />
              Confirm Farm Location
            </button>
          )}

          {canRetry && onRetryFailed && (
            <button
              type="button"
              className="btn-outline btn-sm"
              onClick={() => onRetryFailed(item)}
            >
              Retry Question
            </button>
          )}

          {item.report_eligible && item.message_id && onOpenReport && (
            <button
              type="button"
              className="btn-outline btn-sm"
              onClick={() => onOpenReport(item.message_id)}
            >
              <FileTextIcon size={16} />
              English PDF Report
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
