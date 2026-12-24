import React, { useState } from "react";
import {
  clearChatLocation,
  fetchWeather,
  formatApiErrorMessage,
  saveChatLocation,
  searchLocations
} from "../services/api.js";
import { CloudSunIcon, MapPinIcon } from "./Icons.jsx";

export default function LocationWeatherModal({
  conversationId,
  language,
  currentLocation,
  onLocationSaved,
  onClose
}) {
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState([]);
  const [searching, setSearching] = useState(false);
  const [saving, setSaving] = useState(false);
  const [weatherLoading, setWeatherLoading] = useState(false);
  const [weatherData, setWeatherData] = useState(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [manualLat, setManualLat] = useState(
    currentLocation?.latitude ? String(currentLocation.latitude) : ""
  );
  const [manualLon, setManualLon] = useState(
    currentLocation?.longitude ? String(currentLocation.longitude) : ""
  );

  const handleSearch = async (e) => {
    e.preventDefault();
    if (query.trim().length < 2) {
      setErrorMsg("Enter at least 2 characters to search for a place.");
      return;
    }
    setSearching(true);
    setErrorMsg("");
    try {
      const res = await searchLocations(query.trim(), language);
      setCandidates(res.candidates || []);
      if (!res.candidates?.length) {
        setErrorMsg("No matching places found. Try a nearby town or enter coordinates.");
      }
    } catch (err) {
      setErrorMsg(formatApiErrorMessage(err));
    } finally {
      setSearching(false);
    }
  };

  const handleDeviceGps = () => {
    if (!navigator.geolocation) {
      setErrorMsg("Geolocation is not supported by this browser.");
      return;
    }
    setErrorMsg("");
    setSearching(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setSearching(false);
        const lat = Number(pos.coords.latitude.toFixed(5));
        const lon = Number(pos.coords.longitude.toFixed(5));
        setManualLat(String(lat));
        setManualLon(String(lon));
        setCandidates([
          {
            label: `Device GPS (${lat}, ${lon})`,
            latitude: lat,
            longitude: lon
          }
        ]);
      },
      () => {
        setSearching(false);
        setErrorMsg(
          "Location permission was denied or unavailable. Use manual search below."
        );
      },
      { enableHighAccuracy: false, timeout: 10000 }
    );
  };

  const confirmCandidate = async (candidate) => {
    if (!conversationId) return;
    setSaving(true);
    setErrorMsg("");
    try {
      const payload = {
        latitude: Number(candidate.latitude),
        longitude: Number(candidate.longitude),
        confirmed: true
      };
      if (candidate.selection_token) {
        payload.selection_token = candidate.selection_token;
      }
      const res = await saveChatLocation(conversationId, payload);
      onLocationSaved(res.location);
      await loadWeatherFor(res.location);
    } catch (err) {
      setErrorMsg(formatApiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const handleManualConfirm = async (e) => {
    e.preventDefault();
    const lat = Number(manualLat);
    const lon = Number(manualLon);
    if (
      Number.isNaN(lat) ||
      Number.isNaN(lon) ||
      lat < -90 ||
      lat > 90 ||
      lon < -180 ||
      lon > 180
    ) {
      setErrorMsg("Enter valid latitude (-90 to 90) and longitude (-180 to 180).");
      return;
    }
    await confirmCandidate({ latitude: lat, longitude: lon });
  };

  const handleClear = async () => {
    if (!conversationId) return;
    setSaving(true);
    setErrorMsg("");
    try {
      await clearChatLocation(conversationId);
      onLocationSaved(null);
      setWeatherData(null);
    } catch (err) {
      setErrorMsg(formatApiErrorMessage(err));
    } finally {
      setSaving(false);
    }
  };

  const loadWeatherFor = async (loc = currentLocation) => {
    if (!loc) return;
    setWeatherLoading(true);
    setErrorMsg("");
    try {
      const data = await fetchWeather({
        latitude: loc.latitude,
        longitude: loc.longitude,
        confirmed: true
      });
      setWeatherData(data);
    } catch (err) {
      setErrorMsg(formatApiErrorMessage(err));
    } finally {
      setWeatherLoading(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Farm location and weather">
      <div className="modal-card">
        <div className="modal-header">
          <h2>
            <MapPinIcon size={20} /> Farm Location &amp; Weather
          </h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            ✕
          </button>
        </div>

        {errorMsg && (
          <div className="status-banner error" role="alert">
            <p>{errorMsg}</p>
          </div>
        )}

        {currentLocation ? (
          <div className="status-banner info">
            <p>
              <strong>Confirmed Farm Location:</strong>{" "}
              {currentLocation.label ||
                `${currentLocation.latitude}, ${currentLocation.longitude}`}
            </p>
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn-primary btn-sm"
                onClick={() => loadWeatherFor(currentLocation)}
                disabled={weatherLoading}
              >
                <CloudSunIcon size={16} />
                {weatherLoading ? "Loading Weather..." : "Check Farm Weather"}
              </button>
              <button
                type="button"
                className="btn-danger btn-sm"
                onClick={handleClear}
                disabled={saving}
              >
                Clear Location
              </button>
            </div>
          </div>
        ) : (
          <p className="small-note">
            Confirm your farm location so CropAdvisor can retrieve local weather
            forecasts and historical comparisons.
          </p>
        )}

        <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn-secondary"
            onClick={handleDeviceGps}
            disabled={searching || saving}
          >
            Use My Device Location (GPS)
          </button>
        </div>

        <form onSubmit={handleSearch} style={{ display: "flex", gap: "0.5rem" }}>
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search village, town, or district (e.g. Mysuru)..."
            style={{
              flex: 1,
              padding: "0.55rem 0.75rem",
              borderRadius: "var(--radius-sm)",
              border: "1px solid var(--border-soft)"
            }}
          />
          <button type="submit" className="btn-primary" disabled={searching}>
            {searching ? "Searching..." : "Search"}
          </button>
        </form>

        {candidates.length > 0 && (
          <div className="candidate-list">
            {candidates.map((c, idx) => (
              <div key={idx} className="candidate-item">
                <div>
                  <strong>
                    {c.label ||
                      c.display_name ||
                      [c.name, c.admin1, c.country].filter(Boolean).join(", ") ||
                      `${c.latitude}, ${c.longitude}`}
                  </strong>
                  <div className="small-note">
                    Lat: {c.latitude}, Lon: {c.longitude}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-primary btn-sm"
                  onClick={() => confirmCandidate(c)}
                  disabled={saving}
                >
                  Confirm Location
                </button>
              </div>
            ))}
          </div>
        )}

        <form
          onSubmit={handleManualConfirm}
          style={{
            display: "flex",
            gap: "0.5rem",
            flexWrap: "wrap",
            alignItems: "center",
            borderTop: "1px solid var(--border-soft)",
            paddingTop: "0.75rem"
          }}
        >
          <span className="small-note">Or coordinates:</span>
          <input
            type="number"
            step="any"
            value={manualLat}
            onChange={(e) => setManualLat(e.target.value)}
            placeholder="Latitude"
            style={{ width: "110px", padding: "0.4rem" }}
          />
          <input
            type="number"
            step="any"
            value={manualLon}
            onChange={(e) => setManualLon(e.target.value)}
            placeholder="Longitude"
            style={{ width: "110px", padding: "0.4rem" }}
          />
          <button type="submit" className="btn-outline btn-sm" disabled={saving}>
            Save Coordinates
          </button>
        </form>

        {weatherData && (
          <div className="report-section">
            <h3>Weather Details</h3>
            {weatherData.status && weatherData.status !== "ok" && weatherData.notice && (
              <p>{weatherData.notice}</p>
            )}
            {weatherData.summary && <p>{weatherData.summary}</p>}
            <div className="small-note">
              {weatherData.source && <div>Source: {weatherData.source}</div>}
              {weatherData.retrieved_at && (
                <div>Retrieved: {weatherData.retrieved_at}</div>
              )}
              {weatherData.timezone && (
                <div>Timezone: {weatherData.timezone}</div>
              )}
              {weatherData.relevant_date && (
                <div>Date: {weatherData.relevant_date}</div>
              )}
              {typeof weatherData.is_historical === "boolean" && (
                <div>
                  Type:{" "}
                  {weatherData.is_historical
                    ? "Historical model estimate"
                    : "Forecast / current"}
                </div>
              )}
            </div>
            <p className="small-note" style={{ marginTop: "0.5rem" }}>
              Note: Maximum hourly precipitation probability is not whole-day
              rainfall probability, and modelled soil moisture is not a direct
              field measurement.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
