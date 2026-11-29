# Backend Documentation

This folder holds the technical guides for the Red Thread backend. Each module's own README lives next to its code.

## Start here

| Guide | Read it when you need to… |
|---|---|
| [API documentation](api_documentation.md) | call the REST API (frontend), run the backend, or understand status and error codes |
| [LLM integration master guide](llm-integration.md) | understand the trust boundary between the game logic and the LLM |
| [Backend integration guide](backend_integration_guide.md) | call `InterrogationService` from Python |
| [LLM pipeline and telemetry](llm_pipeline.md) | work on parsing, profiling or the latency benchmark |

## Module guides

| Module | README | One-line purpose |
|---|---|---|
| Case data | [`../case_data/readme.md`](../case_data/readme.md) | JSON files, record shapes and authoring rules for a case |
| Shared contracts | [`../shared/readme.md`](../shared/readme.md) | Typed dataclasses and errors exchanged between modules |
| Case Engine | [`../src/case_engine/readme.md`](../src/case_engine/readme.md) | Load, validate and query case data (read-only) |
| Progression | [`../src/progression/readme.md`](../src/progression/readme.md) | Stages, clue and fact authorization, NPC knowledge, evidence reactions |
| Game state | [`../src/game_state/readme.md`](../src/game_state/readme.md) | Sessions, revisions, dialogue history, state transitions |

## Source of truth

The guides describe the code in `backend/api/`, `backend/src/`, `backend/shared/contracts/` and `backend/case_data/`.
If the code changes, update the relevant guide in the same pull request.
Examples are illustrative; the Python signatures and dataclass definitions remain authoritative.

## Import conventions

Run all commands from the `backend/` directory (both `pytest.ini` files put it on `sys.path`).

```python
from src.case_engine import CaseEngine
from src.progression import ProgressionGate
from src.game_state import GameStateManager, InMemoryGameStateRepository
from src.llm import InterrogationService
from shared.contracts.dialogue import DialogueDraft, DialogueMessage
```
