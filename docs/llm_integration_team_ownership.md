# LLM Integration Team Specification & Ownership

**Project:** Red Thread AI Detective
**Team track:** LLM Integration & Character Interrogation Engine
**Milestone:** Sprint 2 (sub-800 ms streaming latency and fact-ID-gated interrogation)
**Model:** `qwen2.5:3b-instruct-q4_K_M` (Qwen2.5-3B-Instruct, Q4_K_M)
**Inference engine:** local Ollama (`http://127.0.0.1:11434`) or llama.cpp

---

## 1. Team charter

The **LLM Integration Team** connects the deterministic backend (Case Engine and Progression Gate) with a local open-source LLM. Three engineers own three layers of the pipeline:

```
┌──────────────────────────────┬──────────────────────────────┬──────────────────────────────┐
│      ANSHUL PRAJAPATI        │  ANAND SAHNI & DEVANSH V.    │       DEVANSH VINAYAK        │
│ Engine & Streaming Runtime   │ Prompt Synthesizer & Spec    │ Extraction, Facade & QA      │
├──────────────────────────────┼──────────────────────────────┼──────────────────────────────┤
│ • Local Ollama / llama.cpp   │ • Contract-driven prompts    │ • InterrogationService facade│
│ • Quantized model (Q4_K_M)   │ • Player-input fencing       │ • Multi-strategy parser      │
│ • Token streaming            │ • Persona & speech directives│ • Citation sanitization      │
│ • Timeouts & typed errors    │ • Few-shot JSON examples     │ • TTFT profiler & benchmark  │
│ • Latency probe script       │ • Prompt assembly tests      │ • Telemetry dashboard        │
└──────────────────────────────┴──────────────────────────────┴──────────────────────────────┘
```

---

## 2. Ownership and deliverables

### Member 1: Anshul Prajapati
**Role:** Local Engine & Streaming Runtime Lead
**Responsibility:** Run inference fully offline on consumer hardware and stream tokens fast enough for the < 800 ms TTFT target.

1. **Local serving.**
   - `LocalLLMEngine` talks to Ollama, or to a llama.cpp server when `LLM_BACKEND=llama_cpp`.
   - Base URLs must be local addresses; `_validate_local_url` rejects anything else.
2. **Model choice.** `qwen2.5:3b-instruct-q4_K_M` (about 2 GB).
3. **Streaming.**
   - `stream_generate` yields token events followed by one completion event, and turns every failure into an error event.
   - `stream_sse` and `stream_ndjson` serialize the stream for HTTP. These helpers exist, but **no API route uses them yet**.
4. **Robustness.**
   - Separate connect, read, total-deadline and cold-start timeouts (`LLM_*` variables).
   - `warmup()` pre-loads the model.
   - Typed errors: `EngineUnavailableError`, `ModelNotFoundError`, `EngineTimeoutError`, `EngineRuntimeError`, `EmptyCompletionError`, `IncompleteStreamError`.
5. **Generation budget.** `temperature=0.3`, `top_p=0.9`, `num_predict=140`, `num_ctx=4096`, all set by environment variables.

Files:
- [`backend/src/llm/engine_runner.py`](../backend/src/llm/engine_runner.py): Ollama / llama.cpp streaming engine
- [`backend/scripts/setup_models.ps1`](../backend/scripts/setup_models.ps1): pulls and verifies `qwen2.5:3b-instruct-q4_K_M`
- [`backend/benchmarks/engine_latency_probe.py`](../backend/benchmarks/engine_latency_probe.py): command-line latency probe against a live engine. It is a script, not a pytest test.

---

