# Red Thread REST API

**Programme:** EPAM Centre of Excellence, LNCT  
**Team:** Team Quantum  
**Sprint:** 3  

Base URL: `http://<host>:<port>/api/v1` (default `http://127.0.0.1:8000/api/v1`).

Swagger UI: `/api/v1/docs`  
OpenAPI JSON: `/api/v1/openapi.json`  
Both documentation routes are disabled with `API_ENABLE_DOCS=false`.

## 1. Common response format

Every API response uses the same envelope:

```json
{
  "request_id": "req_example",
  "success": true,
  "data": {},
  "error": null,
  "schema_version": "1.0"
}
```

On failure, `success` is false, `data` is null and `error` contains `code`, `message`, `details` and `schema_version`.

Clients may send `X-Request-ID` for request tracing. The value must be 8–128 characters from `A-Za-z0-9._-`; otherwise the server generates a request ID. The response includes the request ID in both the envelope and `X-Request-ID` header.

## 2. Runtime and security behaviour

- There is no user authentication yet. A session ID is a random bearer capability; treat it as a secret.
- Sessions are stored in memory and are lost when the backend restarts.
- The implementation uses optimistic concurrency for state-changing requests through optional `expected_revision`.
- Unknown request fields are rejected by strict Pydantic request models.
- Responses use allow-listed schemas to avoid exposing internal NPC knowledge, prompts and unrevealed evidence.
- Request bodies larger than `API_MAX_BODY_BYTES` (default 16384) are rejected with `413`.
- CORS is disabled unless `API_CORS_ORIGINS` is configured.

## 3. Endpoint index

All paths below are relative to `/api/v1`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Process liveness |
| GET | `/health/ready` | Component readiness |
| GET | `/cases` | List playable cases |
| GET | `/cases/{case_id}` | Case metadata |
| GET | `/cases/{case_id}/suspects` | Public suspect profiles |
| GET | `/cases/{case_id}/clues` | Start-of-case clue summaries |
| GET | `/cases/{case_id}/facts` | Public background facts |
| GET | `/cases/{case_id}/timeline` | Public backstory timeline |
| GET | `/cases/{case_id}/motive-options` | Public motive options for accusation |
| POST | `/sessions` | Create a game session |
| GET | `/sessions/{session_id}` | Read current session state |
| DELETE | `/sessions/{session_id}` | Delete session and history |
| GET | `/sessions/{session_id}/history` | Read dialogue history |
| GET | `/sessions/{session_id}/progress` | Read progress summary |
| POST | `/sessions/{session_id}/dialogue` | Submit NPC dialogue turn |
| POST | `/sessions/{session_id}/dialogue/stream` | Stream NPC reply using SSE (when enabled) |
| GET | `/sessions/{session_id}/clues` | List discovered clues |
| POST | `/sessions/{session_id}/clues/{clue_id}/discover` | Discover a clue |
| GET | `/sessions/{session_id}/evidence` | Read collected and collectable evidence |
| GET | `/sessions/{session_id}/progression` | Read stage progression |
| GET | `/sessions/{session_id}/unlocks` | Read current unlocks |
| POST | `/sessions/{session_id}/interviews/{suspect_id}/complete` | Complete a suspect interview |
| GET | `/sessions/{session_id}/notes` | Read session-scoped notes |
| PUT | `/sessions/{session_id}/notes` | Replace session-scoped notes |
| POST | `/sessions/{session_id}/accuse` | Submit deterministic accusation |
| GET | `/sessions/{session_id}/resolution` | Read current/final resolution |

## 4. Health

### `GET /health`

Returns liveness information while the process is running.

### `GET /health/ready`

Checks `case_data`, `progression`, `session_store` and `llm`. Returns `200` when all components are ready, otherwise `503 NOT_READY` with unavailable component details.

Example:

```bash
curl http://127.0.0.1:8000/api/v1/health/ready
```

## 5. Cases

These endpoints do not require a session.

| Method | Path | Returned information |
|---|---|---|
| GET | `/cases` | `items` containing `case_id`, `title`, `playable`; plus `count` |
| GET | `/cases/{case_id}` | Case ID, title, playable flag, description and suspect count |
| GET | `/cases/{case_id}/suspects` | Public suspect profile fields |
| GET | `/cases/{case_id}/clues` | Start-available clue ID, title, type and source |
| GET | `/cases/{case_id}/facts` | Public baseline fact ID, statement and category |
| GET | `/cases/{case_id}/timeline` | Public backstory events |
| GET | `/cases/{case_id}/motive-options` | `motive_id` and public motive text |

Case information is filtered: hidden facts, gated clue descriptions and crime-revealing timeline events are not exposed through public case endpoints.

Example:

```bash
curl http://127.0.0.1:8000/api/v1/cases
curl http://127.0.0.1:8000/api/v1/cases/case_001/suspects
curl http://127.0.0.1:8000/api/v1/cases/case_001/motive-options
```

