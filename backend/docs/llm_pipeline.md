# LLM Interrogation Pipeline & Telemetry

**Author:** Devansh Vinayak, Fact-ID Extraction, Telemetry & Quality Lead
**Subsystem:** `backend/src/llm`, `backend/benchmarks`, related tests in `backend/tests`

---

## 1. Mission and scope

`src/llm` is the bridge between the deterministic game backend and a local LLM (Ollama or llama.cpp):

1. **Grounded replies.** The model only phrases facts and clues the backend has authorized. Unauthorized citations are dropped and leaks are rejected.
2. **Resilient parsing.** Messy model output (markdown fences, chat preambles, plain text, `<think>` tags) becomes a validated `DialogueDraft`, or a safe fallback.
3. **Latency SLA verification.** Streaming is instrumented to measure time to first token (`ttft_ms`), generation time and throughput against a < 800 ms TTFT target.
4. **Auditable telemetry.** CSV logs and an HTML dashboard for quality reviews.

---

## 2. File layout

```
backend/
├── src/llm/
│   ├── __init__.py            public exports
│   ├── service.py             InterrogationService: the facade (retry + fallback)
│   ├── prompt_synthesizer.py  build_prompt
│   ├── few_shot_examples.py   two JSON-format examples for the prompt
│   ├── engine_runner.py       LocalLLMEngine (Ollama / llama.cpp, streaming, typed errors)
│   ├── extractor.py           FactExtractor (parsing + citation stripping)
│   ├── firewall.py            cleans player questions and blocks prompt-injection attempts
│   ├── reply_checks.py        check_reply (AI-speak, length, hidden-fact leaks; Sprint 3 ReplyGuard)
│   └── profiler.py            LatencyProfiler (TTFT, throughput, SLA, CSV export)
├── benchmarks/
│   ├── run_latency_benchmark.py      live 50-turn streaming benchmark against Ollama
│   ├── run_adversarial_suite.py      live attack and normal questions through the HTTP API, checks on or off
│   ├── five_arm_benchmark.py         compares five local models on suspect dialogue
│   ├── engine_latency_probe.py       CLI probe: client TTFT and prompt-prefill timing (writes latency_report.json)
│   ├── sprint2_benchmark_report.csv  recorded benchmark data
│   ├── visualize_performance.py      statistics + CLI summary + HTML report
│   └── benchmark_visualizer.html     generated Chart.js dashboard
└── tests/
    ├── unit/test_fact_extractor.py, test_interrogation_service.py, test_prompt_assembly.py,
    │   test_latency_profiler.py, test_telemetry_safety.py, test_engine_stream.py, test_reply_repetition.py,
    │   test_reply_guard.py, test_reply_decisions.py, test_prompt_firewall.py, test_false_claims.py
    ├── adversarial/attacks.json, oracle.py, test_oracle.py
    └── integration/test_pipeline_integration.py, test_benchmark_visualizer.py,
        test_pipeline_ollama_integration.py and test_full_game_flow_ttft.py (live Ollama)
```

---

## 3. Components

### 3.1 `FactExtractor` (`extractor.py`)

`extract(raw_text, request, metrics) -> ExtractionResult`

1. **Strips reasoning tags.** `<think>...</think>` is removed.
2. **Parses in order, stopping at the first that works:**
   1. `exact_json`: `json.loads` on the cleaned text
   2. `markdown_fence`: JSON inside a ```` ```json ```` fence
   3. `enclosed_object`: the outermost `{...}` after a preamble
   4. `fallback_regex`: no JSON at all, so the cleaned text becomes the reply, and `fact_###` / `clue_###` patterns are collected as citations
3. **Sanitizes citations (inside `extract`).** IDs are lower-cased, de-duplicated, and checked:
   - `cited_fact_ids` against `request.authorized_fact_ids`
   - `cited_clue_ids` against `request.presented_clue_ids`
   - With `strip_unauthorized=True` (the default), unauthorized IDs are dropped and reported in `stripped_fact_ids` / `stripped_clue_ids`.
   - With `strip_unauthorized=False`, they are kept, and `draft.validate_against_request` raises `ContractValidationError` (`DRAFT_UNAUTHORIZED_FACT`). This mode is for strict offline evaluation.
4. **Builds the result.** It builds the `DialogueDraft` and runs `validate_against_request`, returning `ExtractionResult(draft, parse_strategy, raw_content, stripped_fact_ids, stripped_clue_ids)`.

### 3.2 `check_reply` (`reply_checks.py`)