### Member 2: Anand Kumar Sahni & Devansh Vinayak
**Track:** Persona engineering and prompt synthesis
**Pull request:** [PR #10](https://github.com/LNCT-Quantum/red_thread/pull/10)
- Original assignee and initial draft: Anand Kumar Sahni
- Production refactor and implementation lead: Devansh Vinayak

**Responsibility:** Build the suspect's prompt directly from backend contracts (`DialogueRequest`, `Suspect`, `Fact`, `Clue`, `ResolvedReaction`), with no hard-coded case content.

1. **`prompt_synthesizer.py` (`build_prompt`)**
   - It renders:
     - the persona (name, age, occupation, background, relationship to the victim)
     - speech style and personality traits
     - authorized facts, with secrets marked "you are hiding this"
     - resolved evidence reactions
     - presented clues
     - recent history
   - The case title is loaded from `case_data/{case_id}/case.json`.
   - **Player-input fence.** Player text is wrapped in `<player_question>…</player_question>` and declared untrusted. A closing tag inside the text is escaped (`</player_question>` → `<\/player_question>`).
   - **History window.** The last **6** history messages, which is 3 exchanges.
   - **Fact gating.**
     - The facts come from `DialogueRequest.authorized_fact_ids`, which the Progression Gate (`src/progression/authorization.py`) decides.
     - A legacy `reveal_level <= revision` filter is still in the code, but current case data has no `reveal_level`, so every authorized fact passes it.
   - **Output schema.** One JSON object with `content`, `cited_fact_ids` and `cited_clue_ids`. Attempt 2 uses a stricter variant (`strict=True`).
2. **`few_shot_examples.py`**
   - Two short examples that teach a 3B model to answer in valid JSON and in voice.
   - Exposes `render_few_shot_examples()`.
3. **`test_prompt_assembly.py`**: 14 tests.
   - Two of them (`test_history_is_limited_to_last_four_turns`, `test_includes_only_authorized_and_revealed_facts`) are out of date: they expect a 4-message window and a `fact_001: …` format.
4. **Root `README.md`**: initial draft by Anand Kumar Sahni, overhaul by Devansh Vinayak. It has since been updated to match the implemented `/api/v1` endpoints.

Files:
- [`backend/src/llm/prompt_synthesizer.py`](../backend/src/llm/prompt_synthesizer.py)
- [`backend/src/llm/few_shot_examples.py`](../backend/src/llm/few_shot_examples.py)
- [`backend/tests/unit/test_prompt_assembly.py`](../backend/tests/unit/test_prompt_assembly.py)
- [`README.md`](../README.md)

---

### Member 3: Devansh Vinayak
**Role:** Fact-ID Extraction, Telemetry & Quality Lead
**Responsibility:** Turn raw model output into a safe `DialogueDraft`, measure latency against the SLA, provide the single facade the backend calls, and export auditable telemetry.

1. **Facade: `InterrogationService` (`service.py`).**
   - `generate_reply` runs prompt → engine → extract → check, with up to 2 attempts and a safe fallback. The API uses this for every dialogue turn.
   - `stream_reply` is the same turn with its tokens passed on. `POST /sessions/{id}/dialogue/stream` uses it.
2. **Parser: `FactExtractor` (`extractor.py`).** Tries `exact_json` → `markdown_fence` → `enclosed_object` → `fallback_regex` in order, so model output never causes an unhandled parse crash.
3. **Reasoning-tag stripping.** Removes `<think>…</think>`.
4. **Citation sanitization (inside `extract`).** Checks the model's `cited_fact_ids` against `authorized_fact_ids` and `cited_clue_ids` against `presented_clue_ids`, and drops anything unauthorized. `DialogueDraft.validate_against_request` re-checks the result.
5. **Reply checks: `check_reply` (`reply_checks.py`).** Rejects:
   - empty or overlong replies
   - AI-speak
   - internal IDs in the spoken text
   - 5 or more consecutive words copied from a fact the suspect may not reveal
6. **Profiler: `LatencyProfiler` (`profiler.py`).** Uses `time.perf_counter()` for TTFT, duration and tokens/sec, against an 800 ms SLA, with CSV export.
7. **Benchmark and dashboard.** 50 live turns on an NVIDIA RTX 4050 laptop GPU → `sprint2_benchmark_report.csv` → `benchmark_visualizer.html` (Chart.js).

Files:
- [`backend/src/llm/service.py`](../backend/src/llm/service.py), [`extractor.py`](../backend/src/llm/extractor.py), [`reply_checks.py`](../backend/src/llm/reply_checks.py), [`profiler.py`](../backend/src/llm/profiler.py), [`__init__.py`](../backend/src/llm/__init__.py)
- [`backend/benchmarks/run_latency_benchmark.py`](../backend/benchmarks/run_latency_benchmark.py), [`sprint2_benchmark_report.csv`](../backend/benchmarks/sprint2_benchmark_report.csv), [`visualize_performance.py`](../backend/benchmarks/visualize_performance.py), [`benchmark_visualizer.html`](../backend/benchmarks/benchmark_visualizer.html)
- Tests:
  - [`test_interrogation_service.py`](../backend/tests/unit/test_interrogation_service.py)
  - [`test_fact_extractor.py`](../backend/tests/unit/test_fact_extractor.py)
  - [`test_latency_profiler.py`](../backend/tests/unit/test_latency_profiler.py)
  - [`test_benchmark_visualizer.py`](../backend/tests/integration/test_benchmark_visualizer.py)
- Docs: [`backend/docs/architecture.md`](../backend/docs/architecture.md), [`backend/docs/llm_pipeline.md`](../backend/docs/llm_pipeline.md)

---

## 3. End-to-end interrogation flow

```mermaid
sequenceDiagram
    autonumber
    actor Player as Detective (frontend)
    participant API as DialogueService (backend API)
    participant Gate as GameStateManager + Progression Gate
    participant Prompt as build_prompt (Anand & Devansh)
    participant Engine as LocalLLMEngine (Anshul)
    participant QA as Profiler, FactExtractor, check_reply (Devansh)

    Player->>API: POST /sessions/{id}/dialogue
    API->>Gate: prepare_dialogue_turn
    Gate-->>API: DialogueRequest (authorized facts) + reactions
    API->>Prompt: InterrogationService.generate_reply
    Prompt->>Engine: persona prompt with fenced player question
    Engine-->>QA: streamed tokens (TTFT measured)
    QA->>QA: parse, strip <think>, drop unauthorized citations, check leaks
    QA-->>API: InterrogationResponse (draft or fallback)
    API->>Gate: complete_dialogue_turn + append both messages
    API-->>Player: npc_response + updated state (single JSON response)
```

---

## 4. Verification results

From the 50-turn benchmark CSV, recomputed with `compute_summary_metrics`:

| Subsystem | Metric | Result | Target | Status |
|---|---|:---:|:---:|:---:|
| Engine runner | Local inference | Ollama `127.0.0.1:11434` | Offline | PASS |
| Engine runner | Model class | `qwen2.5:3b` (Q4_K_M) | 3B | PASS |
| Profiler | Mean TTFT | 45.96 ms | < 800 ms | PASS |
| Profiler | P95 TTFT | 65.56 ms | < 800 ms | PASS |
| Profiler | SLA pass rate | 100% (50/50) | ≥ 95% | PASS |
| Profiler | Throughput | 30.92 tokens/s | > 20 tokens/s | PASS |
| Extractor | Parse robustness | No unhandled parse errors (by design: plain-text fallback) | No crashes | PASS |
| Prompt | Contract-driven prompt | Built from backend contracts; case title loaded from data | No hard-coded case data | PASS (2 stale tests to update) |

These figures used the benchmark's short prompt (42 tokens per turn); the full in-game interrogation prompt is longer.