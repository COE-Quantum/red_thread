# Red Thread REST API

Base URL: `http://<host>:<port>/api/v1` (default `http://127.0.0.1:8000/api/v1`).
Interactive OpenAPI docs: `/api/v1/docs` (disable with `API_ENABLE_DOCS=false`).

The frontend only needs to send JSON and read JSON. It never needs to know the Python internals.

---

## 1. Running

```bash
cd backend
pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000      # or: python main.py
```

For a browser frontend on another origin, set CORS (nothing is hard-coded):

```bash
API_CORS_ORIGINS=http://localhost:5173 python -m uvicorn main:app --port 8000
```

NPC dialogue needs the local LLM (Ollama by default, see `llm_pipeline.md`).
Everything except dialogue works without it. `GET /health/ready` reports the LLM state.

### Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `API_CORS_ORIGINS` | *(empty = no CORS headers)* | Comma-separated allowed browser origins (`*` allowed) |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `8000` | Used by `python main.py` |
| `API_DIALOGUE_TIMEOUT_S` | `150` | Hard cap on one NPC reply. The LLM engine has its own finer `LLM_*` timeouts |
| `API_LLM_CONCURRENCY` | `2` | Simultaneous LLM generations across all players (JSON and streamed turns together) |
| `API_LLM_WARMUP` | `true` | Load the model in the background at startup and when a session is created, so the first question is not a cold start |
| `API_DIALOGUE_STREAMING` | `true` | Serve `POST /sessions/{id}/dialogue/stream` (SSE) |
| `API_REPLY_VALIDATION` | `true` | Sprint 3 reply checks (grounding, hidden knowledge by stage, confessions, prompt leaks; unauthorized citations reject the reply) on both dialogue endpoints, and per-character fallback lines from `case_data/<case>/fallback_lines.json`. `false`: only the basic checks run, unauthorized citations are stripped and the built-in fallback lines are used. See `docs/llm_pipeline.md` §3.2 |
| `API_INTERVIEW_MIN_TURNS` | `1` | NPC replies required before an interview can be completed |
| `API_MAX_BODY_BYTES` | `16384` | Larger request bodies get `413` |
| `API_CASE_IDS` | all cases in `case_data/` | Restrict which cases load |
| `API_CASE_DATA_ROOT` | `backend/case_data` | Case data directory |
| `API_ENABLE_DOCS` | `true` | Serve `/api/v1/docs` |
| `API_LOG_LEVEL` | `INFO` | Python log level |
| `SENTRY_DSN` | *(empty = off)* | Send errors, logs and traces to Sentry (`api/observability.py`). Player questions, prompts, replies and session IDs are never sent |
| `SENTRY_ENVIRONMENT` | `development` | Environment name shown in Sentry |
| `SENTRY_TRACES_SAMPLE_RATE` | `1.0` | Share of requests traced (0 to 1); `0` turns tracing off. For requests from a traced browser page, `VITE_SENTRY_TRACES_SAMPLE_RATE` decides instead unless this is `0` |

Every Sentry issue, request log and trace carries the response's `request_id`, so an error a player reports can be looked up by it.

### Running the tests

```bash
cd backend
python -m pytest tests/api -q      # API tests (scripted fake LLM, no network)
```

See `tests/README.md` for the rest of the suite.

---

## 2. Conventions

### Envelope
Every response (success or failure) has exactly this shape (`api/envelope.py`):

```json
{ "request_id": "req_...", "success": true,  "data": { }, "error": null, "schema_version": "1.0" }
{ "request_id": "req_...", "success": false, "data": null,
  "error": { "code": "SESSION_NOT_FOUND", "message": "The requested session does not exist",
             "details": [], "schema_version": "1.0" },
  "schema_version": "1.0" }
```

### Request IDs
Each response carries `request_id` and the `X-Request-ID` header. A client may send its own
`X-Request-ID` (8-128 chars of `A-Za-z0-9._-`) for tracing; otherwise one is generated.

