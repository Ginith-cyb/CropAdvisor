import React, { useCallback, useEffect, useRef, useState } from "react";
import { SUPPORTED_LANGUAGES } from "./config.js";
import {
  createChat,
  deleteChat,
  fetchMe,
  formatApiErrorMessage,
  getChatHistory,
  getChatLocation,
  listChats,
  logoutAllSessions,
  logoutSession,
  renameChat,
  sendChatMessage
} from "./services/api.js";
import {
  clearAccountLocalData,
  initOfflineKnowledge,
  syncOnlineKnowledge
} from "./services/offline.js";
import { checkVoiceHealth, synthesizeSpeech } from "./services/voice.js";
import { CloudSunIcon, MapPinIcon, MenuIcon, SproutIcon } from "./components/Icons.jsx";
import LocationWeatherModal from "./components/LocationWeatherModal.jsx";
import LoginScreen from "./components/LoginScreen.jsx";
import MessageCard from "./components/MessageCard.jsx";
import OfflinePanel from "./components/OfflinePanel.jsx";
import OpeningSplash from "./components/OpeningSplash.jsx";
import ReportModal from "./components/ReportModal.jsx";
import Sidebar from "./components/Sidebar.jsx";
import VoiceMicBar from "./components/VoiceMicBar.jsx";

const SAMPLE_QUESTIONS = {
  en: [
    "My tomato leaves are turning yellow with spots.",
    "Why are rice leaves yellowing at the tips?",
    "Will it rain tomorrow at my farm?"
  ],
  ta: [
    "என் தக்காளி இலைகள் மஞ்சள் நிறமாக மாறுகின்றன.",
    "நெல் இலை நுனி மஞ்சளாக மாறுவது ஏன்?"
  ],
  kn: [
    "ನನ್ನ ಟೊಮೆಟೊ ಎಲೆಗಳು ಹಳದಿ ಬಣ್ಣಕ್ಕೆ ತಿರುಗುತ್ತಿವೆ.",
    "ಭತ್ತದ ಎಲೆಗಳ ತುದಿ ಹಳದಿಯಾಗಲು ಕಾರಣವೇನು?"
  ]
};

