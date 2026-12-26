# Backend Architecture

> **Rule:** the Case Engine owns the truth, the progression rules decide what may be known,
> and the LLM only phrases what it was given.

## Layout

```
backend/
  main.py               entry point: loads backend/.env, app = create_app()
  api/                  FastAPI layer (HTTP only, no game rules)
    app.py              app factory: middleware, CORS, error handlers, router
    config.py           Settings from API_* environment variables
    dependencies.py     AppContainer: case registry + the two services, built once per app
    envelope.py         the response envelope + JSON serialization
    errors.py           ApiError; domain exception -> safe HTTP error mapping
    middleware.py       request IDs, body-size limit, access log, last-resort 500
    presenters.py       domain objects -> public response models (the allow-list)
    routes/             health, cases, clues, sessions, dialogue, progression, notes, accusation
                        (health and public case routes read the registry directly)
    schemas/            requests.py (input validation), responses.py (output models)
    services/           runtime.py   per-case wiring + registry of loaded cases
                        game_service.py      sessions, clues, interviews, progression views, accusations
                        dialogue_service.py  NPC turns; owns the one shared LLM engine
                        notes_service.py     the detective's notebook
                        reply_stream.py      releases streamed text once the leak check has cleared it
                        guards.py    one-turn-per-session check + one commit lock
  src/case_engine/      load + validate + query one case (read-only)
  src/progression/      stages, clue/fact authorization, NPC knowledge, evidence reactions
  src/game_state/       session state transitions + in-memory session store
  src/llm/              prompt, local LLM client, reply parsing/checks (see llm_pipeline.md)
  shared/contracts/     frozen dataclass contracts, error hierarchy, shared field checks
  case_data/<case_id>/  the case JSON files (see case_data/readme.md)
  player_background.json  detective persona; planned content, not loaded by the backend yet
```

`api/` depends on `src/` and `shared/`. `src/` never imports `api/`. Nothing in `src/` decides
anything based on HTTP.

## Startup

`create_app()` → `build_container()` → `RuntimeRegistry.load()`. For every case directory under
`case_data/` (or `API_CASE_IDS`) it builds a `CaseRuntime`:

| Part | Built by | Role |
|---|---|---|
| `engine` | `CaseEngine.load(case_id)` | parsed + validated case data; any validation ERROR stops that case from loading |
| `progression` | `ProgressionManager.from_engine(engine)` | loads `progression.json` + `npc_knowledge.json`; `.authorization` is the `AuthorizationService` |
| `repository` | `InMemoryGameStateRepository()` | sessions in a dict; **lost on restart** |
| `manager` | `GameStateManager(engine, repository, progression)` | the only code that changes a session |
| `public` | derived from a fresh (unsaved) game state | facts, clues and timeline events visible without a session |
| `evaluator` | `AccusationEvaluator.from_engine(engine, data_root)` | judges accusations against `resolution.json`; if that file is missing or invalid the case still loads, and accusations and motive options answer `500 RESOLUTION_UNAVAILABLE` |

A case that fails to load is logged and reported by `/health/ready`; the others still serve.
Creating the LLM engine does not contact Ollama, so the API starts even when the model server is down.

## Game rules (`src/progression`)

**Stages.** `progression.json` lists stages in order. Stage 1 is implicit. A stage unlocks when its
required clues, interviews and objectives are all present; `ProgressionManager.evaluate` unlocks as
many consecutive stages as are satisfied (never skipping one) and records `stage:<id>` markers in
`GameState.completed_objective_ids`. Without a `progression.json` a fallback (stage 2 after every
interview) is used and a warning is logged.

**Clues.** A clue is unlocked when the stage that releases it (if any) is reached and, for a
`witness_statement` clue whose source is a suspect, that suspect has been interviewed.
Only discovered clues can be presented in dialogue.

**Facts an NPC may use** (`AuthorizationService.authorize_facts`): the fact must be unlocked
(stage-gated facts need their stage; clue-linked facts need a discovered clue; baseline facts are
open from the start) **and** listed in that suspect's `known_fact_ids` or `secret_fact_ids`.
Secrets stay concealed in the prompt until an evidence reaction releases them.

