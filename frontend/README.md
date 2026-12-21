# Red Thread — Frontend

React 19 + Vite 7 client for **Case 001: The Silent Witness**.
All case content (suspects, clues, timeline, dialogue and progression) comes from the backend REST API. No login is required.

## Requirements

- Node.js **20.19+ or 22.12+** (required by Vite 7)
- The backend running and reachable (see the root `README.md`), started with CORS allowed for this origin:

```powershell
cd backend
$env:API_CORS_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
python main.py
```

## Run

**Windows:** double-click `frontend\start-windows.bat`. It checks for Node.js, runs `npm ci` the first time, starts Vite on `127.0.0.1` and opens `http://127.0.0.1:5173/`. Keep its server window open.

**Terminal (any OS):**

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints (usually `http://localhost:5173`). Don't open `index.html` directly; the app must be served by Vite.

### Backend address

The API base URL defaults to `http://127.0.0.1:8000/api/v1`. To change it, set `VITE_API_BASE_URL` before starting Vite:

```powershell
$env:VITE_API_BASE_URL = "http://127.0.0.1:8000/api/v1"
npm run dev
```

## Build and test

```powershell
npm run test:smoke   # server-side render of the game shell; checks API routes are wired and image assets exist
npm run build        # production files in dist/ (relative asset paths for subpath hosting)
npm run preview      # serve the production build locally
```

## How it works

| File | Role |
|---|---|
| `src/main.jsx` | Landing screen. Loads the playable case from `GET /cases` and `GET /cases/{id}`, keeps local notes and theory in `localStorage`, and switches to the game |
| `src/Game.jsx` | Game screens: Dashboard, NPCs (interrogation), Evidence, Timeline, Notes, Solve the case |
| `src/api.js` | `api()` client: unwraps the `{success, data, error}` envelope, throws `ApiError`, and aborts after a timeout. `streamDialogue()` reads a streamed reply. `getOrCreateSession()` resumes or creates a session |
| `src/components/` | Evidence board, session notes drawer, accusation form and case report, and the dialog they share |
| `src/hooks/useTypewriter.js` | Types out a streamed reply; click or press Space / Enter to skip |
| `src/pins.js` | Cleans saved dossier pins when they are loaded |
| `src/story.js` | Presentation-only mapping of API data to UI fields (portraits, icons, suggested questions, "thinking" moods) |
| `public/` | Images: `anaya.png`, `kabir.png`, `nisha.png`, `crime-study.png`, `detective-office.png` |

### Backend calls

| Screen or action | Endpoint |
|---|---|
| Start | `GET /cases`, `GET /cases/{case_id}` |
| Session | `GET /sessions/{id}` (resume), otherwise `POST /sessions` |
| Suspects, timeline | `GET /cases/{case_id}/suspects`, `GET /cases/{case_id}/timeline` |
| Interrogate | `POST /sessions/{id}/dialogue/stream` (falls back to `POST /sessions/{id}/dialogue` when streaming is switched off); `GET /sessions/{id}/history` to rebuild chats |
| Finish an interview | `POST /sessions/{id}/interviews/{suspect_id}/complete` |
| Evidence | `GET /sessions/{id}/evidence`; `POST /sessions/{id}/clues/{clue_id}/discover` |
| Progress | `GET /sessions/{id}/progression` |
| Session notes | `GET` and `PUT /sessions/{id}/notes`. A save sends `expected_notes_revision`, so an older tab cannot overwrite newer notes |
| Final accusation | `GET /cases/{case_id}/motive-options`, `POST /sessions/{id}/accuse`, `GET /sessions/{id}/resolution` |

### What is stored in the browser

| `localStorage` key | Contents |
|---|---|
| `red-thread-session-v1` | The backend `session_id` |
| `red-thread-local-v3` | The Notes screen's journal, clue connections, dossier pins and recorded theory (client-only; never sent to the backend) |

Sessions live in backend memory. If the backend restarts, `GET /sessions/{id}` returns 404 and the app creates a new session automatically.

### Interrogation chat

- A question appears in the chat as soon as it is sent. Until the first words of the reply arrive, the suspect's bubble shows what they are doing ("thinking…", then moods per suspect from `story.js`); the reply then appears word by word.
- The chat scrolls to the newest message when a question is sent and while the reply streams in. If the player scrolls up to reread, it stays put until they scroll back down or ask again.
- If a reply fails (model down, timeout), nothing is stored: the question stays in the chat with the reason and an **Ask again** button. Unanswered questions do not count toward completing an interview and are gone after a reload.

## Current limitations

- **"Record theory" is local only.** It saves a private working theory in this browser. **Make final accusation** on the same screen is what the backend judges.
- **The first reply can be slower.** The backend loads the model in the background at startup (12–17 s measured on a laptop GPU with `qwen2.5:7b`); a question asked before that finishes waits for it.
- **The Notes screen stays on one device.** Its journal is saved only in this browser. The Session notes drawer is separate: it is saved with the game session and lost if the backend restarts.
