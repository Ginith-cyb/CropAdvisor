import { splitTextForTts } from "./ttsChunker.js";

/**
 * Sequential chunked TTS playback controller with next-chunk prefetching.
 *
 * Guarantees:
 * - At most ONE synthesis request in flight at any point in time.
 * - Playback begins immediately once chunk 0 arrives.
 * - Next chunk is prefetched while the current chunk plays.
 * - Clean cancellation, AbortController teardown, and object URL revocation.
 * - Never enters "speaking" state when no audio is actually playing.
 */
export function createTtsPlaybackController({
  synthesize,
  onStateChange,
  createObjectUrl = (blob) => URL.createObjectURL(blob),
  revokeObjectUrl = (url) => URL.revokeObjectURL(url),
  createAudio = (url) => new Audio(url),
  chunkConfig = {}
}) {
  let sessionCounter = 0;
  let activeSessionId = 0;
  let activeEntryId = null;
  let activeLanguage = null;
  let activeMode = null;
  let activeController = null;
  let activeAudio = null;
  const activeUrls = new Set();
  let currentState = "idle";

  function emitState(next) {
    currentState = next.state;
    onStateChange({
      state: next.state,
      entryId: next.entryId ?? null,
      engine: next.engine ?? null,
      fallbackUsed: Boolean(next.fallbackUsed),
      fallbackReason: next.fallbackReason ?? null,
      chunkIndex: next.chunkIndex ?? 0,
      totalChunks: next.totalChunks ?? 0,
      error: next.error ?? null
    });
  }

  function cleanupMedia() {
    if (activeAudio) {
      try {
        activeAudio.onended = null;
        activeAudio.onerror = null;
        activeAudio.onplaying = null;
        activeAudio.pause();
        if (typeof activeAudio.removeAttribute === "function") {
          activeAudio.removeAttribute("src");
        }
        if (typeof activeAudio.load === "function") {
          activeAudio.load();
        }
      } catch {
        // Ignore cleanup errors on detached audio elements
      }
      activeAudio = null;
    }

    for (const url of activeUrls) {
      try {
        revokeObjectUrl(url);
      } catch {
        // Ignore URL revocation errors
      }
    }
    activeUrls.clear();
  }

  function stop({ silent = false } = {}) {
    const wasActive =
      currentState === "generating" ||
      currentState === "speaking" ||
      currentState === "stopping";

    sessionCounter += 1;
    activeSessionId = sessionCounter;
    activeEntryId = null;
    activeLanguage = null;
    activeMode = null;

    if (wasActive && !silent) {
      emitState({ state: "stopping", entryId: null });
    }

    if (activeController) {
      try {
        activeController.abort();
      } catch {
        // Ignore abort errors
      }
      activeController = null;
    }

    cleanupMedia();

    if (!silent) {
      emitState({ state: "idle", entryId: null });
    } else {
      currentState = "idle";
    }
  }

  function playSingleAudio(blob, sessionId, signal, onActuallyPlaying) {
    const url = createObjectUrl(blob);
    activeUrls.add(url);
    const audio = createAudio(url);
    activeAudio = audio;

    return new Promise((resolve, reject) => {
      let settled = false;
      let startedPlaying = false;

      const finish = (fn, value) => {
        if (settled) return;
        settled = true;
        audio.onended = null;
        audio.onerror = null;
        audio.onplaying = null;
        if (activeAudio === audio) {
          activeAudio = null;
        }
        if (activeUrls.has(url)) {
          try {
            revokeObjectUrl(url);
          } catch {
            // Ignore URL revocation errors
          }
          activeUrls.delete(url);
        }
        fn(value);
      };

      const markPlaying = () => {
        if (startedPlaying || settled) return;
        if (sessionId !== activeSessionId || signal.aborted) return;
        startedPlaying = true;
        onActuallyPlaying();
      };

      audio.onplaying = markPlaying;
      audio.onended = () => finish(resolve, undefined);
      audio.onerror = () =>
        finish(reject, new Error("Audio playback failed."));

      if (signal.aborted || sessionId !== activeSessionId) {
        finish(reject, Object.assign(new Error("Aborted"), { name: "AbortError" }));
        return;
      }

      Promise.resolve()
        .then(() => audio.play())
        .then(() => {
          // Some environments/mocks resolve play() without firing onplaying
          if (!audio.paused && !audio.ended) {
            markPlaying();
          }
        })
        .catch((err) => {
          finish(reject, err);
        });
    });
  }

  async function play(entryId, text, language, options = {}) {
    const requestedMode = options?.mode || "auto";
    const mode =
      requestedMode === "offline" || requestedMode === "online"
        ? requestedMode
        : "auto";

    // Prevent duplicate concurrent requests for the exact same active entry/language/mode
    if (
      activeEntryId === entryId &&
      activeLanguage === language &&
      activeMode === mode &&
      (currentState === "generating" || currentState === "speaking")
    ) {
      return;
    }

    stop({ silent: true });

    const chunks = splitTextForTts(text, language, chunkConfig);
    if (chunks.length === 0) {
      emitState({
        state: "error",
        entryId: null,
        error: "No speech text available."
      });
      return;
    }

    const sessionId = ++sessionCounter;
    activeSessionId = sessionId;
    activeEntryId = entryId;
    activeLanguage = language;
    activeMode = mode;
    const controller = new AbortController();
    activeController = controller;

    let lastMeta = {
      engine: null,
      fallbackUsed: false,
      fallbackReason: null
    };

    try {
      emitState({
        state: "generating",
        entryId,
        chunkIndex: 0,
        totalChunks: chunks.length
      });

      // Request #1: generate chunk 0 before playback starts
      let currentResult = await synthesize(chunks[0], language, mode, {
        signal: controller.signal
      });

      if (sessionId !== activeSessionId || controller.signal.aborted) {
        return;
      }

      for (let i = 0; i < chunks.length; i += 1) {
        if (sessionId !== activeSessionId || controller.signal.aborted) {
          return;
        }

        lastMeta = {
          engine: currentResult.engine || "unknown",
          fallbackUsed: Boolean(currentResult.fallbackUsed),
          fallbackReason: currentResult.fallbackReason || null
        };

        // Start prefetching ONLY chunk i+1 while chunk i plays (max 1 request in flight)
        let nextSettled = false;
        let nextPromise = null;
        if (i + 1 < chunks.length) {
          nextPromise = synthesize(chunks[i + 1], language, mode, {
            signal: controller.signal
          }).then(
            (data) => {
              nextSettled = true;
              return { ok: true, data };
            },
            (err) => {
              nextSettled = true;
              return { ok: false, err };
            }
          );
        }

        await playSingleAudio(
          currentResult.blob,
          sessionId,
          controller.signal,
          () => {
            emitState({
              state: "speaking",
              entryId,
              engine: lastMeta.engine,
              fallbackUsed: lastMeta.fallbackUsed,
              fallbackReason: lastMeta.fallbackReason,
              chunkIndex: i,
              totalChunks: chunks.length
            });
          }
        );

        if (sessionId !== activeSessionId || controller.signal.aborted) {
          return;
        }

        if (nextPromise) {
          if (!nextSettled) {
            // Never display "Speaking" while waiting for the next chunk
            emitState({
              state: "generating",
              entryId,
              engine: lastMeta.engine,
              fallbackUsed: lastMeta.fallbackUsed,
              fallbackReason: lastMeta.fallbackReason,
              chunkIndex: i + 1,
              totalChunks: chunks.length
            });
          }
          const nextOutcome = await nextPromise;
          if (sessionId !== activeSessionId || controller.signal.aborted) {
            return;
          }
          if (!nextOutcome.ok) {
            throw nextOutcome.err;
          }
          currentResult = nextOutcome.data;
        }
      }

      if (sessionId === activeSessionId && !controller.signal.aborted) {
        activeEntryId = null;
        activeLanguage = null;
        activeMode = null;
        activeController = null;
        emitState({
          state: "completed",
          entryId: null,
          engine: lastMeta.engine,
          fallbackUsed: lastMeta.fallbackUsed,
          fallbackReason: lastMeta.fallbackReason,
          chunkIndex: chunks.length,
          totalChunks: chunks.length
        });
      }
    } catch (err) {
      if (
        sessionId !== activeSessionId ||
        controller.signal.aborted ||
        err?.name === "AbortError"
      ) {
        return;
      }

      // Abort any in-flight prefetched chunk immediately on error
      try {
        controller.abort();
      } catch {
        // Ignore abort errors
      }
      cleanupMedia();
      activeEntryId = null;
      activeLanguage = null;
      activeMode = null;
      activeController = null;

      if (err?.name === "NotAllowedError") {
        emitState({
          state: "error",
          entryId: null,
          error: "Browser blocked automatic playback. Tap Play Voice to listen."
        });
        return;
      }

      emitState({
        state: "error",
        entryId: null,
        error: err?.message || "Unable to play voice output."
      });
    }
  }

  return {
    play,
    stop,
    getState: () => currentState,
    getActiveEntryId: () => activeEntryId
  };
}