**Evidence reactions** (`npc_knowledge.json`) are keyed by suspect + clue. One applies only when the
clue is discovered, presented to that suspect and its required stage is reached; its reveal/conceal
facts are filtered through fact authorization. One-time reactions record `reaction:<suspect>:<clue>`
markers so they fire once. A reaction with an `initial_position` also gives the suspect a standing statement
(their first version, then the corrected one) in every prompt, without naming the clue.

**Behaviour** (`behaviour_profiles.json`, optional) sets how each suspect acts: demeanour, pressure, evasion and
sensitive topics matched against the question. It is loaded with the case, shapes tone only and authorizes nothing.

**Public view.** Whatever a brand-new game already unlocks is public: baseline facts, start clues
(title/type/location only) and timeline events whose facts are all public. Case authors must gate
every spoiler fact (stage, clue link or NPC secret); an ungated fact is public.

**Accusation** (`src/case_engine/accusation_evaluator.py`). The verdict depends only on `resolution.json`: culprit,
accepted motives and essential clues. A perfect conviction ends the game as `completed`, a wrong suspect as `failed`;
an incomplete case leaves it `active` until the third attempt fails it. The solution is only returned once the game
has ended. Scores and the API report are in `api_documentation.md`.

## State changes (`src/game_state`)

Every mutation goes through `GameStateManager`: load → check `expected_revision` → validate →
build the new `GameState` → `progression.evaluate` (for clue/interview changes) → save as
`revision + 1`. A no-op (re-discovering a clue, re-completing an interview) changes nothing.
The repository rejects a save whose stored revision moved on (`REVISION_CONFLICT`) and never lets
dialogue history be rewritten.

## One dialogue turn

`POST /sessions/{id}/dialogue` → `DialogueService.take_turn` (or `stream_turn` for `/dialogue/stream`):

1. **Validate** (cheap, before the model): session, NPC, presented clue IDs, `expected_revision`,
   LLM configured. Nothing is stored if any check fails.
2. **Prepare**: `GameStateManager.prepare_dialogue_turn` → `AuthorizationService.prepare_dialogue_turn`
   validates the state **once** and returns the authorized `DialogueRequest` (facts, presented
   clues, last 5 turns with this NPC), the applicable evidence reactions, the suspect's secrets
   that stay concealed, and the state revision. `llm_inputs()` turns those IDs into case records.
3. **Generate** (src/llm, not repeated by the backend): `InterrogationService.generate_reply` in a
   worker pool bounded by `API_DIALOGUE_TIMEOUT_S`: input firewall (a blocked question goes straight to the fallback) → prompt → model → parse → strip unauthorized
   citations → reject leaks / AI-speak / repeats → retry once → in-character fallback. An
   unreachable model server (`ENGINE_UNAVAILABLE`) becomes `503 LLM_UNAVAILABLE`; there is no
   separate health probe per question. The streamed variant uses `stream_reply` (the same
   `generate_reply`, tokens passed on) and `api/services/reply_stream.py` releases only text the
   leak check has cleared; a retried attempt sends `reset`.
4. **Commit** (under the commit lock): for a real reply, one-time reaction markers are recorded.
   If the state is still at the prepared revision nothing can have changed, so nothing is
   re-checked; if it moved on during generation, the request and reactions are re-validated
   (`DIALOGUE_TURN_STALE` if the reactions changed). A fallback records no reactions. Then the
   player and NPC messages are appended.
5. **Respond** with the reply and the new `revision`. A turn never unlocks stages or clues.

**Model warm-up** (`API_LLM_WARMUP`, default on): a 1-token background request at startup and
whenever a session is created, so the model is loaded before the first question.

Only one turn per session may run at a time (`409 DIALOGUE_TURN_IN_PROGRESS`). A timeout or an
unreachable model returns 503 with nothing stored.

## Errors

Domain code raises `shared.contracts.errors` exceptions (`ResourceNotFoundError`,
`PermissionDeniedError`, `StateConflictError`, `ContractValidationError`, …) with a `code`.
`api/errors.py` maps known codes to a public status, code and message; details are forwarded only
where explicitly allowed, so file paths and hidden IDs never reach the client. Anything unmapped
becomes a generic message for its exception class; an unexpected exception becomes `500 INTERNAL_ERROR`.

## Limits of the current design

- One process only: sessions and locks live in memory.
- No authentication: the session ID is the only credential.
- `current_suspect_id` is never set.
