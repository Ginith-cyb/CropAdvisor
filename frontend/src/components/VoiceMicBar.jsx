import React, { useEffect, useRef, useState } from "react";
import { LANGUAGE_LABELS } from "../config.js";
import {
  getSupportedAudioMimeType,
  transcribeAudio
} from "../services/voice.js";
import { MicIcon, SendIcon, StopIcon } from "./Icons.jsx";

export default function VoiceMicBar({
  language,
  autoDetectVoice,
  onToggleAutoDetect,
  onLanguageConfirmed,
  onSubmitQuestion,
  disabled,
  isBusy,
  onVoiceStateChange,
  draftText,
  onDraftTextChange
}) {
  const [isRecording, setIsRecording] = useState(false);
  const [isTranscribing, setIsTranscribing] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [voiceError, setVoiceError] = useState("");
  const [pendingConfirm, setPendingConfirm] = useState(null); // { blob, suggestedLang, confidence }

  const recorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }
    };
  }, []);

  const runTranscription = async (blob, explicitLang = null) => {
    setIsTranscribing(true);
    onVoiceStateChange("processing");
    setVoiceError("");

    try {
      const result = await transcribeAudio(blob, explicitLang);

      if (result.status === "confirmation_required") {
        setPendingConfirm({
          blob,
          suggestedLang: result.language,
          confidence: result.confidence
        });
        setIsTranscribing(false);
        onVoiceStateChange("idle");
        return;
      }

      setPendingConfirm(null);
      if (result.language && onLanguageConfirmed) {
        onLanguageConfirmed(result.language);
      }

      const text = (result.text || "").trim();
      if (!text) {
        setVoiceError("No speech detected. Please speak clearly or type below.");
      } else {
        onDraftTextChange(text);
        await onSubmitQuestion(text, result.language || language);
        onDraftTextChange("");
      }
    } catch (err) {
      setVoiceError(err.message || "Voice transcription failed.");
    } finally {
      setIsTranscribing(false);
      onVoiceStateChange("idle");
    }
  };

  const startRecording = async () => {
    if (disabled || isBusy || isTranscribing) return;
    setVoiceError("");
    setPendingConfirm(null);

    if (!navigator.mediaDevices?.getUserMedia) {
      setVoiceError("Microphone is not supported in this browser.");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      streamRef.current = stream;
      const mimeType = getSupportedAudioMimeType();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);

      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) {
          chunksRef.current.push(e.data);
        }
      };

      recorder.onstop = async () => {
        if (timerRef.current) clearInterval(timerRef.current);
        stream.getTracks().forEach((t) => t.stop());
        setIsRecording(false);
        setRecordSeconds(0);
        const blob = new Blob(chunksRef.current, {
          type: mimeType || "audio/webm"
        });
        if (blob.size === 0) {
          onVoiceStateChange("idle");
          setVoiceError("Recording was empty. Please try again.");
          return;
        }
        await runTranscription(blob, autoDetectVoice ? null : language);
      };

      recorder.onerror = () => {
        if (timerRef.current) clearInterval(timerRef.current);
        stream.getTracks().forEach((t) => t.stop());
        setIsRecording(false);
        onVoiceStateChange("idle");
        setVoiceError("Microphone recording error occurred.");
      };

      recorderRef.current = recorder;
      recorder.start();
      setIsRecording(true);
      setRecordSeconds(0);
      onVoiceStateChange("listening");
      timerRef.current = setInterval(() => {
        setRecordSeconds((s) => s + 1);
      }, 1000);
    } catch {
      setVoiceError(
        "Microphone permission denied or unavailable. You can type your question below."
      );
      onVoiceStateChange("idle");
    }
  };

  const stopRecording = () => {
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    }
  };

  const handleConfirmLanguage = async (chosenLang) => {
    if (!pendingConfirm) return;
    const blob = pendingConfirm.blob;
    setPendingConfirm(null);
    if (onLanguageConfirmed) onLanguageConfirmed(chosenLang);
    await runTranscription(blob, chosenLang);
  };

  const handleTextSubmit = async (e) => {
    e.preventDefault();
    const trimmed = draftText.trim();
    if (!trimmed || disabled || isBusy) return;
    onDraftTextChange("");
    await onSubmitQuestion(trimmed, language);
  };

  return (
    <div className="composer-area">
      {voiceError && (
        <div className="status-banner error" role="alert">
          <p>{voiceError}</p>
        </div>
      )}

      {pendingConfirm && (
        <div className="status-banner warning" role="dialog" aria-label="Confirm spoken language">
          <p>
            Language recognition confidence was low (
            {Math.round(pendingConfirm.confidence || 0)}%). Suggested:{" "}
            <strong>
              {LANGUAGE_LABELS[pendingConfirm.suggestedLang] ||
                pendingConfirm.suggestedLang}
            </strong>
            . Please confirm your spoken language:
          </p>
          <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn-primary btn-sm"
              onClick={() => handleConfirmLanguage("en")}
            >
              English
            </button>
            <button
              type="button"
              className="btn-primary btn-sm"
              onClick={() => handleConfirmLanguage("ta")}
            >
              தமிழ் (Tamil)
            </button>
            <button
              type="button"
              className="btn-primary btn-sm"
              onClick={() => handleConfirmLanguage("kn")}
            >
              ಕನ್ನಡ (Kannada)
            </button>
            <button
              type="button"
              className="btn-outline btn-sm"
              onClick={() => setPendingConfirm(null)}
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      <div className="mic-primary-row">
        <label
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: "0.35rem",
            fontSize: "0.84rem",
            color: "var(--text-muted)"
          }}
        >
          <input
            type="checkbox"
            checked={autoDetectVoice}
            onChange={(e) => onToggleAutoDetect(e.target.checked)}
          />
          Auto-detect spoken language
        </label>

        <button
          type="button"
          className={`mic-btn-large ${isRecording ? "recording" : ""}`}
          onClick={isRecording ? stopRecording : startRecording}
          disabled={disabled || isBusy || isTranscribing}
          aria-label={isRecording ? "Stop recording" : "Start voice question"}
          title={isRecording ? "Stop recording" : "Tap to speak your question"}
        >
          {isRecording ? <StopIcon size={26} /> : <MicIcon size={30} />}
        </button>

        <div style={{ minWidth: "145px", fontSize: "0.86rem" }}>
          {isRecording ? (
            <strong style={{ color: "#b71c1c" }}>
              Listening... {recordSeconds}s (Tap to stop)
            </strong>
          ) : isTranscribing ? (
            <strong>Transcribing speech...</strong>
          ) : (
            <span className="muted-text">
              Tap mic to speak ({autoDetectVoice ? "Auto" : language.toUpperCase()})
            </span>
          )}
        </div>
      </div>

      <form className="text-input-row" onSubmit={handleTextSubmit}>
        <input
          type="text"
          value={draftText}
          onChange={(e) => onDraftTextChange(e.target.value)}
          placeholder="Or type your crop question here..."
          maxLength={6000}
          disabled={disabled || isBusy}
          aria-label="Type your crop question"
        />
        <button
          type="submit"
          className="btn-primary"
          disabled={disabled || isBusy || !draftText.trim()}
        >
          <SendIcon size={17} />
          Ask
        </button>
      </form>
    </div>
  );
}