### Authentication / session assumptions
* **There is no user authentication yet.** A `session_id` (random 128-bit value) acts as a
  bearer capability: whoever holds it can read and play that session. Treat it as a secret.
* Sessions are **in memory**. They are **lost when the backend restarts** and never expire
  automatically. After a restart the old ID returns `404 SESSION_NOT_FOUND`; the frontend must
  start a new session.
* Sessions are isolated from each other (separate state, history and progress).

### Optimistic concurrency
Every session state carries a `revision`. Mutating calls (`dialogue`, `discover`, `interviews/.../complete`, `accuse`)
accept an optional `expected_revision`. If it differs from the stored revision the call fails with
`409 REVISION_CONFLICT` and **nothing is changed** (for dialogue, the LLM is not even called).
`PUT notes` also takes `expected_revision`, plus its own `expected_notes_revision` (see Notes below).

### Information boundary
Responses are built from explicit allow-list models. The API never returns: hidden/secret facts,
NPC knowledge, unrevealed clue text, clue `reliability`, `related_fact_ids`, prompts, LLM metrics,
progression markers or the solution. The one exception is the accusation report once the game is over
(see Accusation and resolution). Details of what is public:

| Endpoint | What is returned |
|---|---|
| suspects | name, age, occupation, public description, relationship (not background / speech style / traits) |
| case `clues` | clues collectable at the start (5 of 23 in `case_001`): **title, type, location only** |
| case `facts` | baseline background facts only (7 of 44 in `case_001`) |
| case `timeline` | events whose facts are all public backstory (4 of 16); crime events withheld |
| session `clues` / `evidence` | full description **only for clues the player discovered** |
| progression | current/reached stages, and for the next stage only `requirements_met / requirements_total` |

