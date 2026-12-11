import React, { useEffect, useRef } from "react";
import "./investigation.css";

export default function InvestigationDialog({ title, drawer, busy, onClose, children }) {
  const dialog = useRef(null);
  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    return () => element.close();
  }, []);

  return (
    <dialog ref={dialog} aria-label={title}
      className={"investigation-dialog" + (drawer ? " notes-drawer" : "")}
      onCancel={(event) => { event.preventDefault(); if (!busy) onClose(); }}>
      <header>
        <h2>{title}</h2>
        <button type="button" className="text-button" disabled={busy} onClick={onClose}>Close</button>
      </header>
      {children}
    </dialog>
  );
}
