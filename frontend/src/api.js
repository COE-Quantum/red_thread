import { reportApiError } from "./sentry";

// Base URL for every backend request. Override it per environment with
// VITE_API_BASE_URL (for example, http://127.0.0.1:8000/api/v1).
export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000/api/v1").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, details = {}) { super(message); Object.assign(this, details); }
}

/**
 * Shared client for all backend endpoints.
 * The backend always returns { success, data, error, request_id }; this helper
 * unwraps `data` and converts backend errors into ApiError instances.
 */
export async function api(path, { method = "GET", body, timeoutMs = 20000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(API_BASE + path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
    });
    const envelope = await response.json().catch(() => null);
    if (!response.ok || !envelope?.success) throw envelopeError(response.status, envelope);
    return envelope.data;
  } catch (error) {
    throw reported(error);
  } finally { clearTimeout(timer); }
}

/** The error to throw for a failed request, after telling Sentry about it (if it is on). */
function reported(error) {
  const failure = error.name === "AbortError"
    ? new ApiError("The backend took too long to respond.", { code: "TIMEOUT" })
    : error;
  reportApiError(failure);
  return failure;
}

function envelopeError(status, envelope) {
  const error = envelope?.error;
  return new ApiError(error?.message || `Request failed (${status})`, { code: error?.code, details: error?.details || [], status, requestId: envelope?.request_id });
}

/**
 * POST a question to /sessions/{id}/dialogue/stream and read its Server-Sent Events.
 * onText(text) receives the reply shown so far (already leak-checked by the backend);
 * a "reset" event (the model's answer was rejected and is being retried) clears it.
 * Resolves with the same `data` POST /dialogue returns; its npc_response is the final text.
 * Errors found before the model runs come back as normal JSON envelopes and throw ApiError.
 */
export async function streamDialogue(path, body, onText, { timeoutMs = 180000 } = {}) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(API_BASE + path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: controller.signal,
    });
    if (!(response.headers.get("content-type") || "").startsWith("text/event-stream")) {
      throw envelopeError(response.status, await response.json().catch(() => null));
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let text = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const event = /^event: (.*)$/m.exec(block)?.[1];
        const raw = /^data: (.*)$/m.exec(block)?.[1];
        if (!event || raw === undefined) continue;
        const data = JSON.parse(raw);
        if (event === "delta") { text += data.text; onText(text); }
        else if (event === "reset") { text = ""; onText(text); }
        else if (event === "done") return data.data;
        else if (event === "error") throw envelopeError(response.status, data);
      }
    }
    throw new ApiError("The reply stream ended unexpectedly.", { code: "STREAM_ENDED" });
  } catch (error) {
    throw reported(error);
  } finally { clearTimeout(timer); }
}

export const SESSION_KEY = "red-thread-session-v1";

/**
 * GET /sessions/{session_id} resumes the session stored by this browser.
 * POST /sessions creates a new session when none exists or the backend returns
 * SESSION_NOT_FOUND after an in-memory backend restart.
 */
export async function getOrCreateSession(caseId) {
  const stored = localStorage.getItem(SESSION_KEY);
  if (stored) {
    try { return await api(`/sessions/${encodeURIComponent(stored)}`); }
    catch (error) { if (error.status !== 404) throw error; }
  }
  const created = await api("/sessions", { method: "POST", body: { case_id: caseId } });
  localStorage.setItem(SESSION_KEY, created.session_id);
  return created.state;
}
