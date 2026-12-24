import React, { useEffect, useState } from "react";
import { api } from "../api";
import InvestigationDialog from "./InvestigationDialog";

export function isResolution(data) {
  if (!data || typeof data.explanation !== "string") return false;
  if (data.status === "active" && data.verdict == null) return true;
  return typeof data.verdict === "string" && typeof data.score === "number";
}

export function CaseResolution({ sessionId, initialReport }) {
  const [report, setReport] = useState(() => isResolution(initialReport) ? initialReport : null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (isResolution(initialReport)) {
      setReport(initialReport);
      return;
    }
    let active = true;
    setError("");
    api(`/sessions/${sessionId}/resolution`).then((data) => {
      if (!isResolution(data)) {
        throw new Error("The server returned an incomplete case report.");
      }
      if (active) setReport(data);
    }).catch((e) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [sessionId, attempt, initialReport]);
  return <section className="detail-card">
    <p className="eyebrow">CASE RESOLUTION</p>
    {report ? <>
      <h2>{report.verdict ? report.verdict.replaceAll("_", " ") : "Investigation continues"}</h2>
      {report.score != null && <p>Score <strong>{report.score} / {report.max_score}</strong></p>}
      <h3>Mystery debrief</h3><p>{report.explanation}</p>
      {typeof report.culprit_correct === "boolean" && <p>Suspect: {report.culprit_correct ? "Correct" : "Incorrect"} · Motive: {report.motive_correct ? "Correct" : "Incorrect"}</p>}
      {report.timeline?.length > 0 && <><h3>Case events</h3><ul>{report.timeline.map((event) =>
        <li key={event.timeline_event_id}>{event.timestamp} ({event.certainty}) — {event.event_description}</li>
      )}</ul></>}
      {report.revealed_facts?.length > 0 && <><h3>Revealed facts</h3><ul>{report.revealed_facts.map((fact) =>
        <li key={fact.fact_id}>{fact.statement}</li>
      )}</ul></>}
      {report.submitted_essential_clue_ids && <p>Essential clues submitted: {report.submitted_essential_clue_ids.join(", ") || "None"}</p>}
      {report.missing_essential_clue_ids && <p>Essential clues missing: {report.missing_essential_clue_ids.join(", ") || "None"}</p>}
    </> : <p role="status">{error || "Retrieving the verdict…"}</p>}
    {error && <button className="btn secondary" onClick={() => setAttempt(attempt + 1)}>Retry report</button>}
  </section>;
}

export default function AccusationModal({ session, suspects, clues, onComplete, onClose }) {
  const [suspect, setSuspect] = useState("");
  const [motive, setMotive] = useState("");
  const [motives, setMotives] = useState([]);
  const [support, setSupport] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api(`/cases/${encodeURIComponent(session.case_id)}/motive-options`).then((data) => {
      if (active) setMotives(data.items);
    }).catch((e) => { if (active) setError(e.status === 404 ? "Motive options are unavailable on this server." : e.message); });
    return () => { active = false; };
  }, [session.case_id]);
  async function submit(event) {
    event.preventDefault();
    if (busy || !suspect || !motive.trim() || !support.length) return;
    setBusy(true);
    setError("");
    try {
      const report = await api(`/sessions/${session.session_id}/accuse`, {
        method: "POST",
        body: { suspect_id: suspect, motive_id: motive, supporting_clue_ids: support, expected_revision: session.revision },
      });
      onComplete(report);
    } catch (e) {
      setError(e.status === 404 ? "Accusations are not available on this server yet." : e.message);
      setBusy(false);
    }
  }
  return <InvestigationDialog title="Final accusation" busy={busy} onClose={onClose}>
    <p>Submit your accusation to receive a verdict.</p>
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <label>Culprit<select required value={suspect} onChange={(e) => setSuspect(e.target.value)}>
          <option value="">Choose a suspect</option>
          {suspects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          {session.case_id === "case_001" && <option value="entity_puppeteer">The Puppeteer</option>}
        </select></label>
        <label>Motive<select required value={motive} onChange={(e) => setMotive(e.target.value)}>
          <option value="">Choose a motive</option>
          {motives.map((option) => <option key={option.motive_id} value={option.motive_id}>{option.text}</option>)}
        </select></label>
        <fieldset><legend>Supporting evidence</legend>
          {clues.map((c) => <label key={c.id}><input type="checkbox" checked={support.includes(c.id)}
            onChange={(e) => setSupport(e.target.checked ? [...support, c.id] : support.filter((id) => id !== c.id))}/> {c.name}</label>)}
        </fieldset>
        <button className="btn primary" disabled={!suspect || !support.length || !motive.trim()}>
          {busy ? "Submitting…" : "Submit final accusation"}
        </button>
      </fieldset>
    </form>
    {error && <p role="alert">{error}</p>}
  </InvestigationDialog>;
}
