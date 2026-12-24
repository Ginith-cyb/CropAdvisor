import React, { useEffect } from "react";
import { SproutIcon } from "./Icons.jsx";

export default function OpeningSplash({ onDone }) {
  useEffect(() => {
    const timer = setTimeout(() => {
      onDone();
    }, 1500);
    return () => clearTimeout(timer);
  }, [onDone]);

  return (
    <div className="splash-overlay" role="status" aria-label="Loading CropAdvisor">
      <div className="splash-card">
        <div className="splash-sun" aria-hidden="true" />
        <div className="splash-sprout">
          <SproutIcon size={56} />
        </div>
        <h1 className="splash-title">CropAdvisor</h1>
        <p className="splash-subtitle">
          Multilingual Voice Agricultural Advisory
        </p>
        <div className="splash-langs">English • தமிழ் • ಕನ್ನಡ</div>
        <button type="button" className="btn-link splash-skip" onClick={onDone}>
          Skip intro
        </button>
      </div>
    </div>
  );
}
