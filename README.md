# RED THREAD — AI-Driven Detective Game

**A detective game where deterministic backend logic owns the mystery and a local LLM gives the suspects their voice.**

**Team:** Team Quantum · **Programme:** EPAM Centre of Excellence, LNCT
**Domain:** Gaming · Generative AI · Conversational AI · **API version:** 1.0.0

> **Core principle:** The Case Engine owns the truth. The LLM owns the voice. The validation layer protects the mystery.

---

## Overview

Players investigate **Case 001: The Silent Witness** by collecting clues, unlocking investigation stages and interrogating seven people in natural language. Some of them enter the story late, and some do not live to the end of it.

Suspect replies come from a **local** LLM served by Ollama. The model never decides what is true or what a suspect may reveal:

1. The **Case Engine** loads and validates the case once at startup and is read-only afterwards.
2. The **progression rules** decide, for the current game state, which clues are collectable and which facts each suspect may use.
3. The **LLM layer** turns only those authorized facts into an in-character reply and checks the reply before anyone sees it.
4. If the model fails or misbehaves, the suspect gives a **safe in-character deflection** instead.

## Features

- **Sessions:** start, inspect and delete investigations. Every change bumps a `revision`; an optional `expected_revision` rejects conflicting updates (409).
- **Clues and evidence board:** clues unlock through stages; witness statements unlock after their source suspect has been interviewed.
- **Stage progression:** 9 stages for case_001, unlocked automatically when their required clues and interviews are complete.
- **NPC interrogation:** per-suspect known and secret facts. Presenting a discovered clue triggers scripted evidence reactions; one-time reactions fire once.
- **Streamed replies:** suspects' answers appear word by word (about 2–3 s to the first words instead of 8–9 s for the whole reply on a laptop GPU), with every word leak-checked before it is shown.
- **Reply safety:** robust JSON parsing, unauthorized citations stripped, hidden-fact leaks and "AI-speak" rejected, one retry, then a fallback line. The reply is re-validated at commit time.
- **Accusation and verdict:** name a culprit, a motive and supporting clues. Fixed rules in the case data, not the model, decide the verdict and a score out of 100. A wrong suspect ends the game; an incomplete case gets three attempts.
- **Session notes:** suspect hypotheses, a motive draft and annotations, saved with the session.
- **Deduction board (Godot, in progress):** discovered clues as movable cards with typed connections, saved with the session. See [`godot/README.md`](godot/README.md).
- **Safe API errors:** one response envelope for everything; file paths and hidden IDs never reach the client.
- **Health and readiness:** `/health` and `/health/ready` report case data, progression, session store and LLM availability.
- **Durable sessions (optional):** `API_SESSION_STORE=sqlite` keeps games and their notes across a backend restart. The default is in memory.

**Not implemented yet:** use of the detective persona in `backend/player_background.json` (planned content).

---

## Architecture

```mermaid
flowchart TB
    Player --> UI[React 19 + Vite frontend]
    UI -->|HTTP JSON /api/v1| API

    subgraph API [FastAPI layer: backend/api]
        MW[Middleware: request ID, size limit, error envelope] --> Routes[Routes + Pydantic schemas]
        Routes --> Services[GameService · DialogueService]
    end

    subgraph Domain [Deterministic core: backend/src]
        Services --> GSM[GameStateManager]
        GSM --> PM[ProgressionManager + AuthorizationService]
        PM --> Engine[CaseEngine: read-only]
        Engine --> Data[(case_data/case_001/*.json)]
        GSM --> Repo[(Session store: memory or SQLite)]
    end

    subgraph LLM [LLM integration: backend/src/llm]
        Services --> IS[InterrogationService]
        IS --> Prompt[build_prompt]
        IS --> Runner[LocalLLMEngine]
        IS --> Extract[FactExtractor + check_reply]
    end

    Runner -->|HTTP, localhost only| Ollama[Ollama]
```

Details: [`backend/docs/architecture.md`](backend/docs/architecture.md) (modules, game rules, one dialogue turn).

