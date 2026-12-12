# Backend tests

Run everything from `backend/` with the project virtual environment active.

```powershell
python -m pytest -q -m "not ollama"        # full offline suite (no model server needed)
python -m pytest tests/api -q              # HTTP API only
```

| Folder | What it covers | Needs Ollama |
|---|---|---|
| `api/` | Every endpoint through the real FastAPI app: envelope, errors, CORS, sessions, clues, progression, dialogue safety and failure handling. Only the model server is faked (`conftest.FakeLLMEngine`). | No |
| `unit/` | Case data loading and validation, case engine, timestamps, NPC knowledge, fact authorization, the Ollama client, the LLM extractor, prompt assembly, reply checks, interrogation service and profiler. | No |
| `integration/` | The benchmark dashboard, and two live tests in `test_full_game_flow_ttft.py` (reply behaviour, and first token within 800 ms). | Live tests only |

Shared fixtures (`conftest.py`) load the real `case_data/case_001` files: `case_001_data`,
`case_001_engine`, `case_001_progression` and `initial_game_state`.

## Live Ollama tests

The live tests are skipped unless `RUN_OLLAMA_TESTS=1` is set, so ordinary runs never call a model.

```powershell
ollama pull qwen2.5:3b-instruct-q4_K_M          # or set OLLAMA_MODEL to the model you use
$env:RUN_OLLAMA_TESTS = "1"
python -m pytest -m ollama -v -s
Remove-Item Env:RUN_OLLAMA_TESTS
```

`OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`) and `OLLAMA_MODEL` are read as usual.
