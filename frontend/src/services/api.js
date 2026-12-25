import { API_BASE } from "../config.js";

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, code = null } = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

export function formatApiErrorMessage(err) {
  if (!err) return "Something went wrong. Please try again.";
  if (err.status === 401) {
    return "Your session has expired. Please sign in with Google again.";
  }
  if (err.status === 403) {
    return "Access denied. Check that your frontend origin is permitted.";
  }
  if (err.status === 404) {
    return "The requested conversation or report was not found.";
  }
  if (err.status === 409) {
    return "Conversation state changed. Refreshing conversation history...";
  }
  if (err.status === 413) {
    return "Request exceeds the allowed size limit.";
  }
  if (err.status === 422) {
    return typeof err.detail === "string"
      ? err.detail
      : "Invalid input. Please check your question or location.";
  }
  if (err.status === 429) {
    return "Too many requests right now. Please wait a moment and try again.";
  }
  if (err.status === 503) {
    return "Service is temporarily unavailable. You can retry or switch to Offline Guidance.";
  }
  return err.message || "Network or server error. Please check your connection.";
}

async function apiRequest(path, { method = "GET", body, signal } = {}) {
  const options = {
    method,
    credentials: "include",
    signal
  };

  if (body !== undefined) {
    options.headers = {
      "Content-Type": "application/json"
    };
    options.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, options);
  } catch (networkErr) {
    throw new ApiError("Unable to reach CropAdvisor backend.", {
      status: 0,
      code: "network_error"
    });
  }

  if (!response.ok) {
    const errorData = await response.json().catch(() => ({}));
    const detail =
      typeof errorData.detail === "string"
        ? errorData.detail
        : Array.isArray(errorData.detail)
          ? errorData.detail.map((d) => d.msg).filter(Boolean).join("; ")
          : null;
    throw new ApiError(detail || `Request failed (${response.status})`, {
      status: response.status,
      detail
    });
  }

  return response.json();
}

export function checkBackendHealth() {
  return apiRequest("/health");
}

export function fetchMe() {
  return apiRequest("/auth/me");
}

export function requestAuthChallenge() {
  return apiRequest("/auth/challenge", { method: "POST" });
}

export function loginWithGoogle(credential, nonce) {
  return apiRequest("/auth/google", {
    method: "POST",
    body: { credential, nonce }
  });
}

export function logoutSession() {
  return apiRequest("/auth/logout", { method: "POST" });
}

export function logoutAllSessions() {
  return apiRequest("/auth/logout-all", { method: "POST" });
}

export function listChats(cursor = null, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return apiRequest(`/chats?${params.toString()}`);
}

export function createChat(title = null) {
  return apiRequest("/chats", {
    method: "POST",
    body: title ? { title } : {}
  });
}

export function getChat(conversationId) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}`);
}

export function renameChat(conversationId, title) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}`, {
    method: "PATCH",
    body: { title }
  });
}

export function deleteChat(conversationId) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}`, {
    method: "DELETE"
  });
}

export function getChatHistory(conversationId, cursor = null, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return apiRequest(
    `/chats/${encodeURIComponent(conversationId)}/history?${params.toString()}`
  );
}

export function sendChatMessage(conversationId, payload) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}/messages`, {
    method: "POST",
    body: payload
  });
}

export function searchLocations(query, language = "en") {
  const params = new URLSearchParams({
    q: query,
    language
  });
  return apiRequest(`/locations/search?${params.toString()}`);
}

export function getChatLocation(conversationId) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}/location`);
}

export function saveChatLocation(conversationId, locationPayload) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}/location`, {
    method: "PATCH",
    body: locationPayload
  });
}

export function clearChatLocation(conversationId) {
  return apiRequest(`/chats/${encodeURIComponent(conversationId)}/location`, {
    method: "DELETE"
  });
}

export function fetchWeather(locationPayload) {
  return apiRequest("/weather", {
    method: "POST",
    body: {
      latitude: Number(locationPayload.latitude),
      longitude: Number(locationPayload.longitude),
      confirmed: Boolean(locationPayload.confirmed)
    }
  });
}

export function prepareReport(messageId) {
  return apiRequest(`/reports/${encodeURIComponent(messageId)}`, {
    method: "POST"
  });
}

export function getReportPreview(messageId) {
  return apiRequest(`/reports/${encodeURIComponent(messageId)}`);
}

export async function downloadReportPdf(messageId) {
  const response = await fetch(
    `${API_BASE}/reports/${encodeURIComponent(messageId)}/pdf`,
    { credentials: "include" }
  );

  if (!response.ok) {
    const err = await response.json().catch(() => ({}));
    throw new ApiError(err.detail || "Report download failed", {
      status: response.status,
      detail: err.detail || null
    });
  }

  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `CropAdvisor_${messageId}.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
