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
│   ├── few_shot_examples.py   two JSON-format examples, deliberately not about the case
│   ├── engine_runner.py       LocalLLMEngine (Ollama / llama.cpp, streaming, typed errors)
│   ├── extractor.py           FactExtractor (parsing + citation stripping)
│   ├── reply_checks.py        check_reply (AI-speak, length, hidden-fact leaks)
│   └── profiler.py            LatencyProfiler (TTFT, throughput, SLA, CSV export)
├── benchmarks/
│   ├── run_latency_benchmark.py      live 50-turn streaming benchmark against Ollama
│   ├── sprint2_benchmark_report.csv  recorded benchmark data
│   ├── visualize_performance.py      statistics + CLI summary + HTML report
│   └── benchmark_visualizer.html     generated Chart.js dashboard
└── tests/
    ├── test_fact_extractor.py        7 tests
    ├── test_latency_profiler.py      3 tests
    ├── test_interrogation_service.py 3 tests
    ├── test_prompt_assembly.py       14 tests (2 currently failing, see section 5)
    └── test_benchmark_visualizer.py  2 tests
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

Returns a list of problems; an empty list means usable. It flags:
- empty replies, and replies over `MAX_REPLY_CHARS = 600`
- "AI-speak", such as "as an AI…" or "I'm sorry, but"
- internal IDs in the spoken text, also when spoken aloud ("fact_029", "Fact 029", "clue #15")
- **leaks**: `LEAK_WINDOW = 5` or more consecutive words copied from the statement of any fact the suspect is not authorized to use

### 3.3 `InterrogationService` (`service.py`)

Runs prompt → engine → extract → check, up to `max_attempts=2` times, with a stricter prompt on the second try.
- Engine errors are **not** retried; they go straight to the fallback.
- Output that was cut off, failed to parse, or had problems is retried.
- It never raises for model problems: the last resort is `fallback_reply` (`is_fallback=True`, no citations).

See `backend_integration_guide.md` for the call signature.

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
python -m pytest tests/test_fact_extractor.py tests/test_latency_profiler.py tests/test_interrogation_service.py tests/test_benchmark_visualizer.py -v
python -m pytest -q          # whole backend, including the API tests
```

**Known issue:** `test_prompt_assembly.py::test_history_is_limited_to_last_four_turns` and `::test_includes_only_authorized_and_revealed_facts` fail. The prompt now renders facts as `[fact_001] …` and keeps the last **6** history messages; the tests expect `fact_001: …` and 4.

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
| Next | Expose streaming (`stream_reply`) through an API route; measure TTFT with real game prompts; update the two stale prompt tests | Open |