Unknown case IDs return `404 CASE_NOT_FOUND`.

## 6. Sessions

### Create a session – `POST /sessions`

Request:

```json
{
  "case_id": "case_001"
}
```

Success status: `201 Created`. The response includes a `Location` header for the created session and a `data` object containing `session_id` and initial `state`.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/sessions \
  -H "Content-Type: application/json" \
  -d '{"case_id":"case_001"}'
```

### Read session – `GET /sessions/{session_id}`

Returns current state, including session status and revision.

### Delete session – `DELETE /sessions/{session_id}`

Deletes the session and its dialogue history.

### History – `GET /sessions/{session_id}/history`

Optional query parameters:
- `npc_id`: filter to one NPC conversation.
- `limit`: 1–500, default 100.
- `offset`: zero or greater, default 0.

### Progress summary – `GET /sessions/{session_id}/progress`

Returns the session's progress summary, discovered information and conversation/interview progress.

## 7. NPC dialogue

### `POST /sessions/{session_id}/dialogue`

Request:

```json
{
  "npc_id": "suspect_002",
  "message": "Where were you on the evening of the murder?",
  "presented_clue_ids": [],
  "expected_revision": 0
}
```

Validation:
- `npc_id` must identify a suspect in the case.
- `message` must contain 1–500 characters.
- `presented_clue_ids` may contain at most 10 unique clue IDs and must refer to clues already discovered in the session.
- `expected_revision` is optional and must be a non-negative integer.

The backend checks session and clue access, obtains authorized NPC knowledge from deterministic progression logic, calls the dialogue pipeline, validates the generated reply and records the turn. A safe fallback may be returned if the model reply fails validation.

A concurrent dialogue turn for the same session is rejected with `409 DIALOGUE_TURN_IN_PROGRESS`. LLM unavailable/timeout conditions may return `503`. Use a generous client timeout.

### `POST /sessions/{session_id}/dialogue/stream`

Uses the same request body and validation rules. When `API_DIALOGUE_STREAMING=true`, the response is `text/event-stream`.

Events:
- `start`: identifies the NPC.
- `delta`: a checked text fragment.
- `reset`: indicates the current attempt is being discarded and retried.
- `done`: carries the final response envelope.
- `error`: carries an error envelope.

The final `done` payload is authoritative; replace streamed text with its final NPC response.

## 8. Clues and evidence

| Method | Path | Purpose |
|---|---|---|
| GET | `/sessions/{session_id}/clues` | List clues already discovered in the session |
| POST | `/sessions/{session_id}/clues/{clue_id}/discover` | Discover an unlocked clue |
| GET | `/sessions/{session_id}/evidence` | Return collected and currently collectable evidence |

The discover request body is optional:

```json
{
  "expected_revision": 0
}
```

A locked clue returns `403 CLUE_LOCKED`; an unknown clue returns `404 CLUE_NOT_FOUND`. Discovering a clue already collected is a harmless no-op. The result includes any newly unlocked stages or collectable clues.

## 9. Progression and interviews

| Method | Path | Purpose |
|---|---|---|
| GET | `/sessions/{session_id}/progression` | Current stage, unlocked stages and next-stage requirement counts |
| GET | `/sessions/{session_id}/unlocks` | Currently available clue IDs and completed interviews |
| POST | `/sessions/{session_id}/interviews/{suspect_id}/complete` | Mark an eligible suspect interview complete |

The interview completion body is optional:

```json
{
  "expected_revision": 0
}
```

The backend controls progression. The client cannot directly set a stage. An interview that does not meet the configured minimum-turn requirement returns `409 INTERVIEW_NOT_READY`.

## 10. Session-scoped Notes API (Sprint 3)

Notes are private to one game session, stored in memory, removed with the session and are not sent to the LLM.

### `GET /sessions/{session_id}/notes`

Returns the notes document. If no notes have been saved, it returns an empty document with `notes_revision` equal to 0.

### `PUT /sessions/{session_id}/notes`

Replaces the complete notes document. Omitted note fields are saved as empty values.

Request example:

```json
{
  "expected_revision": 4,
  "expected_notes_revision": 0,
  "suspect_hypotheses": [
    {
      "suspect_id": "suspect_001",
      "stance": "suspicious",
      "reasoning": "The account of the evening needs verification."
    }
  ],
  "motive_draft": "Possible financial motive.",
  "annotations": [
    {
      "clue_id": "clue_001",
      "text": "Compare this evidence with the interview."
    },
    {
      "text": "Check the timing against the public timeline."
    }
  ]
}
```

Field constraints:

| Field | Constraint |
|---|---|
| `expected_revision` | Optional non-negative game-session revision |
| `expected_notes_revision` | Optional non-negative notebook revision |
| `suspect_hypotheses` | Up to 10; one entry per suspect |
| `suspect_hypotheses[].suspect_id` | Non-empty ID, maximum 128 characters |
| `stance` | `prime_suspect`, `suspicious`, `unsure` or `cleared` |
| `reasoning` | Maximum 300 characters |
| `motive_draft` | Maximum 1000 characters |
| `annotations` | Up to 25 entries |
| `annotations[].text` | 1–300 characters |
| `annotations[].clue_id` | Optional; if supplied, clue must already be discovered |

Concurrency:
- `expected_notes_revision` protects against overwriting notes saved by another tab/client. A stale value returns `409 NOTES_REVISION_CONFLICT`.
- `expected_revision` optionally ensures the game state has not changed. A stale value returns `409 REVISION_CONFLICT`.
- Saving notes increments `notes_revision`; it does not increment the game session revision.

A clue-linked annotation for a clue not discovered in the current session returns `403 CLUE_NOT_DISCOVERED`. Unknown suspect IDs return `404 NPC_NOT_FOUND`. Unknown request fields are rejected.

## 11. Accusation and Resolution APIs (Sprint 3)

The repository's current `main` branch includes the accusation routes and deterministic evaluator integration.

### `POST /sessions/{session_id}/accuse`

Submits an accusation for deterministic evaluation.

Request:

```json
{
  "suspect_id": "suspect_001",
  "motive_id": "motive_001",
  "supporting_clue_ids": ["clue_001", "clue_002"],
  "expected_revision": 5
}
```

Fields:
- `suspect_id`: suspect being accused.
- `motive_id`: motive option identifier.
- `supporting_clue_ids`: unique supporting clue IDs.
- `expected_revision`: optional non-negative session revision.

Only discovered clues can support an accusation. The evaluator returns a resolution result. A perfect conviction completes the game; a wrongful accusation fails it; other outcomes may leave the game active until the maximum accusation-attempt limit is reached.

### `GET /sessions/{session_id}/resolution`

Returns the current resolution information. Before a terminal outcome, the response withholds the final verdict and revealed facts. After a terminal outcome, the response includes the verdict, score, correctness indicators, essential clue information, timeline and revealed facts.

The precise response schema is defined by `ResolutionData` in `backend/api/schemas/responses.py`.

## 12. Error handling

Common HTTP status codes:

| HTTP | Meaning / examples |
|---|---|
| 200 | Successful read or update |
| 201 | Session created |
| 400 | Invalid JSON or invalid request |
| 403 | Locked clue, undiscovered clue or access denied |
| 404 | Session, case, NPC, clue or route not found |
| 405 | Method not allowed |
| 409 | Revision conflict, notes revision conflict, dialogue already in progress, interview not ready, game not active |
| 413 | Request body too large |
| 422 | Pydantic request validation error |
| 500 | Internal error |
| 503 | Backend not ready or LLM unavailable/timeout/not configured |

Error codes used by the backend include `SESSION_NOT_FOUND`, `CASE_NOT_FOUND`, `NPC_NOT_FOUND`, `CLUE_NOT_FOUND`, `CLUE_LOCKED`, `CLUE_NOT_DISCOVERED`, `ACCESS_DENIED`, `REVISION_CONFLICT`, `NOTES_REVISION_CONFLICT`, `DIALOGUE_TURN_IN_PROGRESS`, `DIALOGUE_TURN_STALE`, `INTERVIEW_NOT_READY`, `GAME_NOT_ACTIVE`, `INVALID_JSON`, `INVALID_REQUEST`, `REQUEST_VALIDATION_ERROR`, `PAYLOAD_TOO_LARGE`, `NOT_READY`, `LLM_UNAVAILABLE`, `LLM_TIMEOUT`, `LLM_NOT_CONFIGURED` and `INTERNAL_ERROR`.

## 13. Sprint 3 reply validation configuration

Reply validation is controlled by `API_REPLY_VALIDATION` and is disabled by default (`false`) in the repository environment template. Set it to `true` to enable the Sprint 3 reply checks described in `backend/docs/llm_pipeline.md`.

The documented validation concerns include groundedness, stage-aware hidden knowledge, prompt leakage and unauthorized citations. When enabled, invalid replies are rejected by the validation path and fallback behaviour may be used. The feature applies to both regular and streamed dialogue.

## 14. API verification

Start the backend and open Swagger UI:

`http://127.0.0.1:8000/api/v1/docs`

Run the automated API tests from `backend/`:

```bash
python -m pytest tests/api -q
```

For local smoke testing:

```bash
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/health/ready
curl http://127.0.0.1:8000/api/v1/cases
```

Use a newly created session for session-scoped endpoints. Do not reuse session IDs from a previous backend run.

## 15. Source-of-truth files

This document is based on the current repository implementation, especially:

- `backend/api/routes/`
- `backend/api/schemas/requests.py`
- `backend/api/schemas/responses.py`
- `backend/api/services/game_service.py`
- `backend/api/services/notes_service.py`
- `backend/api/config.py`
- `backend/.env.example`
- `backend/docs/llm_pipeline.md`
- `backend/tests/api/`