| Component | Location | Owner |
|---|---|---|
| Frontend | `frontend/` | Frontend Team |
| REST API and services | `backend/api/` | Backend Team |
| Case Engine | `backend/src/case_engine/` | Core Logic Team |
| Progression and NPC knowledge | `backend/src/progression/` | Core Logic Team |
| Game state | `backend/src/game_state/` | Backend Team |
| Prompt Synthesizer | `backend/src/llm/prompt_synthesizer.py` | Anand Kumar Sahni |
| Engine Runner | `backend/src/llm/engine_runner.py` | Anshul Prajapati |
| Extractor, Profiler, Interrogation Facade | `backend/src/llm/extractor.py`, `profiler.py`, `service.py` | Devansh Vinayak |
| Shared contracts and errors | `backend/shared/contracts/` | Backend Team |

| Layer | Technology |
|---|---|
| Frontend | React 19.2, Vite 7.2 |
| Backend | Python 3.10+, FastAPI, Uvicorn, Pydantic v2; frozen dataclass contracts |
| Case data | JSON files in `backend/case_data/<case_id>/` |
| LLM | Ollama (or llama.cpp), local HTTP only |
| Testing | pytest, FastAPI TestClient with a scripted fake LLM |

## Repository structure

```
backend/
  main.py              entry point (uvicorn main:app)
  api/                 FastAPI app: routes, schemas, services, middleware, error mapping
  src/case_engine/     load, validate and query case data (read-only)
  src/progression/     stages, clue/fact authorization, NPC knowledge, evidence reactions
  src/game_state/      session state transitions and storage (in memory or SQLite)
  src/llm/             prompt synthesis, local engine client, extraction, reply checks, profiling
  shared/contracts/    shared dataclass contracts and the error hierarchy
  case_data/case_001/  case, suspects, facts, clues, timeline, npc_knowledge, progression,
                       resolution (the answer), guard_terms, fallback_lines
  tests/               api/ (HTTP), unit/, integration/, adversarial/  — see backend/tests/README.md
  benchmarks/          latency and model benchmarks, live attack suite, dashboard
  docs/                architecture.md, api_documentation.md, llm_pipeline.md
frontend/              React/Vite game client
godot/                 Godot 4.7 client; so far only the deduction board (location not final)
docs/                  team planning and handoff documents
start.cmd, start.ps1   one-click local start (Ollama + backend + frontend)
```

---

## Getting started (Windows)

