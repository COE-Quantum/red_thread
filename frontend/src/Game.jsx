import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, getOrCreateSession, streamDialogue } from "./api";
import { presentClue, presentSuspect } from "./story";
import EvidenceBoard from "./components/EvidenceBoard";
import NotesDrawer from "./components/NotesDrawer";
import AccusationModal, { CaseResolution } from "./components/AccusationModal";
import useTypewriter from "./hooks/useTypewriter";
import { cleanDossierPins } from "./pins";
const menu = [
  ["overview", "Dashboard", "⌂"],
  ["suspects", "NPCs", "♙"],
  ["evidence", "Evidence", "◇"],
  ["timeline", "Timeline", "▷"],
  ["notes", "Notes", "▤"],
  ["theory", "Solve the case", "◎"],
];
// A chat entry still waiting for its reply, or whose reply failed, is not a stored turn.
const isAnswered = (m) => !m.pending && !m.failed;

export default function Game({ caseInfo, goHome, progress, setProgress, initialSection = "overview" }) {
  const [section, setSection] = useState(initialSection);
  const [dialog, setDialog] = useState("");
  const [resolution, setResolution] = useState(null);
  const [sessionNeedsRefresh, setSessionNeedsRefresh] = useState(false);
  const [npcId, setNpcId] = useState("");
  const [selectedClue, setSelectedClue] = useState("");
  const [question, setQuestion] = useState("");
  const [presentedClues, setPresentedClues] = useState([]);
  const [linkA, setLinkA] = useState("");
  const [linkB, setLinkB] = useState("");
  const [linkReason, setLinkReason] = useState("");
  const [suspectId, setSuspectId] = useState("");
  const [reason, setReason] = useState("");
  const [support, setSupport] = useState([]);
  const [notice, setNotice] = useState("");
  const [session, setSession] = useState(null);
  const [progression, setProgression] = useState(null);
  const [suspects, setSuspects] = useState([]);
  const [evidence, setEvidence] = useState({ collected: [], collectable: [] });
  const [timeline, setTimeline] = useState([]);
  const [messages, setMessages] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const completed = session?.status === "completed" || session?.status === "failed";
  const investigationLocked = busy || completed || sessionNeedsRefresh;
  const chatLogRef = useRef(null);
  // True while the player follows the conversation, false once they scroll up to reread it.
  const followChat = useRef(true);

  const found = useMemo(() => evidence.collected.map(presentClue), [evidence.collected]);
  const missing = useMemo(
    () => evidence.collectable.map((c, i) => presentClue(c, found.length + i)),
    [evidence.collectable, found.length]
  );
  const npc = suspects.find((s) => s.id === npcId) || suspects[0];
  const interviewedSet = useMemo(
    () => new Set(session?.interviewed_suspect_ids || []),
    [session?.interviewed_suspect_ids]
  );
  const pendingInterviewNames = useMemo(
    () => suspects.filter((s) => !interviewedSet.has(s.id)).map((s) => s.name),
    [suspects, interviewedSet]
  );

  async function refreshSessionViews(sid = session?.session_id) {
    if (!sid) return;
    const [ev, prog] = await Promise.all([
      api(`/sessions/${sid}/evidence`),
      api(`/sessions/${sid}/progression`),
    ]);
    setEvidence(ev);
    setProgression(prog);
  }

  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const [rawSuspects, rawTimeline, state] = await Promise.all([
          api(`/cases/${caseInfo.case_id}/suspects`),
          api(`/cases/${caseInfo.case_id}/timeline`),
          getOrCreateSession(caseInfo.case_id),
        ]);
        const sid = state.session_id;
        const [ev, history, prog] = await Promise.all([
          api(`/sessions/${sid}/evidence`),
          api(`/sessions/${sid}/history?limit=100&offset=0`),
          api(`/sessions/${sid}/progression`),
        ]);
        if (!live) return;
        const people = rawSuspects.items.map(presentSuspect);
        const chats = {};
        for (const m of history.messages) {
          if (!chats[m.npc_id]) chats[m.npc_id] = [];
          const list = chats[m.npc_id];
          if (m.speaker_type === "player") list.push({ question: m.content, answer: "", presented: [] });
          else if (m.speaker_type === "suspect") {
            const last = list[list.length - 1];
            if (last && !last.answer) last.answer = m.content;
          }
        }
        setSession(state);
        setProgression(prog);
        setSuspects(people);
        setNpcId(people[0]?.id || "");
        setTimeline(rawTimeline.items);
        setEvidence(ev);
        setMessages(chats);
        setSelectedClue(ev.collected[0]?.clue_id || "");
      } catch (e) {
        if (live) setError(e.message);
      }
    })();
    return () => {
      live = false;
    };
  }, [caseInfo.case_id]);

  // Keep the newest message in view as questions are added and replies stream in.
  useLayoutEffect(() => {
  const log = chatLogRef.current;

  if (!log || !followChat.current) return;

  log.scrollTo({
    top: log.scrollHeight,
    behavior: "instant",
  });
}, [messages, npc?.id, section]);

  function go(s) {
    setSection(s);
    setNotice("");
  }

  function openInterview(id) {
    setNpcId(id);
    setPresentedClues([]);
    followChat.current = true;
    go("interview");
  }

  function togglePresentedClue(clueId) {
    setPresentedClues((prev) =>
      prev.includes(clueId) ? prev.filter((id) => id !== clueId) : [...prev, clueId]
    );
  }

  function formatUnlockNotice(baseText, data) {
    const parts = baseText ? [baseText] : [];
    if (data.newly_unlocked_stages?.length) {
      parts.push(
        `Stage unlocked: ${data.newly_unlocked_stages.map((s) => s.title).join(", ")}.`
      );
    }
    if (data.newly_collectable_clues?.length) {
      parts.push(
        `New evidence leads: ${data.newly_collectable_clues.map((c) => c.title).join(", ")}.`
      );
    }
    return parts.join(" ");
  }

  async function discover(target = missing[0]) {
    if (!target || investigationLocked) return;
    setBusy(true);
    try {
      const data = await api(`/sessions/${session.session_id}/clues/${target.id}/discover`, {
        method: "POST",
        body: { expected_revision: session.revision },
      });
      setSession(data.state);
      await refreshSessionViews();
      setSelectedClue(target.id);
      setNotice(formatUnlockNotice(`${target.name} added to your board.`, data));
    } catch (e) {
      setNotice(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function ask(text, clueIds = presentedClues) {
    const clean = text.trim();
    if (!clean || !npc || investigationLocked) return;
    const cluesToSend = [...clueIds];
    const presentedNames = cluesToSend
      .map((cid) => found.find((c) => c.id === cid)?.name)
      .filter(Boolean);
    setBusy(true);
    setQuestion("");
    const npcId = npc.id;
    // Show the question at once; the answer fills in as the suspect "speaks".
    const updateLast = (change) =>
      setMessages((p) => {
        const list = [...(p[npcId] || [])];
        if (list.length) list[list.length - 1] = change(list[list.length - 1]);
        return { ...p, [npcId]: list };
      });
    followChat.current = true; // asking always scrolls the chat down to the new question
    setMessages((p) => ({
      ...p,
      [npcId]: [
        ...(p[npcId] || []),
        { question: clean, answer: "", presented: presentedNames, presentedIds: cluesToSend, pending: true, animate: true },
      ],
    }));
    const body = {
      npc_id: npcId,
      message: clean,
      presented_clue_ids: cluesToSend,
      expected_revision: session.revision,
    };
    let answered = false;
    try {
      let data;
      try {
        data = await streamDialogue(`/sessions/${session.session_id}/dialogue/stream`, body, (text) =>
          updateLast((m) => ({ ...m, answer: text }))
        );
      } catch (e) {
        if (e.code !== "ROUTE_NOT_FOUND") throw e;
        // Streaming switched off on the backend (API_DIALOGUE_STREAMING=false).
        data = await api(`/sessions/${session.session_id}/dialogue`, { method: "POST", timeoutMs: 180000, body });
      }
      setSession(data.state);
      setPresentedClues([]);
      updateLast((m) => ({ ...m, answer: data.npc_response, pending: false }));
      answered = true;
      await refreshSessionViews();
      const unlockMsg = formatUnlockNotice("", data);
      if (unlockMsg) setNotice(unlockMsg);
    } catch (e) {
      if (answered) setNotice(e.message);
      // The turn failed, so nothing was stored: keep the question on screen, show why it
      // went unanswered, and let the player ask it again.
      else updateLast((m) => ({ ...m, answer: "", pending: false, failed: e.message }));
    } finally {
      setBusy(false);
    }
  }

  // Re-send a question whose reply failed, with the same evidence, in place of the failed one.
  function askAgain(index) {
    if (investigationLocked) return;
    const failed = (messages[npc.id] || [])[index];
    setMessages((p) => ({ ...p, [npc.id]: (p[npc.id] || []).filter((_, j) => j !== index) }));
    ask(failed.question, failed.presentedIds);
  }

  async function completeInterview() {
    if (!npc || investigationLocked) return;
    setBusy(true);
    try {
      const data = await api(`/sessions/${session.session_id}/interviews/${npc.id}/complete`, {
        method: "POST",
        body: { expected_revision: session.revision },
      });
      setSession(data.state);
      await refreshSessionViews();
      const base = data.already_completed
        ? "Interview was already completed."
        : `${npc.name}'s interview completed.`;
      setNotice(formatUnlockNotice(base, data));
    } catch (e) {
      setNotice(e.message);
    } finally {
      setBusy(false);
    }
  }

  function saveLink() {
    if (!linkA || !linkB || linkA === linkB || !linkReason.trim()) {
      setNotice("Choose two different discovered clues and explain your connection.");
      return;
    }
    setProgress((p) => ({
      ...p,
      links: [...p.links, { a: linkA, b: linkB, reason: linkReason.trim() }],
    }));
    setLinkA("");
    setLinkB("");
    setLinkReason("");
    setNotice("Connection saved as a theory, not confirmed fact.");
  }

  function saveTheory(e) {
    e.preventDefault();
    if (!suspectId || !support.length || !reason.trim()) {
      setNotice("Choose a suspect, supporting evidence, and your reasoning.");
      return;
    }
    setProgress((p) => ({
      ...p,
      theory: { suspect: suspectId, evidence: support, reason: reason.trim() },
    }));
    setNotice("Theory recorded.");
  }

  if (error) {
    return (
      <main className="landing">
        <section className="modal">
          <h2>Could not load investigation</h2>
          <p>{error}</p>
          <button className="btn quiet" onClick={goHome}>
            Back
          </button>
        </section>
      </main>
    );
  }
  if (!session || !npc) {
    return (
      <main className="landing">
        <section className="modal">
          <h2>Loading investigation…</h2>
          <p>Retrieving the live case and session from the backend.</p>
        </section>
      </main>
    );
  }

  const chat = messages[npc.id] || [];
  function togglePin(suspect, clue) {
    const sid = session.session_id;
    setProgress((previous) => {
      const pins = previous.dossierPins?.[sid] || {};
      const linked = pins[suspect] || [];
      const next = linked.includes(clue) ? linked.filter((id) => id !== clue) : [...linked, clue];
      const updated = { ...previous.dossierPins, [sid]: { ...pins, [suspect]: next } };
      return { ...previous, dossierPins: cleanDossierPins(updated) };
    });
  }
  const answeredCount = chat.filter(isAnswered).length;
  const total = found.length + missing.length;
  const npcInterviewed = interviewedSet.has(npc.id);
  const nextStageProgress = progression?.next_stage
    ? ` · Next stage: ${progression.next_stage.requirements_met}/${progression.next_stage.requirements_total}`
    : " · Final stage reached";

  return (
    <div className="game">
      <aside className="sidebar">
        <div className="logo">
          <span>Red</span>Thread <small>AI DETECTIVE</small>
        </div>
        <p className="side-label">INVESTIGATION</p>
        <nav>
          {menu.map(([id, label, icon]) => (
            <button
              key={id}
              className={
                "side-item " +
                (section === id || (id === "suspects" && section === "interview") ? "active" : "")
              }
              onClick={() => go(id)}
            >
              <span>{icon}</span>
              {label}
            </button>
          ))}
        </nav>
        <div className="side-bottom">
          <div className="investigator">
            <div className="mini-avatar">AM</div>
            <div>
              <b>Aarav Mehra</b>
              <small>Lead investigator</small>
            </div>
          </div>
          <button className="text-button" onClick={goHome}>
            ← Back to landing
          </button>
        </div>
      </aside>
      <div className="game-area">
        <header className="game-header">
          <div>
            <p className="eyebrow">
              {caseInfo.case_id.toUpperCase()} / {session.stage.title.toUpperCase()}
              {nextStageProgress}
            </p>
            <b>{caseInfo.title}</b>
          </div>
          <div className="header-right">
            <span className="countdown">
              STAGE {session.stage.index} OF {session.total_stages}
            </span>
            <button className="btn secondary small" disabled={busy} onClick={() => setDialog("notes")}>Session notes</button>
            <span className="saved">● Session {session.status.toLowerCase()}</span>
          </div>
        </header>
        <main className="content">
          <div className="content-top">
            <div>
              <p className="eyebrow">{caseInfo.case_id.toUpperCase()}</p>
              <h1>
                {section === "interview"
                  ? `Interrogate: ${npc.name}`
                  : menu.find(([id]) => id === section)?.[1]}
              </h1>
            </div>
            <span className="case-pill">{session.status.toUpperCase()} INVESTIGATION</span>
          </div>
          {notice && (
            <div role="status" className="toast">
              {notice}
              <button onClick={() => setNotice("")}>×</button>
            </div>
          )}

          {section === "overview" && (
            <>
              <div className="overview-hero">
                <img src={import.meta.env.BASE_URL + "crime-study.png"} alt="Crime scene" />
                <div>
                  <p className="eyebrow">CASE BRIEF · {session.stage.title.toUpperCase()}</p>
                  <h2>{caseInfo.title}</h2>
                  <p>{session.stage.description || caseInfo.description}</p>
                  <button className="btn primary" onClick={() => go("suspects")}>
                    Begin Investigation →
                  </button>
                </div>
              </div>
              <div className="stats">
                <div>
                  <b>
                    {found.length}
                    <span>/{total}</span>
                  </b>
                  <small>CLUES DISCOVERED</small>
                </div>
                <div>
                  <b>
                    {interviewedSet.size}
                    <span>/{suspects.length}</span>
                  </b>
                  <small>INTERVIEWS COMPLETED</small>
                </div>
                <div>
                  <b>{Object.values(messages).flat().filter(isAnswered).length}</b>
                  <small>QUESTIONS ASKED</small>
                </div>
              </div>
              <div className="section-heading">
                <h2>People of interest</h2>
                <button className="text-button accent" onClick={() => go("suspects")}>
                  View all →
                </button>
              </div>
              <div className="suspect-tiles">
                {suspects.map((s) => (
                  <button
                    className="person-tile"
                    key={s.id}
                    onClick={() => openInterview(s.id)}
                  >
                    <img src={s.portrait} alt={s.name} />
                    <div>
                      <strong>{s.name}</strong>
                      <span>{s.role}</span>
                      <small>
                        {interviewedSet.has(s.id) ? "✓ INTERVIEWED" : "INTERROGATE →"}
                      </small>
                    </div>
                  </button>
                ))}
              </div>
            </>
          )}

          {section === "suspects" && (
            <section className="npc-selection">
              <p className="muted section-lead">
                Question each suspect and mark their interview complete to unlock witness
                statements and advance the case.
              </p>
              <div className="npc-selection-list">
                {suspects.map((s) => (
                  <button
                    key={s.id}
                    className="npc-selection-row"
                    onClick={() => openInterview(s.id)}
                  >
                    <img src={s.portrait} alt={s.name} />
                    <span>
                      <b>{s.name}</b>
                      <small>{s.role}</small>
                      <small className="status-tag">
                        {interviewedSet.has(s.id)
                          ? "✓ Interview completed"
                          : "○ Interview pending"}
                      </small>
                    </span>
                    <span className="npc-chat-icon">☏</span>
                  </button>
                ))}
              </div>
            </section>
          )}

          {section === "interview" && (
            <section className="interview-screen">
              <button className="text-button" onClick={() => go("suspects")}>
                ← Back to suspects
              </button>
              <div className="interview-stage">
                <div className="interview-portrait">
                  <img src={npc.portrait} alt={npc.name} />
                  <div>
                    <h2>{npc.name}</h2>
                    <p>{npc.role}</p>
                  </div>
                </div>
                <div className="interview-chat">
                  <div
                    className="chat-log"
                    ref={chatLogRef}
                    onScroll={(e) => {
                      const log = e.currentTarget;
                      followChat.current = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
                    }}
                  >
                    <div className="bubble npc-bubble">
                      <b>{npc.name}</b>
                      <p>{npc.intro}</p>
                    </div>
                    {chat.map((m, i) => (
                      <React.Fragment key={i}>
                        <div className="bubble player-bubble">
                          <b>You</b>
                          {m.presented?.length ? (
                            <p className="presented-tag">
                              Showing evidence: {m.presented.join(", ")}
                            </p>
                          ) : null}
                          <p>{m.question}</p>
                        </div>
                        <div className="bubble npc-bubble">
                          <b>{npc.name}</b>
                          {m.failed ? (
                            <>
                              <p className="reply-error">No answer: {m.failed}</p>
                              <button
                                type="button"
                                className="ask-again"
                                disabled={investigationLocked}
                                onClick={() => askAgain(i)}
                              >
                                Ask again
                              </button>
                            </>
                          ) : (
                            <div>
                              {m.pending && !m.answer&& (
                                <Thinking
                                moods={
                                  m.presented?.length
                                  ?["examining the evidence", ...npc.thinking]
                                  : npc.thinking
                                }
                                />
                              )}
                              <TypewriterReply
                              text={m.answer}
                              pending={m.pending}
                              animate={m.animate}
                              onTypingUpdate={() => {
                                const log = chatLogRef.current;
                                if(log && followChat.current) {
                                  log.scrollTop = log.scrollHeight;
                                }
                              }}
                              onAnimationComplete={() => {
                                setMessages((p) => {
                                  const list = [...(p[npc.id] || [])];
                                  if(list[i]) {
                                    list[i] = { ...list[i], animate: false };
                                  }
                                  return { ...p, [npc.id]: list };
                                });
                              }}
                              />
                            </div>
                          )}
                        </div>
                      </React.Fragment>
                    ))}
                  </div>
                  {found.length > 0 && (
                    <div className="present-evidence">
                      <span>PRESENT EVIDENCE</span>
                      <div className="evidence-chips">
                        {found.map((c) => {
                          const active = presentedClues.includes(c.id);
                          return (
                            <button
                              type="button"
                              key={c.id}
                              disabled={investigationLocked}
                              className={"clue-chip " + (active ? "active" : "")}
                              onClick={() => togglePresentedClue(c.id)}
                              title={c.detail}
                            >
                              {c.icon} {c.name}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                  <div className="suggested">
                    <span>ASK ABOUT</span>
                    {npc.questions.map((q) => (
                      <button key={q} disabled={investigationLocked} onClick={() => ask(q)}>
                        {q}
                      </button>
                    ))}
                  </div>
                  <form
                    className="ask-row"
                    onSubmit={(e) => {
                      e.preventDefault();
                      ask(question);
                    }}
                  >
                    <input
                      placeholder={
                        presentedClues.length
                          ? `Ask ${npc.name} about the selected evidence…`
                          : "Ask another question…"
                      }
                      value={question}
                      maxLength={500}
                      disabled={investigationLocked}
                      onChange={(e) => setQuestion(e.target.value)}
                    />
                    <button className="btn primary" disabled={investigationLocked}>
                      {busy ? "…" : "➤"}
                    </button>
                  </form>
                  <button
                    className="text-button accent"
                    disabled={!answeredCount || investigationLocked || npcInterviewed}
                    onClick={completeInterview}
                  >
                    {npcInterviewed
                      ? "✓ Interview completed"
                      : answeredCount
                        ? "Complete interview"
                        : "Ask at least 1 question to complete interview"}
                  </button>
                  <p className="fine-print">
                    Live responses come from the backend AI pipeline.
                  </p>
                </div>
              </div>
            </section>
          )}

          {section === "evidence" && (
            <>
              <p className="muted section-lead">
                Collect evidence currently unlocked by backend progression, then present clues to
                suspects during interrogation.
              </p>
              {missing.length > 0 ? (
                <div className="collectable-leads">
                  <p className="eyebrow">AVAILABLE LEADS ({missing.length})</p>
                  <div className="lead-list">
                    {missing.map((c) => (
                      <button
                        key={c.id}
                        className="lead-pill"
                        disabled={investigationLocked}
                        onClick={() => discover(c)}
                      >
                        <span>
                          <b>{c.name}</b>
                          <small>{c.summary}</small>
                        </span>
                        <em>Inspect →</em>
                      </button>
                    ))}
                  </div>
                </div>
              ) : pendingInterviewNames.length > 0 ? (
                <p className="inline-message">
                  No new clues available yet. Question and complete interviews with{" "}
                  <b>{pendingInterviewNames.join(", ")}</b> on the NPCs tab to unlock more
                  evidence.
                </p>
              ) : null}
              <div className="evidence-layout">
                <div>
                  <div className="board-head">
                    <h2>
                      Evidence board <span>{found.length} / {total}</span>
                    </h2>
                    <button
                      className="btn primary small"
                      onClick={() => discover(missing[0])}
                      disabled={!missing.length || investigationLocked}
                    >
                      {missing.length ? "+ Search for next clue" : "No clues currently available"}
                    </button>
                  </div>
                  <div className="evidence-board">
                    {found.map((c) => (
                      <button
                        className={"clue " + (selectedClue === c.id ? "selected" : "")}
                        key={c.id}
                        onClick={() => setSelectedClue(c.id)}
                      >
                        <span className="clue-icon">{c.icon}</span>
                        <span className="clue-no">{c.type.toUpperCase()}</span>
                        <b>{c.name}</b>
                        <small>{c.summary}</small>
                      </button>
                    ))}
                  </div>
                </div>
                {found.length ? (
                  <aside className="detail-card">
                    {(() => {
                      const c = found.find((x) => x.id === selectedClue) || found[0];
                      return (
                        <>
                          <p className="eyebrow">{c.type.toUpperCase()}</p>
                          <div className="detail-art">{c.icon}</div>
                          <h2>{c.name}</h2>
                          <p>{c.detail}</p>
                        </>
                      );
                    })()}
                  </aside>
                ) : (
                  <aside className="detail-card">
                    <h2>No evidence collected yet</h2>
                  </aside>
                )}
              </div>
              <EvidenceBoard clues={found} suspects={suspects} selectedId={selectedClue}
                pins={progress.dossierPins?.[session.session_id] || {}} onToggle={togglePin}/>
              <div className="link-panel">
                <h2>Connect two clues</h2>
                <div className="link-form">
                  <select value={linkA} onChange={(e) => setLinkA(e.target.value)}>
                    <option value="">First clue</option>
                    {found.map((c) => (
                      <option value={c.id} key={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <span>↔</span>
                  <select value={linkB} onChange={(e) => setLinkB(e.target.value)}>
                    <option value="">Second clue</option>
                    {found.map((c) => (
                      <option value={c.id} key={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                  <input
                    placeholder="Why might they connect?"
                    value={linkReason}
                    onChange={(e) => setLinkReason(e.target.value)}
                  />
                  <button className="btn secondary" onClick={saveLink}>
                    Save connection
                  </button>
                </div>
                {progress.links.map((l, i) => (
                  <p className="saved-link" key={i}>
                    〰 {found.find((c) => c.id === l.a)?.name} +{" "}
                    {found.find((c) => c.id === l.b)?.name}: {l.reason}
                  </p>
                ))}
              </div>
            </>
          )}

          {section === "timeline" && (
            <>
              <div className="timeline-art">
                <img src={import.meta.env.BASE_URL + "crime-study.png"} alt="Crime scene" />
                <div>
                  <p className="eyebrow">PUBLIC TIMELINE</p>
                  <h2>Known events</h2>
                  <p>Only events currently safe to disclose are returned by the backend.</p>
                </div>
              </div>
              <div className="timeline">
                {timeline.map((event) => (
                  <div key={event.event_id}>
                    <time>
                      {event.time_text.toUpperCase()} / {event.certainty.toUpperCase()}
                    </time>
                    <h3>{event.description}</h3>
                  </div>
                ))}
              </div>
            </>
          )}

          {section === "notes" && (
            <div className="notes-layout">
              <div className="note-feature">
                <p className="eyebrow">INVESTIGATION JOURNAL</p>
                <h2>Separate what you know from what you suspect.</h2>
                <p>Personal notes remain saved in this browser.</p>
                <div className="notebook-art">
                  ✎{" "}
                  <span>
                    {caseInfo.case_id.toUpperCase()}
                    <br />
                    PRIVATE NOTES
                  </span>
                </div>
              </div>
              <div className="editor-card">
                <label htmlFor="notes">My notes</label>
                <textarea
                  id="notes"
                  value={progress.notes}
                  onChange={(e) => setProgress((p) => ({ ...p, notes: e.target.value }))}
                />
                <p className="fine-print">
                  ● Saved locally · {progress.notes.length} characters
                </p>
              </div>
            </div>
          )}

          {section === "theory" && (completed || resolution) && <CaseResolution sessionId={session.session_id} initialReport={resolution}/>}
          {section === "theory" && !completed && (
            <div className="theory-layout">
              <form className="theory-form" onSubmit={saveTheory}>
                <p className="eyebrow">YOUR WORKING THEORY</p>
                <h2>Who should be investigated further?</h2>
                <label>Person of interest</label>
                <select value={suspectId} onChange={(e) => setSuspectId(e.target.value)}>
                  <option value="">Choose a suspect</option>
                  {suspects.map((s) => (
                    <option value={s.id} key={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
                <label>Supporting clues</label>
                <div className="check-list">
                  {found.map((c) => (
                    <label key={c.id}>
                      <input
                        type="checkbox"
                        checked={support.includes(c.id)}
                        onChange={(e) =>
                          setSupport((p) =>
                            e.target.checked ? [...p, c.id] : p.filter((id) => id !== c.id)
                          )
                        }
                      />
                      {c.name}
                    </label>
                  ))}
                </div>
                <label>Your reasoning</label>
                <textarea value={reason} onChange={(e) => setReason(e.target.value)} />
                <button className="btn primary">Record theory →</button>
              </form>
              <aside className="detail-card">
                <div className="theory-symbol">?</div>
                <h2>Working theory</h2>
                <button className="btn secondary" disabled={investigationLocked || !found.length} onClick={() => setDialog("accuse")}>Make final accusation</button>
                {!found.length && <p>Collect supporting evidence to make an accusation.</p>}
                {progress.theory && (
                  <div className="recorded">
                    <b>{suspects.find((s) => s.id === progress.theory.suspect)?.name}</b>
                    <p>{progress.theory.reason}</p>
                  </div>
                )}
              </aside>
            </div>
          )}

          {dialog === "notes" && <NotesDrawer session={session} suspects={suspects}
            onRevision={(revision) => setSession((current) => ({ ...current, revision }))}
            onClose={() => setDialog("")}/>}
          {dialog === "accuse" && <AccusationModal session={session} suspects={suspects} clues={found}
            onComplete={async (report) => {
              if (["active", "completed", "failed"].includes(report?.status) && Number.isInteger(report?.revision)) {
                setSession((current) => ({ ...current, status: report.status, revision: report.revision }));
              } else {
                try {
                  const state = await api(`/sessions/${session.session_id}`);
                  if (!["active", "completed", "failed"].includes(state.status) || !Number.isInteger(state.revision)) throw new Error("Invalid session state");
                  setSession(state);
                } catch {
                  setSessionNeedsRefresh(true);
                  setNotice("Your accusation was submitted, but the session could not be refreshed. Reload the page before continuing.");
                }
              }
              setResolution(report);
              setDialog("");
            }} onClose={() => setDialog("")}/>}
          <footer className="game-footer">Red Thread · Live backend session</footer>
        </main>
      </div>
    </div>
  );
}

// Stands in for the suspect's reply until its first words arrive, cycling through moods.
function Thinking({ moods }) {
  const [step, setStep] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setStep((s) => s + 1), 1800);
    return () => clearInterval(timer);
  }, []);
  return (
    <p className="thinking">
      <em>{moods[step % moods.length]}…</em>
      <span className="typing-dots" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
    </p>
  );
}


function TypewriterReply({
  text,
  pending,
  animate = false,
  onTypingUpdate,
  onAnimationComplete,
}) {
  const { displayedText, isTyping, skip } = useTypewriter(
    text,
    30,
    pending
  );

  const onTypingUpdateRef = useRef(onTypingUpdate);
  const onAnimationCompleteRef = useRef(onAnimationComplete);

  onTypingUpdateRef.current = onTypingUpdate;
  onAnimationCompleteRef.current = onAnimationComplete;

  useEffect(() => {
    onTypingUpdateRef.current?.();
  }, [displayedText]);

  useEffect(() => {
    if (!pending && animate && !isTyping) {
      onAnimationCompleteRef.current?.();
    }
  }, [pending, animate, isTyping]);

  useEffect(() => {
    if (!animate || (!pending && !isTyping)) return;

    function handleKeyDown(e) {
      if (e.code !== "Space" && e.key !== "Enter") return;

      const target = e.target;

      if (
        target.isContentEditable ||
        ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName) ||
        target.closest?.("button, a, [role='button']")
      ) {
        return;
      }

      e.preventDefault();
      e.stopPropagation();
      skip();
    }

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [animate, pending, isTyping, skip]);

  if (!animate) {
    return <span>{text}</span>;
  }

  return (
    <span
      className="typewriter-reply"
      tabIndex={0}
      onClick={skip}
      title="Click or press Space / Enter to skip"
    >
      {displayedText}
      {text && (pending || isTyping) && (
        <span className="caret" aria-hidden="true" />
      )}
    </span>
  );
}
