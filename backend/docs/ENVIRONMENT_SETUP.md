# Red Thread – Environment Setup Guide

**Programme:** EPAM Centre of Excellence, LNCT  
**Team:** Team Quantum  
**Sprint:** 3  
**Task:** S3-QA-02 – Environment & API Documentation

## 1. Purpose

This guide describes how to prepare and run the Red Thread application locally. It covers the backend, frontend, local LLM runtime, environment variables, verification and common setup issues.

## 2. Technology and prerequisites

| Component | Repository implementation |
|---|---|
| Backend | Python 3.10+, FastAPI, Uvicorn |
| Request/response validation | Pydantic v2 |
| Frontend | React 19, Vite 7 |
| Local model runtime | Ollama (default) |
| Tests | pytest, FastAPI TestClient |
| API format | REST, JSON; Server-Sent Events for streamed dialogue |

Install Git, Python 3.10+, Node.js 20.19+ or 22.12+, npm, and Ollama. A compatible local model must be available for NPC dialogue. Hardware requirements depend on the selected model; CPU execution may be slower.

## 3. Clone the repository

```bash
git clone https://github.com/COE-Quantum/red_thread.git
cd red_thread
```

## 4. Backend setup (Windows PowerShell)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

If PowerShell blocks virtual-environment activation, use an approved execution-policy setting for the current terminal, or run the backend with the virtual environment's Python executable directly.

The repository requirements include FastAPI, Pydantic, Requests, Uvicorn, HTTPX and pytest.

## 5. Local LLM setup

The default model configuration in the repository is:

- `LLM_BACKEND=ollama`
- `OLLAMA_BASE_URL=http://127.0.0.1:11434`
- `OLLAMA_MODEL=qwen2.5:3b-instruct-q4_K_M`

**Step 1: Start the Ollama server**

Open the first terminal and run:

```powershell
ollama serve
```

Keep this terminal running.

**Step 2: Pull the configured model**

Open a second terminal and run:

```powershell
ollama pull qwen2.5:3b-instruct-q4_K_M
```

**Step 3: Verify the installed model**

```powershell
ollama list
```

The backend's LLM engine also supports configurable connection, read, total-deadline and cold-start timeouts. See `backend/.env.example`.

## 6. Environment configuration

Copy `backend/.env.example` to `backend/.env`. All values are optional; unset values use application defaults.

| Variable | Default | Description |
|---|---|---|
| `API_CORS_ORIGINS` | Empty | Comma-separated browser origins allowed by CORS |
| `API_HOST` | `127.0.0.1` | Host used by `python main.py` |
| `API_PORT` | `8000` | Port used by `python main.py` |
| `API_LOG_LEVEL` | `INFO` | Python logging level |
| `SENTRY_DSN` | *(empty = off)* | Sends errors, logs and traces to Sentry. Player questions, prompts, replies and session IDs are never sent |
| `SENTRY_ENVIRONMENT` | `development` | Environment name shown in Sentry |
| `SENTRY_TRACES_SAMPLE_RATE` | `1.0` | Share of requests traced (0 to 1); `0` turns tracing off. For requests from a traced browser page, `VITE_SENTRY_TRACES_SAMPLE_RATE` decides instead unless this is `0` |
| `API_ENABLE_DOCS` | `true` | Enables Swagger UI and OpenAPI |
| `API_DIALOGUE_TIMEOUT_S` | `150` | API-level deadline for a non-streamed NPC reply |
| `API_LLM_CONCURRENCY` | `2` | Concurrent LLM generations |
| `API_LLM_WARMUP` | `true` | Starts model warmup in the background |
| `API_DIALOGUE_STREAMING` | `true` | Registers the streamed dialogue endpoint |
| `API_REPLY_VALIDATION` | `true` | Enables Sprint 3 reply validation and fallback behaviour |
| `API_INTERVIEW_MIN_TURNS` | `1` | Minimum NPC replies before interview completion |
| `API_MAX_BODY_BYTES` | `16384` | Maximum accepted request body size |
| `API_CASE_IDS` | All discovered cases | Optional comma-separated case allow-list |
| `API_CASE_DATA_ROOT` | Backend case-data directory | Optional case-data directory override |
| `API_SESSION_STORE` | `memory` | `memory` loses game sessions on restart; `sqlite` keeps them |
| `API_SESSION_DB_PATH` | `backend/data/sessions.sqlite3` | SQLite file for `sqlite`; created when missing |
| `LLM_BACKEND` | `ollama` | Local LLM backend |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama server URL |
| `OLLAMA_MODEL` | `qwen2.5:3b-instruct-q4_K_M` | Model tag |
| `LLM_CONNECT_TIMEOUT_S` | `5` | Connection timeout |
| `LLM_READ_TIMEOUT_S` | `10` | Read timeout |
| `LLM_TOTAL_DEADLINE_S` | `30` | Total engine deadline |
| `LLM_COLD_START_TIMEOUT_S` | `120` | Cold-start deadline |
| `OLLAMA_KEEP_ALIVE` | `5m` | Ollama model keep-alive setting |