**Prerequisites:** Python 3.10+, Node.js 20.19+ or 22.12+ (Vite 7), [Ollama](https://ollama.com). An NVIDIA GPU with 6 GB+ VRAM helps; CPU works, more slowly.

### One click
Double-click `start.cmd` (or run `.\start.ps1`). The first run creates `backend\.venv`, installs the frontend packages and pulls the model; later runs reinstall only when `requirements.txt` or `package-lock.json` change. It starts Ollama if needed, the backend and the frontend, and opens the game. Ctrl+C stops everything.

`start.ps1` pins the model to **`qwen2.5:7b`**. Options: `-NoLlm` (skip Ollama; dialogue returns `LLM_UNAVAILABLE`), `-NoBrowser`, `-BackendPort`, `-FrontendPort`.

### Manually
```powershell
ollama pull qwen2.5:3b-instruct-q4_K_M        # the engine's default OLLAMA_MODEL

cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:API_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
python main.py                                # http://127.0.0.1:8000/api/v1 (docs at /api/v1/docs)

cd ..\frontend
npm ci
npm run dev                                   # http://localhost:5173
```
The frontend talks to `VITE_API_BASE_URL` (default `http://127.0.0.1:8000/api/v1`).

### Configuration
All settings are environment variables, read from the shell or `backend/.env` (copy `backend/.env.example`, which lists them all). The most useful:

| Variable | Default | Meaning |
|---|---|---|
| `API_CORS_ORIGINS` | *(empty)* | Browser origins allowed to call the API. **Required** for the frontend when started manually. |
| `API_DIALOGUE_TIMEOUT_S` | `150` | Hard cap for one NPC reply |
| `API_LLM_CONCURRENCY` | `2` | Simultaneous LLM generations |
| `API_INTERVIEW_MIN_TURNS` | `1` | NPC replies needed before an interview can be completed |
| `API_LLM_WARMUP` | `true` | Load the model at startup and when a game starts |
| `API_DIALOGUE_STREAMING` | `true` | Streamed dialogue endpoint (SSE); the frontend falls back to `/dialogue` when it is off |
| `API_REPLY_VALIDATION` | `true` | Extra reply checks against spoilers, confessions and made-up details. `false` gives fewer evasive answers but more spoilers |
| `SENTRY_DSN` / `VITE_SENTRY_DSN` | *(empty = off)* | Report backend / frontend errors and performance to Sentry. Player text is never sent. Started manually, the frontend reads its value from `frontend/.env` |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local model server (only local addresses are accepted) |
| `OLLAMA_MODEL` | `qwen2.5:3b-instruct-q4_K_M` | Model tag (`start.ps1` sets `qwen2.5:7b`) |

### Tests
```powershell
cd backend
python -m pytest -q -m "not ollama"
```
No model server is needed. See `backend/tests/README.md` for the live tests.

---

## API overview

Base path `/api/v1`. Full reference: [`backend/docs/api_documentation.md`](backend/docs/api_documentation.md).

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` · `/health/ready` | Liveness · readiness of case data, progression, session store and LLM |
| GET | `/cases` · `/cases/{case_id}` | Playable cases · case metadata |
| GET | `/cases/{case_id}/suspects` · `/facts` · `/timeline` · `/clues` | Public suspect profiles, background facts, backstory events, start clues |
| GET | `/cases/{case_id}/motive-options` | Motives a player can choose from in an accusation |
| POST | `/sessions` | Start a game: `{"case_id": "case_001"}` → 201 |
| GET · DELETE | `/sessions/{id}` | Current state · delete session |
| GET | `/sessions/{id}/history` · `/progress` | Conversation history (`npc_id`, `limit`, `offset`) · progress summary |
| GET | `/sessions/{id}/suspects` | People met so far, and whether each is a suspect and can still be questioned |
| GET | `/sessions/{id}/clues` · `/evidence` | Discovered clues · evidence board (collected and collectable) |
| POST | `/sessions/{id}/clues/{clue_id}/discover` | Collect a clue (403 if locked) |
| POST | `/sessions/{id}/dialogue` | Ask a suspect a question |
| POST | `/sessions/{id}/dialogue/stream` | Same, streamed as Server-Sent Events (used by the frontend) |
| GET | `/sessions/{id}/progression` · `/unlocks` | Stage progress · what is currently unlocked |
| GET · PUT | `/sessions/{id}/notes` | Read · replace the detective's notes (hypotheses, motive draft, annotations) |
| GET · PUT | `/sessions/{id}/board` | Read · replace the deduction board (card positions, connections) |
| POST | `/sessions/{id}/interviews/{suspect_id}/complete` | Mark an interview complete |
| POST | `/sessions/{id}/accuse` | Accuse a suspect with a motive and supporting clues |
| GET | `/sessions/{id}/resolution` | Result of the latest accusation (404 before the first one) |

Every response uses one envelope:
```json
{ "request_id": "req_…", "success": true, "data": { }, "error": null, "schema_version": "1.0" }
```
On failure `success` is `false`, `data` is `null` and `error` is `{ "code", "message", "details", "schema_version" }`.

---

## Benchmark

50 live streaming turns against local Ollama (`qwen2.5:3b`, RTX 4050 laptop GPU), from `backend/benchmarks/sprint2_benchmark_report.csv`:

| Metric | Result | Target |
|---|---|---|
| Mean time to first token | 45.96 ms | < 800 ms |
| Slowest time to first token | 217.19 ms | < 800 ms |
| SLA compliance | 50 / 50 turns | ≥ 95% |
| Mean decoding throughput | 30.92 tokens/s | > 20 tokens/s |

The benchmark uses a short 42-token prompt; in-game prompts are much longer. Reproduce with
`python -m benchmarks.run_latency_benchmark --turns 50` and `python -m benchmarks.visualize_performance --open` (from `backend/`). See [`backend/docs/llm_pipeline.md`](backend/docs/llm_pipeline.md).

---

## Known limitations
- Sessions and notes are lost on restart unless `API_SESSION_STORE=sqlite`. Only one Uvicorn worker is supported.
- No authentication: the session ID is the only credential.

---

## Acknowledgement
Developed by **Team Quantum** as part of the **EPAM Centre of Excellence at LNCT**.

## License
Academic project developed for the EPAM Centre of Excellence programme. All rights reserved by the respective project contributors and institution.
