import React from "react";
import "./investigation.css";

export default function EvidenceBoard({ clues, suspects, selectedId, pins, onToggle }) {
  const clue = clues.find((item) => item.id === selectedId) || clues[0];
  return (
    <section className="link-panel">
      <h2>Suspect connections</h2>
      <p>{clue ? <>Select a clue on the board, then pin <b>{clue.name}</b> to a dossier.</> : "Collect a clue to start linking evidence."}</p>
      <div className="dossier-pins">
        {suspects.map((suspect) => {
          const linked = pins[suspect.id] || [];
          return (
            <article key={suspect.id}>
              <h3>{suspect.name}</h3>
              <small>{suspect.role}</small>
              <ul aria-label={suspect.name + " linked clues"}>
                {clues.filter((item) => linked.includes(item.id)).map((item) => (
                  <li key={item.id}>{item.name}</li>
                ))}
              </ul>
              {clue && <button className="btn secondary small" aria-pressed={linked.includes(clue.id)}
                aria-label={`Pin ${clue.name} to ${suspect.name}`}
                onClick={() => onToggle(suspect.id, clue.id)}>
                {linked.includes(clue.id) ? "Unpin selected clue" : "Pin selected clue"}
              </button>}
            </article>
          );
        })}
      </div>
    </section>
  );
}
