import React, { useCallback, useEffect, useRef, useState } from "react";
import { GOOGLE_CLIENT_ID } from "../config.js";
import {
  requestAuthChallenge,
  loginWithGoogle,
  fetchMe,
  formatApiErrorMessage
} from "../services/api.js";
import { SproutIcon } from "./Icons.jsx";

export default function LoginScreen({
  isOnline,
  onAuthenticated,
  onEnterOfflineMode
}) {
  const buttonRef = useRef(null);
  const nonceRef = useRef(null);
  const [status, setStatus] = useState("idle"); // idle | ready | signing_in | error
  const [errorMsg, setErrorMsg] = useState("");

  const initGoogleSignIn = useCallback(async () => {
    if (!isOnline) {
      setStatus("error");
      setErrorMsg(
        "Internet connection is required for Google sign-in. You can still use Offline Crop Guidance."
      );
      return;
    }

    if (!GOOGLE_CLIENT_ID) {
      setStatus("error");
      setErrorMsg(
        "VITE_GOOGLE_CLIENT_ID is not configured in frontend/.env.local."
      );
      return;
    }

    setStatus("idle");
    setErrorMsg("");

    try {
      const challenge = await requestAuthChallenge();
      nonceRef.current = challenge.nonce;

      const waitForGsi = () =>
        new Promise((resolve, reject) => {
          let attempts = 0;
          const check = () => {
            if (window.google?.accounts?.id) {
              resolve(window.google.accounts.id);
              return;
            }
            attempts += 1;
            if (attempts > 40) {
              reject(new Error("Google Identity Services script failed to load."));
              return;
            }
            setTimeout(check, 150);
          };
          check();
        });

      const gsi = await waitForGsi();
      gsi.initialize({
        client_id: GOOGLE_CLIENT_ID,
        nonce: challenge.nonce,
        callback: async (response) => {
          if (!response?.credential) {
            setStatus("error");
            setErrorMsg("Google sign-in did not return a credential.");
            return;
          }
          setStatus("signing_in");
          setErrorMsg("");
          try {
            await loginWithGoogle(response.credential, nonceRef.current);
            const user = await fetchMe();
            onAuthenticated(user);
          } catch (err) {
            setStatus("error");
            setErrorMsg(formatApiErrorMessage(err));
          }
        }
      });

      if (buttonRef.current) {
        buttonRef.current.innerHTML = "";
        gsi.renderButton(buttonRef.current, {
          theme: "outline",
          size: "large",
          text: "signin_with",
          shape: "pill",
          width: 280
        });
      }
      setStatus("ready");
    } catch (err) {
      setStatus("error");
      setErrorMsg(formatApiErrorMessage(err));
    }
  }, [isOnline, onAuthenticated]);

  useEffect(() => {
    initGoogleSignIn();
  }, [initGoogleSignIn]);

  return (
    <main className="login-page">
      <section className="login-card" aria-labelledby="login-heading">
        <div className="login-brand">
          <div className="brand-badge">
            <SproutIcon size={34} />
          </div>
          <div>
            <h1 id="login-heading">CropAdvisor</h1>
            <p className="muted-text">
              Voice-first agricultural guidance in English, Tamil &amp; Kannada
            </p>
          </div>
        </div>

        <div className="login-highlights">
          <div className="highlight-pill">Crop &amp; Symptom Advisory</div>
          <div className="highlight-pill">Farm Weather Insights</div>
          <div className="highlight-pill">English PDF Reports</div>
          <div className="highlight-pill">Offline Knowledge Backup</div>
        </div>

        <div className="login-auth-box">
          <h2>Sign in to your farm workspace</h2>
          <p className="small-note">
            Sign in securely with Google to save farm conversations, sync
            offline knowledge, and generate PDF field reports.
          </p>

          {status === "signing_in" && (
            <div className="status-banner info">
              Verifying Google session with CropAdvisor...
            </div>
          )}

          {errorMsg && (
            <div className="status-banner error" role="alert">
              <p>{errorMsg}</p>
              {isOnline && (
                <button
                  type="button"
                  className="btn-secondary btn-sm"
                  onClick={initGoogleSignIn}
                >
                  Refresh Sign-In
                </button>
              )}
            </div>
          )}

          <div className="google-btn-slot" ref={buttonRef} />

          {!isOnline && (
            <div className="status-banner warning">
              You are currently offline. New Google sign-in requires internet
              connectivity.
            </div>
          )}
        </div>

        <div className="login-offline-footer">
          <p className="small-note">
            Disconnected in the field? Access 18 pre-cached crop guidance
            records without signing in.
          </p>
          <button
            type="button"
            className="btn-outline"
            onClick={onEnterOfflineMode}
          >
            Open Offline Crop Guidance
          </button>
        </div>
      </section>
    </main>
  );
}
