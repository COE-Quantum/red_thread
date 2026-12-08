import React, { useEffect, useState } from "react";
import { api } from "../api";
import InvestigationDialog from "./InvestigationDialog";

export function CaseResolution({ sessionId }) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    api(`/sessions/${sessionId}/resolution`).then((data) => {
      if (typeof data?.verdict !== "string" || typeof data.debrief !== "string" || typeof data.score !== "number") {
        throw new Error("The server returned an incomplete case report.");
      }
      if (active) setReport(data);
    }).catch((e) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [sessionId, attempt]);
  return <section className="detail-card">
    <p className="eyebrow">CASE RESOLUTION</p>
    {report ? <>
      <h2>{report.verdict.replaceAll("_", " ")}</h2>
      <p>Score <strong>{report.score}</strong></p>
      <h3>Mystery debrief</h3><p>{report.debrief}</p>
    </> : <p role="status">{error || "Retrieving the verdict…"}</p>}
    {error && <button className="btn secondary" onClick={() => setAttempt(attempt + 1)}>Retry report</button>}
  </section>;
}

export default function AccusationModal({ session, suspects, clues, onComplete, onClose }) {
  const [suspect, setSuspect] = useState("");
  const [motive, setMotive] = useState("");
  const [support, setSupport] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event) {
    event.preventDefault();
    if (busy || !suspect || !motive.trim() || !support.length) return;
    setBusy(true);
    try {
      await api(`/sessions/${session.session_id}/accuse`, {
        method: "POST",
        body: { suspect_id: suspect, motive: motive.trim(), supporting_clue_ids: support, expected_revision: session.revision },
      });
      onComplete();
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  }
  return <InvestigationDialog title="Final accusation" busy={busy} onClose={onClose}>
    <p>Submitting closes the investigation and reveals the verdict.</p>
    <form onSubmit={submit}>
      <fieldset disabled={busy}>
        <label>Culprit<select required value={suspect} onChange={(e) => setSuspect(e.target.value)}>
          <option value="">Choose a suspect</option>
          {suspects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select></label>
        <label>Motive<textarea required value={motive} onChange={(e) => setMotive(e.target.value)}/></label>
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