export default function App() {
  const [showSplash, setShowSplash] = useState(true);
  const [isOnline, setIsOnline] = useState(() =>
    typeof navigator !== "undefined" ? navigator.onLine : true
  );
  const [authChecking, setAuthChecking] = useState(true);
  const [user, setUser] = useState(null);
  const [appMode, setAppMode] = useState("online"); // online | offline
  const [language, setLanguage] = useState("en");
  const [autoDetectVoice, setAutoDetectVoice] = useState(true);

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [chats, setChats] = useState([]);
  const [nextChatsCursor, setNextChatsCursor] = useState(null);
  const [activeChatId, setActiveChatId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [chatLocation, setChatLocation] = useState(null);

  const [draftText, setDraftText] = useState("");
  const [sending, setSending] = useState(false);
  const [errorBanner, setErrorBanner] = useState("");
  const [voiceState, setVoiceState] = useState("idle"); // idle | listening | processing | speaking
  const [voiceHealthy, setVoiceHealthy] = useState(null);
  const [speakingId, setSpeakingId] = useState(null);
  const [ttsBadge, setTtsBadge] = useState("");

  const [offlineBundle, setOfflineBundle] = useState(null);
  const [syncStatus, setSyncStatus] = useState("");

  const [showLocationModal, setShowLocationModal] = useState(false);
  const [reportMessageId, setReportMessageId] = useState(null);

  const audioRef = useRef(null);
  const audioUrlRef = useRef(null);
  const chatEndRef = useRef(null);

  // Track browser online/offline status
  useEffect(() => {
    const onOnline = () => setIsOnline(true);
    const onOffline = () => {
      setIsOnline(false);
      setAppMode("offline");
    };
    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
    };
  }, []);

  // Initialize local offline knowledge bundle
  useEffect(() => {
    initOfflineKnowledge()
      .then(({ bundle }) => setOfflineBundle(bundle))
      .catch(() => setOfflineBundle(null));
  }, []);

  // Check voice service health non-blockingly
  useEffect(() => {
    checkVoiceHealth().then((res) => setVoiceHealthy(res.ok));
  }, []);

  // Restore session on load
  useEffect(() => {
    let active = true;
    async function restore() {
      if (!navigator.onLine) {
        if (active) {
          setAuthChecking(false);
          setAppMode("offline");
        }
        return;
      }
      try {
        const me = await fetchMe();
        if (active) {
          setUser(me);
        }
      } catch {
        if (active) setUser(null);
      } finally {
        if (active) setAuthChecking(false);
      }
    }
    restore();
    return () => {
      active = false;
    };
  }, []);

  const loadChats = useCallback(async (cursor = null) => {
    try {
      const data = await listChats(cursor, 50);
      if (cursor) {
        setChats((prev) => [...prev, ...(data.conversations || [])]);
      } else {
        const list = data.conversations || [];
        setChats(list);
        if (list.length > 0 && !activeChatId) {
          setActiveChatId(list[0].conversation_id);
        }
      }
      setNextChatsCursor(data.next_cursor || null);
    } catch (err) {
      if (err.status === 401) {
        setUser(null);
      } else {
        setErrorBanner(formatApiErrorMessage(err));
      }
    }
  }, [activeChatId]);

  useEffect(() => {
    if (user && isOnline) {
      loadChats(null);
      syncOnlineKnowledge()
        .then((bundle) => {
          setOfflineBundle(bundle);
          setSyncStatus("Offline knowledge synced");
        })
        .catch(() => {
          // Keep existing valid cached bundle silently
        });
    }
  }, [user, isOnline, loadChats]);

  const loadConversation = useCallback(async (conversationId) => {
    if (!conversationId) {
      setMessages([]);
      setChatLocation(null);
      return;
    }
    try {
      const [hist, loc] = await Promise.all([
        getChatHistory(conversationId, null, 50),
        getChatLocation(conversationId).catch(() => ({ location: null }))
      ]);
      setMessages(hist.entries || []);
      setChatLocation(loc.location || null);
    } catch (err) {
      if (err.status === 401) {
        setUser(null);
      } else {
        setErrorBanner(formatApiErrorMessage(err));
      }
    }
  }, []);

  useEffect(() => {
    if (user && activeChatId && isOnline) {
      loadConversation(activeChatId);
    }
  }, [user, activeChatId, isOnline, loadConversation]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const stopSpeech = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current = null;
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current);
      audioUrlRef.current = null;
    }
    setSpeakingId(null);
    setVoiceState((prev) => (prev === "speaking" ? "idle" : prev));
  }, []);

  const playSpeech = useCallback(
    async (entryId, text, lang) => {
      stopSpeech();
      setSpeakingId(entryId);
      setVoiceState("speaking");
      setTtsBadge("");
      try {
        const res = await synthesizeSpeech(text, lang, "auto");
        const url = URL.createObjectURL(res.blob);
        audioUrlRef.current = url;
        const audio = new Audio(url);
        audioRef.current = audio;
        setTtsBadge(
          res.fallbackUsed
            ? `Voice: ${res.engine} (offline fallback)`
            : `Voice: ${res.engine}`
        );
        audio.addEventListener("ended", stopSpeech, { once: true });
        audio.addEventListener("error", stopSpeech, { once: true });
        await audio.play();
      } catch (err) {
        stopSpeech();
        setErrorBanner(err.message || "Unable to play voice output.");
      }
    },
    [stopSpeech]
  );

  const handleNewChat = async () => {
    setErrorBanner("");
    try {
      const created = await createChat();
      const chatObj = created.conversation || created;
      setChats((prev) => [chatObj, ...prev]);
      setActiveChatId(chatObj.conversation_id);
      setMessages([]);
      setChatLocation(null);
      return chatObj.conversation_id;
    } catch (err) {
      setErrorBanner(formatApiErrorMessage(err));
      return null;
    }
  };

  const handleRenameChat = async (conversationId, newTitle) => {
    try {
      await renameChat(conversationId, newTitle);
      setChats((prev) =>
        prev.map((c) =>
          c.conversation_id === conversationId ? { ...c, title: newTitle } : c
        )
      );
    } catch (err) {
      setErrorBanner(formatApiErrorMessage(err));
    }
  };

  const handleDeleteChat = async (conversationId) => {
    try {
      await deleteChat(conversationId);
      setChats((prev) => {
        const remaining = prev.filter((c) => c.conversation_id !== conversationId);
        if (activeChatId === conversationId) {
          setActiveChatId(remaining[0]?.conversation_id || null);
        }
        return remaining;
      });
    } catch (err) {
      setErrorBanner(formatApiErrorMessage(err));
    }
  };

  const submitQuestion = async (
    questionText,
    lang = language,
    existingPayload = null
  ) => {
    if (sending) return;
    setErrorBanner("");
    setSending(true);
    setVoiceState("processing");

    let targetChatId = activeChatId;
    if (!targetChatId) {
      targetChatId = await handleNewChat();
      if (!targetChatId) {
        setSending(false);
        setVoiceState("idle");
        return;
      }
    }

    const requestId =
      existingPayload?.request_id ||
      (crypto.randomUUID ? crypto.randomUUID() : `req-${Date.now()}`);

    const payload = existingPayload || {
      question: questionText,
      language: lang,
      request_id: requestId,
      ...(chatLocation
        ? {
            location: {
              latitude: Number(chatLocation.latitude),
              longitude: Number(chatLocation.longitude),
              confirmed: true
            }
          }
        : {})
    };

    if (!existingPayload) {
      setMessages((prev) => [
        ...prev,
        {
          entry_id: `local-user-${requestId}`,
          role: "user",
          content: questionText
        }
      ]);
    }

    try {
      const res = await sendChatMessage(targetChatId, payload);

      const isReplayed =
        Boolean(res.replayed) || res.status === "already_completed";

      // Refresh history to reconcile server-assigned message_id, automatic title, etc.
      await loadConversation(targetChatId);
      await loadChats(null);

      // If response isn't in history yet or has immediate transient fields, ensure it's visible
      if (!res.messages_saved && res.speech_text) {
        setMessages((prev) => [
          ...prev,
          {
            entry_id: `resp-${requestId}`,
            role: "assistant",
            ...res
          }
        ]);
      }

      // Never replay speech automatically if replayed or already_completed
      if (!isReplayed && res.speech_text && voiceHealthy) {
        playSpeech(`resp-${requestId}`, res.speech_text, res.language || lang);
      }
    } catch (err) {
      if (err.status === 401) {
        setUser(null);
      } else if (err.status === 409) {
        setErrorBanner(formatApiErrorMessage(err));
        await loadConversation(targetChatId);
      } else {
        const msg = formatApiErrorMessage(err);
        setErrorBanner(msg);
        setMessages((prev) => [
          ...prev,
          {
            entry_id: `err-${requestId}`,
            role: "assistant",
            response_kind: "unavailable",
            content: msg,
            temporary_failure: err.status === 503 || err.status === 0,
            isNetworkError: err.status === 0,
            retryPayload: payload
          }
        ]);
      }
    } finally {
      setSending(false);
      setVoiceState((prev) => (prev === "speaking" ? "speaking" : "idle"));
    }
  };

  const handleLogout = async () => {
    stopSpeech();
    await logoutSession().catch(() => {});
    clearAccountLocalData();
    setUser(null);
    setChats([]);
    setActiveChatId(null);
    setMessages([]);
    setChatLocation(null);
  };

  const handleLogoutAll = async () => {
    stopSpeech();
    await logoutAllSessions().catch(() => {});
    clearAccountLocalData();
    setUser(null);
    setChats([]);
    setActiveChatId(null);
    setMessages([]);
    setChatLocation(null);
  };

  const handleSyncKnowledge = async () => {
    setSyncStatus("syncing");
    try {
      const bundle = await syncOnlineKnowledge();
      setOfflineBundle(bundle);
      setSyncStatus(`Synced (${bundle.entry_count} records)`);
    } catch (err) {
      setSyncStatus("Sync failed; using previous valid cache");
    }
  };

  if (showSplash) {
    return <OpeningSplash onDone={() => setShowSplash(false)} />;
  }

  if (authChecking) {
    return (
      <div className="login-page">
        <div className="login-card" style={{ textAlign: "center" }}>
          <SproutIcon size={36} />
          <p>Restoring CropAdvisor session...</p>
        </div>
      </div>
    );
  }

  if (!user && appMode === "online") {
    return (
      <LoginScreen
        isOnline={isOnline}
        onAuthenticated={(me) => {
          setUser(me);
          setAppMode("online");
        }}
        onEnterOfflineMode={() => setAppMode("offline")}
      />
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        user={user}
        isOnline={isOnline}
        appMode={appMode}
        onChangeMode={setAppMode}
        chats={chats}
        activeChatId={activeChatId}
        hasMoreChats={Boolean(nextChatsCursor)}
        onLoadMoreChats={() => loadChats(nextChatsCursor)}
        onSelectChat={(id) => {
          setActiveChatId(id);
          setAppMode("online");
        }}
        onNewChat={handleNewChat}
        onRenameChat={handleRenameChat}
        onDeleteChat={handleDeleteChat}
        onSyncKnowledge={handleSyncKnowledge}
        syncStatus={syncStatus}
        onLogout={handleLogout}
        onLogoutAll={handleLogoutAll}
        onOpenLogin={() => setAppMode("online")}
      />

      <main className="main-pane">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn mobile-menu-btn"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open menu"
            >
              <MenuIcon />
            </button>

            <span className={`state-pill ${isOnline ? "online" : "offline"}`}>
              {isOnline ? "● Online" : "● Offline"}
            </span>

            {voiceState !== "idle" && (
              <span className={`state-pill ${voiceState}`}>
                {voiceState === "listening" && "● Listening"}
                {voiceState === "processing" && "● Processing"}
                {voiceState === "speaking" && "● Speaking"}
              </span>
            )}

            {ttsBadge && <span className="small-note">{ttsBadge}</span>}
          </div>

          <div className="topbar-right">
            {appMode === "online" && user && (
              <button
                type="button"
                className="btn-secondary btn-sm"
                onClick={() => {
                  if (!activeChatId) {
                    handleNewChat().then((id) => {
                      if (id) setShowLocationModal(true);
                    });
                  } else {
                    setShowLocationModal(true);
                  }
                }}
              >
                {chatLocation ? <CloudSunIcon size={16} /> : <MapPinIcon size={16} />}
                {chatLocation
                  ? chatLocation.label || "Farm Weather"
                  : "Set Farm Location"}
              </button>
            )}

            <div className="lang-select-group" role="group" aria-label="Language">
              {SUPPORTED_LANGUAGES.map((l) => (
                <button
                  key={l.code}
                  type="button"
                  className={language === l.code ? "active" : ""}
                  onClick={() => setLanguage(l.code)}
                >
                  {l.native}
                </button>
              ))}
            </div>
          </div>
        </header>

        {errorBanner && (
          <div
            className="status-banner error"
            style={{ margin: "0.75rem 1.25rem 0" }}
            role="alert"
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span>{errorBanner}</span>
              <button
                type="button"
                className="icon-btn"
                onClick={() => setErrorBanner("")}
                aria-label="Dismiss error"
              >
                ✕
              </button>
            </div>
          </div>
        )}

        {appMode === "offline" ? (
          <OfflinePanel
            bundle={offlineBundle}
            language={language}
            onLanguageChange={setLanguage}
            speakingId={speakingId}
            onPlaySpeech={playSpeech}
            onStopSpeech={stopSpeech}
            onVoiceStateChange={setVoiceState}
          />
        ) : (
          <>
            <div className="chat-scroll">
              {messages.length === 0 ? (
                <div className="empty-state">
                  <SproutIcon size={40} />
                  <h2>Welcome to CropAdvisor</h2>
                  <p className="muted-text">
                    Tap the microphone to ask about crop symptoms, soil care, or
                    farm weather in English, தமிழ், or ಕನ್ನಡ.
                  </p>
                  <div className="sample-prompts">
                    {(SAMPLE_QUESTIONS[language] || SAMPLE_QUESTIONS.en).map(
                      (q) => (
                        <button
                          key={q}
                          type="button"
                          className="sample-chip"
                          onClick={() => submitQuestion(q, language)}
                          disabled={sending}
                        >
                          {q}
                        </button>
                      )
                    )}
                  </div>
                </div>
              ) : (
                messages.map((item) => (
                  <MessageCard
                    key={item.entry_id}
                    item={item}
                    speakingId={speakingId}
                    onPlaySpeech={playSpeech}
                    onStopSpeech={stopSpeech}
                    onAskFollowUp={(q) => submitQuestion(q, language)}
                    onOpenLocation={() => setShowLocationModal(true)}
                    onRetryFailed={(failedItem) =>
                      submitQuestion(
                        failedItem.retryPayload.question,
                        failedItem.retryPayload.language,
                        failedItem.retryPayload
                      )
                    }
                    onOpenReport={(msgId) => setReportMessageId(msgId)}
                  />
                ))
              )}
              <div ref={chatEndRef} />
            </div>

            <VoiceMicBar
              language={language}
              autoDetectVoice={autoDetectVoice}
              onToggleAutoDetect={setAutoDetectVoice}
              onLanguageConfirmed={setLanguage}
              onSubmitQuestion={submitQuestion}
              disabled={!isOnline}
              isBusy={sending}
              onVoiceStateChange={setVoiceState}
              draftText={draftText}
              onDraftTextChange={setDraftText}
            />
          </>
        )}
      </main>

      {showLocationModal && activeChatId && (
        <LocationWeatherModal
          conversationId={activeChatId}
          language={language}
          currentLocation={chatLocation}
          onLocationSaved={(loc) => setChatLocation(loc)}
          onClose={() => setShowLocationModal(false)}
        />
      )}

      {reportMessageId && (
        <ReportModal
          messageId={reportMessageId}
          onClose={() => setReportMessageId(null)}
        />
      )}
    </div>
  );
}
