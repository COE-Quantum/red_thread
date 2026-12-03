# Red Thread — Real Ollama Integration Test Setup

This guide explains how to run the real Sprint 2 dialogue integration test in simple steps. The test calls the Ollama model installed on your computer. It does not use a fake AI response.

## 1.What the current API + InterrogationService test checks

File: `tests/integration/test_pipeline_ollama_integration.py`

The test performs the following steps:

1. Checks `RUN_OLLAMA_TESTS=1`; otherwise it skips before contacting Ollama.
2. Reads `EngineConfig` from the environment and requires `LLM_BACKEND=ollama`.
3. Creates a real `LocalLLMEngine`, checks the local Ollama server's health, and checks that the configured model is available.
4. Creates the FastAPI application with that real engine and starts it using `TestClient`.
5. Creates a game session through the API.
6. Confirms that the current runtime uses `AuthorizationService` and that the API `DialogueService` has constructed `InterrogationService`.
7. Uses the session's actual game state and `AuthorizationService.authorize_facts()` to determine which facts are allowed for the selected suspect.
8. Sends a dialogue request through `POST /api/v1/sessions/{session_id}/dialogue`. The client does not send `authorized_fact_ids`; the backend derives the permitted facts.
9. Records prompts at the model-engine boundary while delegating generation to the real Ollama engine. The wrapper does not create or alter the model response.
10. Captures the actual `InterrogationService.generate_reply()` result for assertions; the original service method still executes.
11. Checks that the API response is non-fallback, that prompt fact IDs and statements are authorized, that citations are permitted, and that model metrics identify the configured model.
12. Checks that the player and suspect dialogue messages were committed to session history.


## 2. What you need first

- Windows 10/11, macOS or Linux.
- Python 3.10 or newer.
- Ollama installed and running locally.
- The model used by this project, or another compatible model selected with `OLLAMA_MODEL`.
- The Red Thread project ZIP extracted on your computer.

The current backend defaults are:

- Ollama URL: `http://127.0.0.1:11434`
- Model: `qwen2.5:3b-instruct-q4_K_M`
- Backend: `ollama`

The default Qwen2.5 3B Q4_K_M model is approximately 1.9 GB. The exact model tag is listed in the [Ollama model library](https://ollama.com/library/qwen2.5:3b-instruct-q4_K_M).

## 3. Open the backend folder

Extract the project ZIP. Open PowerShell or Command Prompt in the extracted project folder, then enter:

```powershell
cd backend
```

## 4. Create a Python virtual environment

A virtual environment keeps this project's Python packages separate from other Python projects on your computer.

### Windows PowerShell

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```



When the environment is active, the terminal usually shows `(venv)` at the start of the command line.

## 5. Install the backend dependencies

Upgrade pip and install the dependencies already listed by this project:

```bash
python -m pip install pytest pytest-asyncio pydantic requests fastapi httpx2 ollama
```


Check that pytest is installed:

```bash
python -m pytest --version
```

## 6. Install and start Ollama

Download and install Ollama from the [official Ollama download page](https://ollama.com/download). On Windows, complete the installer and start the Ollama application. The local API normally listens on port `11434`.

Check the CLI:

```powershell
ollama --version
```

If the command is not recognised, reopen your terminal after installing Ollama. If Ollama still is not available, check the installation before continuing.

## 7. Download the model used by this project

In the terminal, run:

```powershell
ollama pull qwen2.5:3b-instruct-q4_K_M
```

This downloads the model to your computer. It is a one-time download unless you remove the model or choose another model.

Confirm that it is installed:

```powershell
ollama list
```

You should see `qwen2.5:3b-instruct-q4_K_M` in the list.

You can also test the model manually:

```powershell
ollama run qwen2.5:3b-instruct-q4_K_M
```

## 9. Set the test environment variables

Run these commands in the same terminal where you will execute pytest.

### Windows PowerShell

```powershell
$env:LLM_BACKEND = "ollama"
$env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
$env:OLLAMA_MODEL = "qwen2.5:3b-instruct-q4_K_M"
$env:RUN_OLLAMA_TESTS = "1"
```

### macOS / Linux

```bash
export LLM_BACKEND=ollama
export OLLAMA_BASE_URL=http://127.0.0.1:11434
export OLLAMA_MODEL=qwen2.5:3b-instruct-q4_K_M
export RUN_OLLAMA_TESTS=1
```

`RUN_OLLAMA_TESTS=1` is an intentional safety switch. Without it, pytest skips the live test so normal unit-test runs do not unexpectedly call your model or take extra time.


## 10. Run the real integration test

From the `backend` folder, run:

```bash
python -m pytest tests/integration/test_pipeline_ollama_integration.py -m ollama -v -s
```

The `-s` option lets pytest show the test's diagnostic output directly in the terminal. The test may take longer the first time because Ollama may need to load the model into memory.

### Run the other Sprint 1 and Sprint 2 tests without calling Ollama

```bash
python -m pytest -m "(sprint1 or sprint2 or supporting) and not ollama" -q
```

### Run the complete backend test suite without the live Ollama test

```bash
python -m pytest -m "not ollama" -q
```

To run the live test again, keep `RUN_OLLAMA_TESTS=1` set and rerun its command. To avoid accidental real-model calls during ordinary tests, remove that variable when you finish:

```powershell
Remove-Item Env:RUN_OLLAMA_TESTS -ErrorAction SilentlyContinue
```

## 11. Understand the result

| Result | Meaning |
|---|---|
| `PASSED` | The real Ollama model answered, and the pipeline extracted and validated the reply. |
| `SKIPPED` | `RUN_OLLAMA_TESTS=1` was not set. No model call was made. |
| `FAILED` — Ollama not responding | Start the Ollama application and check port `11434`. |
| `FAILED` — model not installed | Run `ollama pull qwen2.5:3b-instruct-q4_K_M`, or set `OLLAMA_MODEL` to a model you have installed. |
| `FAILED` — pipeline fallback | The model was contacted, but its response did not produce a valid reply after the pipeline's allowed attempts. Read the failure message and `problems` shown by the assertion. |
| `FAILED` — model mismatch | The `OLLAMA_MODEL` environment variable does not match the model configured for this test run. |

## 12. Scope and important limitations

- The current API live test uses the actual `AuthorizationService` provided by `ProgressionGate` and the actual `InterrogationService` used by `DialogueService`.
- It checks one successful response for the first suspect in `CASE_001`. LLM output is probabilistic, so a model that ignores the JSON prompt or produces an invalid/leaking answer can make the test fail.
- This test intentionally does not verify fallback or retry policy. It only rejects fallback as the result of the requested successful live-model scenario.

- The current project stores session state in memory. Sessions disappear when the backend process restarts; this test does not claim otherwise.
- The test does not send case prompts to a hosted model. The backend's `EngineConfig` restricts this inference component to local loopback URLs.


