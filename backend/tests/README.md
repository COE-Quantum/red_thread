# Backend tests

Run everything from `backend/` with the project virtual environment active.

```powershell
python -m pytest -q -m "not ollama"        # full offline suite (no model server needed)
python -m pytest tests/api -q              # HTTP API only
```

| Folder | What it covers | Needs Ollama |
|---|---|---|
| `api/` | Every endpoint through the real FastAPI app: envelope, errors, CORS, sessions, clues, progression, dialogue safety and failure handling. Only the model server is faked (`conftest.FakeLLMEngine`). | No |
| `unit/` | Case data loading and validation, case engine, timestamps, NPC knowledge, fact authorization, the LLM extractor, prompt assembly, interrogation service and profiler. | No |
| `integration/` | Full pipeline with a scripted engine, the benchmark dashboard, and two live tests (`test_pipeline_ollama_integration.py`, `test_full_game_flow_ttft.py`). | Live tests only |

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

## Known issues

`unit/test_engine_timeouts.py` and `unit/test_reply_copying.py` fail at import: they reference
`parse_keep_alive` and `example_replies`, which no longer exist in `src/llm`. Exclude them with
`--ignore` until they are updated.
