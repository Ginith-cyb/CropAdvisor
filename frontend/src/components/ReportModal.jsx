import React, { useEffect, useState } from "react";
import {
  downloadReportPdf,
  formatApiErrorMessage,
  getReportPreview,
  prepareReport
} from "../services/api.js";
import { FileTextIcon } from "./Icons.jsx";

export default function ReportModal({ messageId, onClose }) {
  const [loading, setLoading] = useState(true);
  const [downloading, setDownloading] = useState(false);
  const [reportData, setReportData] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");

  useEffect(() => {
    let active = true;
    async function load() {
      setLoading(true);
      setErrorMsg("");
      try {
        await prepareReport(messageId);
        const preview = await getReportPreview(messageId);
        if (active) setReportData(preview);
      } catch (err) {
        if (active) setErrorMsg(formatApiErrorMessage(err));
      } finally {
        if (active) setLoading(false);
      }
    }
    if (messageId) load();
    return () => {
      active = false;
    };
  }, [messageId]);

  const handleDownload = async () => {
    setDownloading(true);
    setErrorMsg("");
    try {
      await downloadReportPdf(messageId);
    } catch (err) {
      setErrorMsg(formatApiErrorMessage(err));
    } finally {
      setDownloading(false);
    }
  };

  const report = reportData?.report;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="English Advisory Report">
      <div className="modal-card">
        <div className="modal-header">
          <h2>
            <FileTextIcon size={20} /> English Advisory Report
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>

        {loading && (
          <div className="status-banner info">
            Generating English advisory report...
          </div>
        )}

        {errorMsg && (
          <div className="status-banner error" role="alert">
            <p>{errorMsg}</p>
          </div>
        )}

        {report && (
          <>
            <div className="small-note">
              Original language: {reportData.original_language?.toUpperCase()} •
              Report language: English • Generated: {reportData.created_at}
            </div>

            {report.title && (
              <div className="report-section">
                <h3>{report.title}</h3>
                {report.summary && <p style={{ margin: 0 }}>{report.summary}</p>}
              </div>
            )}

            {report.advice && (
              <div className="report-section">
                <h3>Advisory Guidance</h3>
                <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{report.advice}</p>
              </div>
            )}

            {Array.isArray(report.recommended_actions) &&
              report.recommended_actions.length > 0 && (
                <div className="report-section">
                  <h3>Recommended Actions</h3>
                  <ul>
                    {report.recommended_actions.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

            {Array.isArray(report.precautions) &&
              report.precautions.length > 0 && (
                <div className="report-section">
                  <h3>Safety Precautions</h3>
                  <ul>
                    {report.precautions.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

            {reportData.weather && (
              <div className="report-section">
                <h3>Stored Weather Snapshot</h3>
                <p style={{ margin: 0 }} className="small-note">
                  {JSON.stringify(reportData.weather)}
                </p>
              </div>
            )}

            {Array.isArray(reportData.sources) &&
              reportData.sources.length > 0 && (
                <div className="report-section">
                  <h3>Sources</h3>
                  <ul>
                    {reportData.sources.map((s, i) => (
                      <li key={i}>
                        {s.source_name || s.source_url} ({s.review_status})
                      </li>
                    ))}
                  </ul>
                </div>
              )}

            <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
              <button type="button" className="btn-outline" onClick={onClose}>
                Close
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={handleDownload}
                disabled={downloading}
              >
                {downloading ? "Downloading PDF..." : "Download English PDF"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
