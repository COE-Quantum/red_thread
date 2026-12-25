import React, { useEffect, useState } from "react";
import { api } from "../api";
import InvestigationDialog from "./InvestigationDialog";

export default function NotesDrawer({ session, suspects, onRevision, onClose }) {
  const path = `/sessions/${session.session_id}/notes`;
  const [draft, setDraft] = useState(null);
  // The notebook's own revision: a save is refused if another tab saved since this one loaded.
  const [notesRevision, setNotesRevision] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [ready, setReady] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;
    setReady(false);
    setLoading(true);
    setMessage("Loading session notes…");
    api(path).then((data) => {
      if (!active) return;
      if (!Number.isInteger(data.revision) || !Number.isInteger(data.notes_revision) || !Array.isArray(data.suspect_hypotheses) || !Array.isArray(data.annotations) || typeof data.motive_draft !== "string") {
        throw new Error("The server returned an invalid notes document.");
      }
      setDraft({ suspect_hypotheses: data.suspect_hypotheses, motive_draft: data.motive_draft, annotations: data.annotations });
      setNotesRevision(data.notes_revision);
      onRevision(data.revision);
      setReady(true);
      setMessage("");
    }).catch((error) => {
      if (active) setMessage(error.status === 404 ? "Session notes are not available on this server yet." : error.message);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [path, attempt]);

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      const data = await api(path, { method: "PUT", body: { ...draft, expected_notes_revision: notesRevision } });
      setNotesRevision(data.notes_revision);
      onRevision(data.revision);
      setMessage("Session notes saved.");
    } catch (error) {
      if (error.status === 409) setReady(false);
      setMessage(error.status === 409 ? "These notes were saved somewhere else. Copy any edits you want to keep before reloading." : error.message);
    } finally { setSaving(false); }
  }

  function updateHypothesis(suspectId, update) {
    setDraft((current) => ({ ...current, suspect_hypotheses: current.suspect_hypotheses.map((item) =>
      item.suspect_id === suspectId ? { ...item, ...update } : item) }));
  }

  return <InvestigationDialog title="Session notes" drawer busy={saving} onClose={onClose}>
    {draft && <form onSubmit={save}>
      <fieldset disabled={saving}>
        <legend>Suspect hypotheses</legend>
        {suspects.map(({ id, name }) => {
          const hypothesis = draft.suspect_hypotheses.find((item) => item.suspect_id === id);
          return <div key={id}>
            <label><input type="checkbox" disabled={!ready} checked={Boolean(hypothesis)} onChange={(event) =>
              setDraft((current) => ({ ...current, suspect_hypotheses: event.target.checked
                ? [...current.suspect_hypotheses, { suspect_id: id, stance: "unsure", reasoning: "" }]
                : current.suspect_hypotheses.filter((item) => item.suspect_id !== id) }))}/> {name}</label>
            {hypothesis && <>
              <label>Stance for {name}<select disabled={!ready} value={hypothesis.stance} onChange={(event) => updateHypothesis(id, { stance: event.target.value })}>
                <option value="unsure">Unsure</option><option value="suspicious">Suspicious</option>
                <option value="prime_suspect">Prime suspect</option><option value="cleared">Cleared</option>
              </select></label>
              <label>Reasoning for {name}<textarea readOnly={!ready} maxLength={300} value={hypothesis.reasoning} onChange={(event) => updateHypothesis(id, { reasoning: event.target.value })}/></label>
            </>}
          </div>;
        })}
        <label>Possible motive<textarea readOnly={!ready} maxLength={1000} value={draft.motive_draft} onChange={(event) => setDraft({ ...draft, motive_draft: event.target.value })}/></label>
        <fieldset><legend>Annotations</legend>
          {draft.annotations.map((annotation, index) => <div key={index}>
            {annotation.clue_id && <small>Clue: {annotation.clue_id}</small>}
            <label>Annotation {index + 1}<textarea required readOnly={!ready} maxLength={300} value={annotation.text}
              onChange={(event) => setDraft({ ...draft, annotations: draft.annotations.map((item, i) => i === index ? { ...item, text: event.target.value } : item) })}/></label>
            <button type="button" disabled={!ready} onClick={() => setDraft({ ...draft, annotations: draft.annotations.filter((_, i) => i !== index) })}>Remove annotation</button>
          </div>)}
          <button type="button" disabled={!ready || draft.annotations.length >= 25} onClick={() => setDraft({ ...draft, annotations: [...draft.annotations, { clue_id: null, text: "" }] })}>Add annotation</button>
        </fieldset>
        <button className="btn primary" disabled={!ready}>{saving ? "Saving…" : "Save session notes"}</button>
      </fieldset>
    </form>}
    <p role="status">{message}</p>
    {!ready && !loading && <button className="btn secondary" onClick={() => setAttempt(attempt + 1)}>Reload session notes</button>}
  </InvestigationDialog>;
}