"Public" is whatever a brand-new game already unlocks (the progression rules' initial state), not a second list.
Case authors must gate any spoiler fact (stage, clue link or NPC secret); un-gated facts count as public.

### Status codes

| HTTP | When |
|---|---|
| 200 / 201 | Success / session created |
| 400 | `INVALID_JSON`, `INVALID_REQUEST` |
| 403 | `CLUE_LOCKED`, `CLUE_NOT_DISCOVERED`, `ACCESS_DENIED` (progression rules said no) |
| 404 | Unknown case/session/NPC/clue/route |
| 405 / 413 | Wrong method / body too large |
| 409 | `REVISION_CONFLICT`, `NOTES_REVISION_CONFLICT`, `DIALOGUE_TURN_IN_PROGRESS`, `DIALOGUE_TURN_STALE`, `INTERVIEW_NOT_READY`, `GAME_NOT_ACTIVE` |
| 422 | `REQUEST_VALIDATION_ERROR` (details list `field: reason`) |
| 500 | `RESOLUTION_UNAVAILABLE` (the case's `resolution.json` is missing or invalid), `SESSION_STATE_INVALID`, `INTERNAL_ERROR` (no stack traces, paths or internals are ever returned) |
| 503 | `NOT_READY`, `LLM_UNAVAILABLE`, `LLM_TIMEOUT`, `LLM_NOT_CONFIGURED` |


### Error codes
`SESSION_NOT_FOUND`, `CASE_NOT_FOUND`, `NPC_NOT_FOUND`, `CLUE_NOT_FOUND`, `RESOURCE_NOT_FOUND`, `ROUTE_NOT_FOUND`,
`METHOD_NOT_ALLOWED`, `CLUE_LOCKED`, `CLUE_NOT_DISCOVERED`, `ACCESS_DENIED`, `REVISION_CONFLICT`,
`NOTES_REVISION_CONFLICT`, `DIALOGUE_TURN_IN_PROGRESS`, `DIALOGUE_TURN_STALE`, `INTERVIEW_NOT_READY`, `GAME_NOT_ACTIVE`,
`STATE_CONFLICT`, `INVALID_JSON`, `INVALID_REQUEST`, `REQUEST_VALIDATION_ERROR`, `PAYLOAD_TOO_LARGE`,
`NOT_READY`, `LLM_UNAVAILABLE`, `LLM_TIMEOUT`, `LLM_NOT_CONFIGURED`, `RESOLUTION_UNAVAILABLE`,
`SESSION_STATE_INVALID`, `INTERNAL_ERROR`.

---

## 3. Endpoints

`BASE=http://127.0.0.1:8000/api/v1`. All examples below are real output from the running server
(long strings shortened where marked).

### Health

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | Liveness. Always 200 while the process is up |
| GET | `/health/ready` | 200 if case data, progression, session store **and LLM** are ready, else 503 `NOT_READY` with the failing components in `error.details` |

```bash
curl $BASE/health
# {"request_id":"req_...","success":true,"data":{"status":"ok","service":"red-thread-backend","version":"1.0.0","uptime_seconds":2.6},"error":null,"schema_version":"1.0"}
curl $BASE/health/ready
# data: {"ready":true,"components":{"case_data":{"status":"ok","detail":"1 case(s) loaded"},"progression":{...},"session_store":{"status":"ok","detail":"in-memory (sessions are lost when the backend restarts)"},"llm":{"status":"ok"}}}
# LLM down -> 503 {"error":{"code":"NOT_READY","details":["llm: unavailable (model server unreachable)"]}}
```

### Cases (no session needed)

| Method | Path | `data` |
|---|---|---|
| GET | `/cases` | `{items:[{case_id,title,playable}], count}` |
| GET | `/cases/{case_id}` | `{case_id,title,playable,description,suspect_count}` |
| GET | `/cases/{case_id}/suspects` | `{items:[{suspect_id,name,age,occupation,public_description,relationship_to_victim}],count}` |
| GET | `/cases/{case_id}/clues` | `{items:[{clue_id,title,clue_type,source}],count}`: start-of-case clues, no descriptions |
| GET | `/cases/{case_id}/facts` | `{items:[{fact_id,statement,category}],count}`: public background only |
| GET | `/cases/{case_id}/timeline` | `{items:[{event_id,time_text,certainty,description,involved_suspect_ids}],count}`: backstory only; declared order, **not** a verified chronology |
| GET | `/cases/{case_id}/motive-options` | `{items:[{motive_id,text}],count}`: motives to choose from in an accusation; does not say which are right |

```bash
curl $BASE/cases/case_001
# "data": {"case_id":"case_001","title":"The Silent Witness","playable":true,"description":"Dr. Rishabh Malhotra, ...","suspect_count":3}
curl $BASE/cases/case_001/clues
# "items":[{"clue_id":"clue_001","title":"The Chessboard","clue_type":"physical_evidence","source":"Victim's study, between the two chairs"}, ...]
```
Errors: unknown case → `404 CASE_NOT_FOUND`.

### Sessions

| Method | Path | Body | Result |
|---|---|---|---|
| POST | `/sessions` | `{"case_id":"case_001"}` | **201**, `Location` header, `{session_id, state}` |
| GET | `/sessions/{id}` | | session state |
| DELETE | `/sessions/{id}` | | `{session_id, deleted:true}`: removes session and history (the existing semantics are delete) |
| GET | `/sessions/{id}/history?npc_id=&limit=100&offset=0` | | messages + per-NPC conversation summaries |
| GET | `/sessions/{id}/progress` | | stage, clue counts, interviews, conversations, discovered clue summaries |

No player data is collected or stored: `GameState` has no such field, and unknown body fields are rejected with 422.

Session `state`:
```json
{ "session_id": "e03d12ca...", "case_id": "case_001", "status": "active", "revision": 0,
  "stage": {"stage_id":"stage_1","title":"Initial Investigation","description":"...","index":1},
  "total_stages": 5, "discovered_clue_ids": [], "interviewed_suspect_ids": [], "current_suspect_id": null }
```
```bash
curl -X POST $BASE/sessions -H 'Content-Type: application/json' -d '{"case_id":"case_001"}'
curl $BASE/sessions/$SID/history?npc_id=suspect_001
curl -X DELETE $BASE/sessions/$SID
```
History message: `{message_id, conversation_id, npc_id, speaker_type: player|suspect, speaker_id, content, sequence_number, turn_number, created_at}`.
(`conversation_id` is the dialogue-session ID, one per NPC; it is *not* the session ID.)

### NPC dialogue

`POST /sessions/{id}/dialogue`

```json
{ "npc_id": "suspect_002", "message": "Where were you last night?",
  "presented_clue_ids": [], "expected_revision": 0 }
```
`message`: 1-500 characters (the prompt builder's limit). `presented_clue_ids` (optional, max 10) must be clues the
player has already discovered. `expected_revision` optional.

Flow: see `architecture.md`, "One dialogue turn". In short: validate session/NPC/clues/revision →
the progression rules choose facts, reactions and concealed secrets (plus the last 5 turns with this NPC) →
`InterrogationService.generate_reply` (prompt, LLM, parse, citation stripping, leak/format checks, up to 2
attempts, fallback), bounded by `API_DIALOGUE_TIMEOUT_S` → one-time reactions recorded (not for a fallback) →
player and NPC messages appended to history.

A dialogue turn never unlocks stages or clues (only discoveries and interviews do), so
`newly_unlocked_stages` and `newly_collectable_clues` are always empty here; they are kept for a uniform shape.

One turn raises the session `revision` by 2 (the two history messages), or by 3 when a one-time reaction is
recorded. Use the `revision` returned in the response for your next `expected_revision`.

```json
{ "npc_id":"suspect_002", "npc_response":"I was at the gallery all evening, detective. Ask anyone.",
  "turn":{"turn_id":"dlg_suspect_002:1","turn_number":1,"conversation_id":"dlg_suspect_002",
          "player_message_id":"msg_...","npc_message_id":"msg_..."},
  "is_fallback": false, "response_time_ms": 5,
  "newly_unlocked_stages": [], "newly_collectable_clues": [],
  "revision": 2, "state": { } }
```
* `is_fallback: true` means the model could not produce a valid in-character answer (e.g. it tried to leak a
  hidden fact) and the pipeline's safe deflection line was used. It is stored in history, but it does **not**
  consume one-time evidence reactions, so the player can present the evidence again.
* One turn per session at a time: a second concurrent request gets `409 DIALOGUE_TURN_IN_PROGRESS`.
* LLM unreachable → `503 LLM_UNAVAILABLE`; exceeded `API_DIALOGUE_TIMEOUT_S` → `503 LLM_TIMEOUT`. In both cases
  nothing is stored and the revision is unchanged, so the client can simply retry.
* Set a generous client timeout. With `API_LLM_WARMUP` the model is loaded before the first question if the player
  takes a few seconds; a question sent while it is still loading waits for the load.

### Streamed NPC dialogue (used by the frontend; off with `API_DIALOGUE_STREAMING=false`)

`POST /sessions/{id}/dialogue/stream`, same body and rules as `POST /sessions/{id}/dialogue`. Errors found before the model runs
(unknown NPC, revision conflict, turn in progress, ...) are normal JSON envelopes with their status code.
Otherwise the response is `text/event-stream`:

```
event: start   data: {"npc_id": "suspect_001"}
event: delta   data: {"text": "I was at home all "}          (repeated)
event: reset   data: {"attempt": 2}   (the reply was rejected and is retried: clear the shown text)
event: done    data: <the same envelope POST /sessions/{id}/dialogue returns>
event: error   data: <an error envelope, e.g. LLM_UNAVAILABLE>   (instead of done)
```
Show `delta` text as it arrives, then replace it with `done.data.npc_response` (the final, fully checked reply,
or the fallback line). Deltas contain only the reply text, never JSON or IDs, and lag the model by 4 words: each
word is released only after the LLM layer's leak check has seen every 5-word window it belongs to. After a leak
nothing more is streamed for that attempt. Streamed turns use `InterrogationService.stream_reply`, which is
`generate_reply` with its tokens passed on: the same checks, the same retry and the same fallback, so `done` is
exactly what `POST /sessions/{id}/dialogue` would have answered. `API_DIALOGUE_TIMEOUT_S` does not apply; the engine's `LLM_*`
deadlines do. With streaming off the route does not exist (404 `ROUTE_NOT_FOUND`).

### Clues and evidence

| Method | Path | Result |
|---|---|---|
| GET | `/sessions/{id}/clues` | `{discovered_count,total_count,clues:[{clue_id,title,clue_type,source,description}]}` |
| POST | `/sessions/{id}/clues/{clue_id}/discover` | body optional `{"expected_revision":n}` |
| GET | `/sessions/{id}/evidence` | `{collected:[full clues], collectable:[{clue_id,title,clue_type,source}]}` |

`discover` is authorized by the progression rules: a locked clue returns `403 CLUE_LOCKED` (no detail about why),
an unknown one `404 CLUE_NOT_FOUND`. Re-discovering is a no-op (`already_discovered:true`). The result lists
`newly_unlocked_stages` and `newly_collectable_clues` caused by the discovery. Which clues are *unlocked*
comes from stage progress and completed interviews; the backend has no separate "search the room" mechanic,
so `collectable` is exactly what a player may discover now.

```bash
curl -X POST $BASE/sessions/$SID/clues/clue_005/discover
# 403 {"error":{"code":"CLUE_LOCKED","message":"This clue is not available yet","details":[]}}
curl -X POST $BASE/sessions/$SID/clues/clue_001/discover
```

### Notes (the detective's notebook)

One notes document per session. It is kept in memory with the session, deleted with it, and never visible
from another session.

| Method | Path | Result |
|---|---|---|
| GET | `/sessions/{id}/notes` | `{session_id,revision,notes_revision,updated_at,suspect_hypotheses,motive_draft,annotations}`; an empty notebook (`notes_revision` 0) if nothing was saved |
| PUT | `/sessions/{id}/notes` | replaces the whole document; same result as GET |

PUT body: `{expected_revision?, expected_notes_revision?, suspect_hypotheses?, motive_draft?, annotations?}`.
Fields you leave out are saved as empty.

* `suspect_hypotheses`: up to 10, one per suspect: `{suspect_id, stance, reasoning?}`. `stance` is `prime_suspect`,
  `suspicious`, `unsure` or `cleared`. `reasoning` is up to 300 characters. An unknown suspect is `404 NPC_NOT_FOUND`.
* `motive_draft`: plain text, up to 1000 characters.
* `annotations`: up to 25 of `{clue_id?, text}` with `text` up to 300 characters. A `clue_id` must be a clue the player
  has already discovered. Any other clue, existing or not, gets the same `403 CLUE_NOT_DISCOVERED`. Leave `clue_id` out
  for a general comment.
* Two optional guards, each answering `409` when stale and then saving nothing:
  * `expected_notes_revision` is the notebook's own revision (`notes_revision` from GET or PUT). It starts at 0 and
    goes up by 1 on every save. A stale value means the notes were saved elsewhere (another tab or device):
    `409 NOTES_REVISION_CONFLICT`. Always send it back, so two tabs cannot overwrite each other.
  * `expected_revision` is the game session revision (`revision` from GET). A stale value means the game has moved on:
    `409 REVISION_CONFLICT`.
* Saving notes never changes the game session `revision`.
* Notes are plain text and are never sent to the LLM. The UI must show them as text, never as HTML.

```bash
curl $BASE/sessions/$SID/notes
curl -X PUT $BASE/sessions/$SID/notes -H 'Content-Type: application/json' \
  -d '{"expected_notes_revision":0,"motive_draft":"Money","annotations":[{"text":"Check the CCTV timing."}]}'
```

### Progression

| Method | Path | Result |
|---|---|---|
| GET | `/sessions/{id}/progression` | `current_stage`, `unlocked_stages`, `total_stages`, `is_final_stage`, `next_stage:{requirements_total,requirements_met}` |
| GET | `/sessions/{id}/unlocks` | current stage, reached stage IDs, `collectable_clues`, discovered clue IDs, completed interviews |
| POST | `/sessions/{id}/interviews/{suspect_id}/complete` | `{suspect_id, already_completed, newly_unlocked_stages, newly_collectable_clues, state}` |

There is **no** endpoint that sets a stage or unlocks anything directly; stages advance only after clue
discoveries and interviews.

**Interview completion** is explicit: the suspect must have answered the player at least
`API_INTERVIEW_MIN_TURNS` times in this session, otherwise `409 INTERVIEW_NOT_READY`. Stage 3 and the
witness-statement clues depend on completed interviews.

### Accusation and resolution

| Method | Path | Result |
|---|---|---|
| POST | `/sessions/{id}/accuse` | evaluates an accusation and returns the report |
| GET | `/sessions/{id}/resolution` | the report of the latest accusation; `404 RESOURCE_NOT_FOUND` before the first one |

POST body: `{suspect_id, motive_id, supporting_clue_ids, expected_revision?}`. `motive_id` comes from
`GET /cases/{case_id}/motive-options`. The clues must already be discovered and listed once each. An accusation can be
made at any stage.

For `case_001`, `/sessions/{id}/accuse` also accepts `entity_puppeteer` as `suspect_id`.
The Puppeteer is an accusation target, not an interviewable NPC: `GET /cases/{case_id}/suspects`
does not list him, and `entity_puppeteer` cannot be used as `npc_id` in either dialogue endpoint.

The verdict comes only from the case's `resolution.json`; the LLM is not involved.

| Verdict | When | Score | Session `status` |
|---|---|---|---|
| `perfect_conviction` | right suspect, accepted motive, every essential clue | 100 | `completed` |
| `incomplete_case` | right suspect, but the motive is wrong or essential clues are missing | 40, plus 30 for the motive and up to 30 for the essential clues | `active`; `failed` on the third attempt |
| `wrongful_accusation` | wrong suspect | 0 | `failed` |

* While the session stays `active`, the report has only `explanation` ("Your case isn't strong enough yet."), `status`,
  `revision` and empty `timeline` and `revealed_facts`; the verdict and score fields are left out. The player can keep
  investigating and accuse again.
* When the session ends, the report has everything: `verdict`, `score`, `max_score`, `culprit_correct`, `motive_correct`,
  `submitted_essential_clue_ids`, `missing_essential_clue_ids`, `explanation`, the full `timeline` and `revealed_facts`.
* After the end, dialogue, discoveries and further accusations answer `409 GAME_NOT_ACTIVE`. Reading the session, its
  history and resolution still works, and notes can still be saved.
* A counted accusation raises the session `revision` by 1. A refused one changes nothing and uses no attempt.
* Errors: unknown suspect or motive `404 RESOURCE_NOT_FOUND`, undiscovered clue `403 CLUE_NOT_DISCOVERED`, repeated clue
  `422 REQUEST_VALIDATION_ERROR`, stale revision `409 REVISION_CONFLICT`.

```bash
curl $BASE/cases/case_001/motive-options
curl -X POST $BASE/sessions/$SID/accuse -H 'Content-Type: application/json' \
  -d '{"suspect_id":"suspect_001","motive_id":"motive_inheritance_dispute","supporting_clue_ids":["clue_001"]}'
curl $BASE/sessions/$SID/resolution
```

---

## 4. Frontend integration guide

Recommended order (`api` = a tiny wrapper that unwraps the envelope and throws on `success:false`):

```js
const BASE = import.meta.env.VITE_API_BASE_URL;   // e.g. "http://127.0.0.1:8000/api/v1"; configure, don't hard-code

async function api(path, { method = "GET", body, timeoutMs = 20000 } = {}) {
  const res = await fetch(BASE + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(timeoutMs),
  });
  const env = await res.json();
  if (!env.success) throw Object.assign(new Error(env.error.message), env.error, { status: res.status, requestId: env.request_id });
  return env.data;
}
```

1. **Check health**: `await api("/health")`; optionally `/health/ready` (503 `NOT_READY` ⇒ show "backend starting"; check `details` for `llm`).
2. **Load cases**: `const { items } = await api("/cases")`.
3. **Load case info**: `api("/cases/case_001")`, `.../suspects`, `.../clues`, `.../facts`, `.../timeline` in parallel.
4. **Create session**: `const { session_id, state } = await api("/sessions", { method: "POST", body: { case_id } })`; store `session_id` (e.g. `localStorage`).
5. **Retrieve initial state**: `state` is in the create response; or `api(`/sessions/${session_id}`)`.
6. **Talk to an NPC**:
   ```js
   const turn = await api(`/sessions/${sid}/dialogue`,
     { method: "POST", timeoutMs: 180000, body: { npc_id: "suspect_001", message, expected_revision: state.revision } });
   state = turn.state;                       // already updated, no refetch needed
   show(turn.npc_response);
   turn.newly_collectable_clues.forEach(notify);
   ```
   Handle `409 REVISION_CONFLICT` (refetch state, retry), `409 DIALOGUE_TURN_IN_PROGRESS` (disable the send button while a request is pending), `503 LLM_*` (offer retry; nothing was stored).
7. **Discover / show clues**: `api(`/sessions/${sid}/evidence`)` for the board (`collected` + `collectable`);
   `api(`/sessions/${sid}/clues/${id}/discover`, { method: "POST" })` when the player collects one (handle `403 CLUE_LOCKED`).
   After a suspect has answered, `POST .../interviews/{suspect_id}/complete` when your UI ends the interview.
8. **Refresh after actions**: every mutating response contains the new `state` (with `revision`). Use `GET /sessions/{id}/progress`
   or `/progression` for HUD data.
9. **Resume**: on load, read the stored `session_id`; `GET /sessions/{id}`. On `404 SESSION_NOT_FOUND` (deleted or backend restarted)
   clear it and go to step 4. Rebuild chat from `GET /sessions/{id}/history`.
10. **Accuse**: fill the motive list from `GET /cases/{case_id}/motive-options`, then `POST /sessions/{id}/accuse`. If `status` is still
    `active`, let the player continue; otherwise show the report. On resume with `status` `completed` or `failed`, load it from
    `GET /sessions/{id}/resolution`.

CORS: start the backend with `API_CORS_ORIGINS=<your frontend origin>`. The `X-Request-ID` response header is exposed to the browser.

---

## 5. Architecture

See `architecture.md` for the module layout, game rules and the dialogue turn in detail.

## 6. Known limitations / gaps

* **In-memory sessions**: lost on restart, never expire, memory grows with sessions. Single process only: the per-session
  guards are in-process (the repository's revision check still protects state, but run **one** uvicorn worker).
* **No authentication**; the session ID is the only credential.
* **One case exists** (`case_001`). Several cases are supported (each gets its own store) but untested with real data.
* **No session-aware timeline or facts.** The data has no notion of "facts the player knows" (unlocked facts are what an NPC
  *may* say, including secrets), so exposing them would leak the solution. Only public backstory is returned.
* **No idempotency keys**: retrying a POST dialogue after a lost response may create a second turn.
* Request-size guard relies on `Content-Length`; put a reverse proxy in front for chunked uploads in production.
* `current_suspect_id` is never updated by the API (always `null`); the client tracks the active NPC.
* After `503 LLM_TIMEOUT` the generation thread cannot be cancelled; it keeps one of the `API_LLM_CONCURRENCY`
  slots busy until the engine's own deadline (`LLM_TOTAL_DEADLINE_S`, default 30 s) ends it.
