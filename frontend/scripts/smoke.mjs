import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import React from "react";
import { renderToString } from "react-dom/server";
import { createServer } from "vite";

const server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
try {
  const [{ default: Game }, story] = await Promise.all([
    server.ssrLoadModule("/src/Game.jsx"),
    server.ssrLoadModule("/src/story.js"),
  ]);
  const html = renderToString(React.createElement(Game, {
    caseInfo: { case_id: "case_001", title: "API case" },
    initialSection: "overview", goHome() {}, setProgress() {}, progress: story.initialProgress,
  }));
  assert.ok(html.includes("Loading investigation"));
  assert.equal(typeof story.presentSuspect, "function");
  assert.equal(typeof story.presentClue, "function");
  const [{ cleanDossierPins }, { isResolution }] = await Promise.all([
    server.ssrLoadModule("/src/pins.js"),
    server.ssrLoadModule("/src/components/AccusationModal.jsx"),
  ]);
  assert.deepEqual(cleanDossierPins({ session: { suspect: 42, other: ["clue", null, "clue"] } }),
    { session: { other: ["clue"] } });
  assert.equal(Object.keys(cleanDossierPins(Object.fromEntries(
    Array.from({ length: 25 }, (_, i) => [String(i), {}])
  ))).length, 20);
  assert.equal(isResolution({ status: "active", explanation: "Keep investigating" }), true);
  assert.equal(isResolution({ status: "failed", verdict: "wrongful_accusation", score: 0, explanation: "Incorrect" }), true);
  assert.equal(isResolution({ verdict: null }), false);
  const { isServerFailure, scrub } = await server.ssrLoadModule("/src/sentry.js");
  for (const [error, expected] of [
    [new TypeError("Failed to fetch"), true], [{ code: "TIMEOUT" }, true], [{ status: 503, code: "LLM_TIMEOUT" }, true],
    [{ status: 200, code: "LLM_UNAVAILABLE" }, true], [{ status: 200, code: "DIALOGUE_TURN_STALE" }, false],
    [{ status: 404, code: "SESSION_NOT_FOUND" }, false], [{ status: 409, code: "REVISION_CONFLICT" }, false],
  ]) assert.equal(isServerFailure(error), expected, `Sentry reporting of ${error.code || error}`);
  assert.deepEqual(scrub({ a: ["GET http://x/api/v1/sessions/abc123/dialogue?b=1"], n: 1 }),
    { a: ["GET http://x/api/v1/sessions/[id]/dialogue?b=1"], n: 1 });
  const source = readFileSync(new URL("../src/Game.jsx", import.meta.url), "utf8");
  for (const route of ["/dialogue", "/evidence", "/history", "/complete"]) assert.ok(source.includes(route), `missing API route ${route}`);
  assert.ok(!source.includes("scripted preview"));
  for (const file of ["detective-office.png", "crime-study.png", "anaya.png", "kabir.png", "nisha.png"]) assert.ok(existsSync(new URL("../public/" + file, import.meta.url)), file + " missing");
  console.log("PASS API-driven game shell and image assets");
} finally { await server.close(); }