The only reply check. Returns a list of problems; an empty list means usable. Each problem is a constant
`CODE: hint`, and the hint is what the retry prompt tells the model. It flags:
- empty replies, and replies over `MAX_REPLY_CHARS = 600`
- "AI-speak", such as "as an AI…" or "I'm sorry, but"
- internal IDs (`fact_###`, `clue_###`) appearing in the spoken text
- replies that echo the question, repeat an earlier reply or copy the prompt's example
- **leaks**: `LEAK_WINDOW = 5` or more consecutive words copied from the statement of any fact the suspect is not authorized to use

**Sprint 3 reply guard (`API_REPLY_VALIDATION`, on by default).** The backend builds a `ReplyGuard` per turn
(`dialogue_service._reply_guard`) and passes it as `check_reply(..., guard=...)`. It adds one reason
code per rule:

| Code | Rejects |
|---|---|
| `UNGROUNDED_DETAIL` | a name, clock time or digit number not in what the NPC may use this turn (its revealable facts, presented clues, reaction, profile, the public case brief and suspect names; never the player's question). Weekday and month names are ordinary words. Any other capitalised word counts as a name, so an unknown place ("I grew up in Mumbai") is rejected on purpose |
| `HIDDEN_KNOWLEDGE` | a term from `case_data/<case>/guard_terms.json` for a fact still locked at the player's stage (or a concealed secret), or 3 consecutive words of a hidden `critical` fact. A term already in text the player has unlocked is allowed |
| `CONFESSION` | first-person confessions ("I killed", "I did it") |
| `PROMPT_LEAK` | prompt section names, or 5 consecutive words of the prompt's fixed rules (`PROMPT_RULE_TEXT`) |
| `UNAUTHORISED_CITATION` | a cited fact or clue the NPC was not given (the citation is no longer just stripped) |
| `VALIDATION_ERROR` | the checks could not run. A missing or invalid `guard_terms.json` gives an unusable guard: the model is not called and the turn ends in a fallback line (fail closed) |

With the guard on, the prompt also gets a short note when the detective claims the suspect already said something
(`deny_false_claims` in `build_prompt`): the suspect never said it and must not go along with it. This lowers false
admissions but does not stop them all.

The stream (`SafeReplyStream`) runs the same guard on complete words before releasing them, so a
rejected term is never shown. Guard terms are at most 4 words (the stream's holdback).

### 3.3 `InterrogationService` (`service.py`)

Runs firewall → prompt → engine → extract → check, up to `max_attempts=2` times, with a stricter prompt on the second try.
- A question blocked by the firewall (`inspect_player_input`) gets a fallback line without calling the model.
- Engine errors are **not** retried; they go straight to the fallback.
- Output that was cut off, failed to parse, or had problems is retried.
- It never raises for model problems: the last resort is `fallback_reply` (`is_fallback=True`, no citations).
- Fallback lines: with `InterrogationService(case_fallback_lines=True)` (set from `API_REPLY_VALIDATION`)
  the line comes from `case_data/<case>/fallback_lines.json`. It is a `hostile_input` line when the model
  was pushed out of its role (`PROMPT_LEAK`, out of character) or the question was blocked
  (`HOSTILE_INPUT`), otherwise a `deflect` line, and is picked from `sha256(request_id)`. An unusable file
  gives the generic safe line. With the flag off, the built-in `SUSPECT_FALLBACK_LINES` are used as before.

Call it the way `api/services/dialogue_service.py` does (one shared engine per app):

```python
service = InterrogationService(engine=engine)          # does not contact the model server
response = service.generate_reply(
    turn.request,                          # DialogueRequest from AuthorizationService
    suspect=suspect, knowledge=facts, clues=presented_clues, revision=state.revision,
    reactions=turn.reactions, concealed_fact_ids=concealed, hidden_statements=hidden,
)
response.draft.content, response.is_fallback, response.fallback_reason, response.attempts
```

`hidden_statements` are the statements of every fact the suspect may not reveal; a reply that copies
5+ consecutive words from one is rejected.

### 3.4 `LatencyProfiler` (`profiler.py`)

- `measure_stream(...)` uses `time.perf_counter()`:
  - `ttft_ms` = time to the first chunk
  - `generation_time_ms` = total time
  - `tokens_per_sec` = throughput
  - `sla_passed` = `ttft_ms < target`. The service uses `target_ttft_ms=800`.
- `record_turn(...)` and `export_csv(path)` write one row per turn with the columns `turn_id, request_id, suspect_id, prompt_tokens, completion_tokens, ttft_ms, generation_time_ms, tokens_per_sec, sla_passed`.

### 3.5 `run_latency_benchmark.py`

A live runner that talks to Ollama over HTTP:
- checks the engine is healthy and the model is installed
- streams from `POST /api/generate`
- runs a warm-up turn before the recorded turns
- uses `127.0.0.1`, not `localhost`, to avoid a Windows IPv6 resolution delay

Arguments: `--url`, `--model` (default `qwen2.5:3b`), `--turns` (default 50), `--output`.

### 3.6 `visualize_performance.py`

Standard library only.
- `parse_benchmark_csv` and `compute_summary_metrics` compute min, mean, median, P90, P95, P99, max and the SLA pass rate.
- `print_cli_summary` prints a summary card in the terminal.
- `generate_html_report` writes `benchmark_visualizer.html` with Chart.js charts:
  - TTFT against the 800 ms line
  - latency breakdown
  - throughput
  - completion tokens against duration
  - a sortable table of the turns

Arguments: `--csv`, `--output`, `--model`, `--open`, `--quiet`.

---

## 4. Setup

### Prerequisites
- Python 3.10+
- [Ollama](https://ollama.com) (or a llama.cpp server)
- Optional: an NVIDIA GPU with 6 GB+ VRAM (CPU works, but more slowly)

### Steps (PowerShell, from the repository root)

```powershell
cd backend
pip install -r requirements.txt
ollama pull qwen2.5:3b-instruct-q4_K_M     # model used by the app (LLM engine default)
ollama list
```

> **Windows note:** use `http://127.0.0.1:11434`, not `http://localhost:11434`. Resolving `localhost` may try IPv6 `::1` first and add about 2 seconds per connection.

The benchmark script defaults to the tag `qwen2.5:3b`. To benchmark the exact model the app uses, pass `--model qwen2.5:3b-instruct-q4_K_M`.

---

## 5. Commands

### Unit tests

```powershell
cd backend
python -m pytest tests/unit/test_fact_extractor.py tests/unit/test_latency_profiler.py tests/unit/test_interrogation_service.py tests/integration/test_benchmark_visualizer.py -v
```

### Live benchmark

```powershell
python -m benchmarks.run_latency_benchmark --model qwen2.5:3b-instruct-q4_K_M --turns 50 --output benchmarks/sprint2_benchmark_report.csv
```

### Dashboard

```powershell
python -m benchmarks.visualize_performance            # summary card + HTML
python -m benchmarks.visualize_performance --open     # also open it in the browser
```

Output: `backend/benchmarks/benchmark_visualizer.html`.

---

## 6. Recorded results

50 live turns, `qwen2.5:3b` (Q4_K_M) on Ollama, NVIDIA GeForce RTX 4050 Laptop GPU (6 GB).
Recomputed from `sprint2_benchmark_report.csv` with `compute_summary_metrics`:

| Metric | Result | Target | Status |
|---|---|---|:---:|
| SLA pass rate | 100% (50/50) | ≥ 95% | PASS |
| Min TTFT | 25.90 ms | < 800 ms | PASS |
| Mean TTFT | 45.96 ms | < 800 ms | PASS |
| Median TTFT | 38.23 ms | | |
| P95 TTFT | 65.56 ms | < 800 ms | PASS |
| Max TTFT (first turn) | 217.19 ms | < 800 ms | PASS |
| Mean throughput | 30.92 tokens/s | > 20 tokens/s | PASS |
| Mean generation time | 611.89 ms | | |
| Mean completion length | 18.9 tokens (prompt: 42 tokens per turn) | | |

These figures come from the benchmark's own short prompt (42 tokens). A real interrogation prompt is much longer (persona, facts, few-shot examples), so in-game TTFT will be higher. The CSV does not record which parse strategy each turn used.

---

## 7. Roadmap status

| Phase | Deliverable | Status |
|---|---|---|
| 1. Multi-strategy parser | `extractor.py`, `test_fact_extractor.py` | Done |
| 2. Streaming telemetry and SLA profiler | `profiler.py`, `test_latency_profiler.py` | Done |
| 3. Live GPU benchmark | `run_latency_benchmark.py`, `sprint2_benchmark_report.csv` | Done |
| 4. Telemetry dashboard | `visualize_performance.py`, `benchmark_visualizer.html` | Done |
| 5. Backend integration | `InterrogationService` wired into `POST /sessions/{id}/dialogue` via `DialogueService` | Done |
| 6. Streaming | `stream_reply` = `generate_reply(on_token=...)` (retry and checks included), served by `POST /sessions/{id}/dialogue/stream` with leak-checked deltas; used by the frontend | Done |
