import React, { useEffect, useState } from "react";
import { api } from "../api";
import InvestigationDialog from "./InvestigationDialog";

export default function NotesDrawer({ session, suspects, onRevision, onClose }) {
  const path = `/sessions/${session.session_id}/notes`;
  const [draft, setDraft] = useState(null);
  const [revision, setRevision] = useState(session.revision);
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
    async function load() {
      // Capture the session revision before reading notes if recovering from a conflict.
      const state = attempt ? await api(`/sessions/${session.session_id}`) : null;
      const data = await api(path);
      if (!active) return;
      setDraft({ annotations: data.annotations ?? "", motive: data.motive ?? "", suspect_ids: data.suspect_ids ?? [] });
      setRevision(data.revision ?? state?.revision ?? session.revision);
      setReady(true);
      setMessage("");
    }
    load().catch((error) => { if (active) setMessage(error.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [path, attempt, session.session_id]);

  async function save(event) {
    event.preventDefault();
    setSaving(true);
    try {
      const data = await api(path, { method: "PUT", body: { ...draft, expected_revision: revision } });
      const nextRevision = data.state?.revision ?? data.revision;
      if (nextRevision == null) {
        const state = await api(`/sessions/${session.session_id}`);
        setRevision(state.revision);
        onRevision(state.revision);
      } else {
        setRevision(nextRevision);
        onRevision(nextRevision);
      }
      setMessage("Session notes saved.");
    } catch (error) {
      if (error.status === 409) setReady(false);
      setMessage(error.status === 409 ? "The session changed. Copy any edits you want to keep before reloading." : error.message);
    } finally { setSaving(false); }
  }

  return (
    <InvestigationDialog title="Session notes" drawer busy={saving} onClose={onClose}>
      {draft && <form onSubmit={save}>
        <fieldset disabled={saving}>
          <legend>Suspects in your hypothesis</legend>
          {suspects.map(({ id, name }) => <label key={id}><input type="checkbox" disabled={!ready} checked={draft.suspect_ids.includes(id)}
            onChange={(e) => setDraft({ ...draft, suspect_ids: e.target.checked ? [...draft.suspect_ids, id] : draft.suspect_ids.filter((x) => x !== id) })}/> {name}</label>)}
          <label>Possible motive<textarea readOnly={!ready} value={draft.motive} onChange={(e) => setDraft({ ...draft, motive: e.target.value })}/></label>
          <label>Deduction notes<textarea readOnly={!ready} value={draft.annotations} onChange={(e) => setDraft({ ...draft, annotations: e.target.value })}/></label>
          <button className="btn primary" disabled={!ready}>{saving ? "Saving…" : "Save session notes"}</button>
        </fieldset>
      </form>}
      <p role="status">{message}</p>
      {!ready && !loading && <button className="btn secondary" onClick={() => setAttempt(attempt + 1)}>Reload session notes</button>}
    </InvestigationDialog>
  );
}