For manual local frontend development, allow the Vite origins:

```powershell
$env:API_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
```

Reply validation is enabled by default. To disable it for local testing, set:
```powershell
$env:API_REPLY_VALIDATION = "false"
```

Restart the backend after changing the environment variable.

Do not commit a real `.env` file or credentials. Use `.env.example` as the shareable template.

## 7. Start the backend

From `backend/`, with the virtual environment active:

```powershell
python main.py
```

Alternatively:

```powershell
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Default API base URL:

`http://127.0.0.1:8000/api/v1`

Swagger UI:

`http://127.0.0.1:8000/api/v1/docs`

OpenAPI JSON:

`http://127.0.0.1:8000/api/v1/openapi.json`

These documentation routes are disabled when `API_ENABLE_DOCS=false`.

## 8. Start the frontend

Open a second terminal:

```powershell
cd frontend
npm ci
```

Set the API URL in the frontend environment as needed:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

Start Vite:

```powershell
npm run dev
```

Default frontend URL:

`http://localhost:5173`

The backend CORS configuration must include the frontend origin when they run on different origins.

## 9. One-click startup

The repository root contains `start.cmd` and `start.ps1`. The PowerShell startup script automates local setup and launches the application. It supports `-NoLlm`, `-NoBrowser`, `-BackendPort` and `-FrontendPort`.

```powershell
.\start.ps1
```

Inspect the script before using optional flags. The script pins its model choice separately from the backend's default model setting; when using manual startup, follow `OLLAMA_MODEL` in `.env.example`.

## 10. Verify the environment

With the backend running:

```powershell
curl http://127.0.0.1:8000/api/v1/health
curl http://127.0.0.1:8000/api/v1/health/ready
```

- `/health` checks whether the API process is running.
- `/health/ready` reports the state of case data, progression, the session store in use (in-memory or sqlite) and LLM. It returns `503 NOT_READY` if a required component is unavailable.

Open `/api/v1/docs` to inspect the generated API reference.

## 11. Run API tests

From `backend/`:

```powershell
python -m pytest tests/api -q
```

The API test suite uses a scripted fake LLM and does not require a live model server. See `backend/tests/README.md` for the broader test-suite instructions and known exclusions.

## 12. Operational notes

- The LLM must be available for NPC dialogue; most non-dialogue API operations can run without it.
- By default sessions are held in memory and lost when the backend restarts. Set `API_SESSION_STORE=sqlite` to keep them. Notes are stored with their session.
- To back up or move saved sessions, stop the backend first, then copy the `.sqlite3` file.
- Run one Uvicorn worker with either store: the locks that protect a dialogue turn are per process.
- There is no user authentication yet. Treat the session ID as a secret bearer capability.
- Keep the frontend API URL, backend host/port and CORS origins consistent.
- Do not expose the local Ollama service or backend publicly without an appropriate security review.

## 13. Troubleshooting

| Symptom | Checks and corrective action |
|---|---|
| `ollama` command not found | Install Ollama, reopen the terminal and verify `ollama --version`. |
| Model unavailable | Run `ollama list`; pull the exact `OLLAMA_MODEL` tag configured in `.env`. |
| `/health/ready` returns `503` | Inspect `error.details` to identify unavailable case data, progression, session store or LLM. The `data` field is null when readiness fails. |
| Browser CORS error | Add the exact frontend origin to `API_CORS_ORIGINS`, restart the backend and reload the frontend. |
| Frontend cannot reach API | Confirm backend is running, check `VITE_API_BASE_URL`, host and port. |
| Swagger UI is unavailable | Check `API_ENABLE_DOCS`; it must be true. |
| Old session returns `404 SESSION_NOT_FOUND` | With the default `API_SESSION_STORE=memory`, sessions are lost after a backend restart; create a new session, or use `sqlite`. |
| Backend stops at startup with `SESSION_STORE_UNAVAILABLE` | The file in `API_SESSION_DB_PATH` cannot be opened, is not a session database, or was written by a newer backend. |
| Request rejected with `413` | Keep request body within `API_MAX_BODY_BYTES` (default 16384 bytes). |
| Dialogue times out or returns LLM error | Check Ollama process, model tag and `LLM_*` timeout settings; inspect backend logs. |

## 14. Completion criteria

The local setup is verified when the backend starts, `/health` succeeds, `/health/ready` reports all required components ready, the frontend can reach the backend, and the documented API test command completes successfully.
