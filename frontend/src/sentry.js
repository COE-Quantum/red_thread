import * as Sentry from "@sentry/react";

const DSN = import.meta.env.VITE_SENTRY_DSN;

/**
 * Start Sentry when VITE_SENTRY_DSN is set and return the React root options that report
 * rendering errors. Without a DSN nothing starts and React keeps its default handlers.
 * Player text is never collected: no request bodies, no user info, no session replay.
 */
export function initSentry(apiBase) {
  if (!DSN) return undefined;
  Sentry.init({
    dsn: DSN,
    environment: import.meta.env.MODE,
    integrations: [Sentry.browserTracingIntegration()],
    tracesSampleRate: Number(import.meta.env.VITE_SENTRY_TRACES_SAMPLE_RATE || 1),
    // Only our API: its CORS settings accept the trace headers, other servers may not.
    tracePropagationTargets: [apiBase],
    dataCollection: { userInfo: false, httpBodies: [] },
    enhanceFetchErrorMessages: "report-only", // do not change the message players see
    beforeSend: scrub,
    beforeSendSpan: scrub,
  });
  return {
    // Setting this replaces React's own console message, so keep printing the error.
    onUncaughtError: Sentry.reactErrorHandler((error) => console.error(error)),
    onRecoverableError: Sentry.reactErrorHandler(),
  };
}

/** Report an API failure the screens catch and show, linked to the backend by request_id. */
export function reportApiError(error) {
  if (!DSN || !isServerFailure(error)) return;
  Sentry.captureException(error, {
    tags: { request_id: error.requestId, api_code: error.code, http_status: error.status },
  });
}

/** Everything except refusals the player can cause (4xx, or their codes inside a 200 stream). */
export function isServerFailure({ status, code }) {
  if (status === 200 && code) return /^(LLM_|INTERNAL_ERROR$|SESSION_STATE_INVALID$)/.test(code);
  return !(status >= 400 && status < 500);
}

/** Copy `value` with the session ID in every URL replaced. */
export function scrub(value) {
  if (typeof value === "string") return value.replace(/(\/sessions\/)[^/?#\s"']+/g, "$1[id]");
  if (Array.isArray(value)) return value.map(scrub);
  if (value && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, scrub(item)]));
  }
  return value;
}
