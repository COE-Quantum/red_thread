# Red Thread — Beginner Guide to the Sprint 1 and Sprint 2 Tests

This guide explains the test files in simple language. The tests use the project's real `CASE_001` data and real backend services. They do not change production code.

## How to read one test

Most tests follow three steps:

1. **Arrange** — prepare the data needed for the test.
2. **Act** — call the function or service being tested.
3. **Verify** — use `assert` to check the expected result.

Example:

```python
def test_case_id_is_correct(case_001_engine):
    # Act: read the case ID.
    actual_id = case_001_engine.case_id

    # Verify: it should be CASE_001.
    assert actual_id == "case_001"
```

`assert` means: “this result must be true”. If it is false, pytest marks the test as failed.

## What the shared fixtures do

The file `conftest.py` contains reusable test data. Pytest makes these fixtures available automatically when a test includes their name in its function arguments.

| Fixture | Simple meaning |
|---|---|
| `project_case_data_root` | Folder containing the real case JSON files |
| `case_001_data` | CASE_001 loaded into contract objects |
| `case_001_engine` | Read-only CaseEngine for CASE_001 |
| `case_001_gate` | Progression and authorization service for the case |
| `initial_game_state` | A fresh in-memory game state for a test |
| `tmp_path` | A temporary folder created by pytest; safe for changing copied JSON files |

A test should use `tmp_path` when it needs to break a JSON file. Never damage the original case files just to test an error condition.

## Test file map and sprint scope

| Test file  | What it checks |
|---|---|
| `test_case_data_loader.py`  | Required JSON files load; missing, malformed or unexpected data is rejected |
| `test_case_validation.py` | Case, clue, fact and timeline references agree; invalid records are reported |
| `test_case_engine.py`  | The engine reads records, finds IDs and does not invent timeline order |
| `test_temporal.py`  | Timestamp certainty labels and safe event ordering |
| `test_case_data_invariants.py`  | IDs, record lists and cross-file fact references stay consistent |
| `test_telemetry_safety.py` | Profiler stores performance measurements without prompt or story text |
| `test_npc_knowledge.py` | Current known, unknown and secret NPC fact lists are valid |
| `test_context_authorization.py`| The backend authorizes only permitted NPC facts, and the player cannot supply authorized fact IDs |
| `test_pipeline_integration.py`  | Current FastAPI dialogue route using real `DialogueService`, `AuthorizationService` and `InterrogationService`; only the low-level LLM engine is fake  |
| `test_pipeline_ollama_integration.py`  | Opt-in live Ollama test through the current API route, `AuthorizationService` and `InterrogationService` |

## Python terms used in the tests

- `pytest.raises(ErrorName)`: checks that the code raises the expected error.
- `replace(old_object, ...)`: makes a changed copy of a read-only data object. It does not change the original case data.
- `set(values)`: makes a collection of unique values. It is useful for checking duplicates or comparing IDs without order.
- `isdisjoint(other_set)`: checks that two groups have no common values.
- `json.loads(text)`: converts JSON text into Python data, such as a dictionary or list.
- `json.dumps(data)`: converts Python data back into JSON text.
- `shutil.copytree(source, destination)`: copies the case folder for a safe negative test.
- `FakeSuccessfulAdapter`: returns a fixed test response instead of calling a live AI model.
- `LocalLLMEngine`: sends a real request to the local Ollama API.
- `RUN_OLLAMA_TESTS=1`: an environment switch that allows the live model test to run.
- `inspect.signature(method).parameters`: lists the inputs accepted by a method. Here it checks that a player cannot send their own authorized fact IDs.
- `SimpleNamespace`: creates a small object with named fields. The fake adapter uses it to return the same fields the real model adapter returns.
- `PreparedDialogueTurn`: a dialogue request that the backend has already checked and approved.
- `relation, basis, reason = ...`: stores the three values returned by the timeline comparison function in three named variables.

## Run the tests

Open a terminal in the `backend` folder, then run:

```bash
pytest -q -m sprint1
pytest -q -m "sprint2 and not ollama"
pytest -q -m supporting
pytest -q -m "sprint1 or sprint2 or supporting"
```

The last command runs the complete new Sprint 1/Sprint 2 marked set. The live Ollama test is skipped unless `RUN_OLLAMA_TESTS=1` is set.

For the real local model test, first follow `OLLAMA_INTEGRATION_TEST_SETUP.md`, then run:

```bash
python -m pytest tests/test_pipeline_ollama_integration.py  -v -s
```

## Scope notes and workflow deviations

- **Sessions:** The current project uses `InMemoryGameStateRepository`. Session state is held in memory and disappears when the backend process restarts. The new tests do not claim that sessions are saved or recoverable after restart.
- **Fallback/retry:** No new test in this suite checks fallback or retry behaviour. Older fallback-related tests have not been changed; the team can edit them later as requested.
- **AI beliefs:** The current NPC JSON contract contains known, unknown and secret fact lists. It does not accept an authored `beliefs` field. Belief data should be added only after the data contract and case files are approved together.
- **Dialogue flow:** The integration tests follow the current API path: `DialogueService` → `AuthorizationService` → `InterrogationService`. The legacy `src/dialogue_generator` module (`DialoguePipeline`) has been removed and is no longer tested.
- **Fake-model integration:** `test_pipeline_integration.py` uses a fixed fake response. It checks deterministic backend flow without starting Ollama.
- **Real-model integration:** `test_pipeline_ollama_integration.py` calls the configured local Ollama model. It is opt-in and needs `RUN_OLLAMA_TESTS=1`. It checks one successful C2 response; it does not test fallback/retry handling, the API route or session durability. Setup steps are in `Ollama_integration_test_setup.md`.
- **Telemetry:** The telemetry tests check the profiler record and CSV shape. They do not prove that every application log has been privacy-audited or that a production SLA is met.

## Where expected results come from

The tests use actual JSON files, real Python contracts, CaseEngine, authorization services and `InterrogationService` dialogue classes from this repository. For critical story facts — for example, which suspect knows a fact — the narrative owner or backend lead should approve the expected result. Do not blindly calculate every expected result from the same function being tested, because the same defect could then exist in both the code and the test.
