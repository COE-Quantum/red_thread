# S3-MOD-01 — Five-Arm Local Model Benchmark Report

**Task:** `S3-MOD-01` (P1, 5 SP) — Acceptance Criterion #10  
**Status:** Tested locally (benchmark re-run + unit/regression tests passed; manual blind scoring of `blind_scoring.csv` and live web-client E2E demo check pending before switching `OLLAMA_MODEL`)

---

## 1. Goal & Hardware Limits

Evaluate five local Ollama models on suspect interrogation dialogue to identify the best candidate for natural, non-repetitive dialogue within our hardware and latency limits:

- **GPU / Max VRAM limit:** `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6144 MiB` total VRAM)
- **TTFT SLA:** `p95 < 800 ms`
- **Inference engine:** Local Ollama (`http://127.0.0.1:11434`, zero cloud models)

---

## 2. Method & Fixed Settings

- **Script:** [five_arm_benchmark.py](../backend/benchmarks/five_arm_benchmark.py)
- **Pipeline reused:**
  - Prompt synthesis: `src/llm/prompt_synthesizer.py` (`build_prompt`, including resolved evidence `reactions` and `concealed_fact_ids` matching `src/progression/authorization.py`)
  - Local inference: `src/llm/engine_runner.py` (`LocalLLMEngine` via thin `BenchmarkLLMEngine` wrapper adding `seed` and `think`)
  - Streaming latency profiling: `src/llm/profiler.py` (`LatencyProfiler`)
  - Fact/clue extraction: `src/llm/extractor.py` (`FactExtractor`)
  - Quality & leak checks: `src/llm/reply_checks.py` (`build_reply_guard`, `check_reply`) matching production `api/services/dialogue_service.py._reply_guard` (allowing presented clues, case title/description, suspect names, and evidence reactions; checking `turn.dialogue_history` suspect lines, `truncated` outputs, unauthorized citations, and malformed JSON)
  - Health check: `benchmarks/run_latency_benchmark.py` (`check_engine_health`)
- **Workload:** Same **36 production dialogue turns** (12 turns × 3 suspects from `case_001`: `suspect_001` Anaya Kapoor, `suspect_002` Kabir Malhotra, `suspect_003` Dr. Nisha Verma), **1 warmup run + 3 measured runs** per arm (**108 measured turns per arm**, 540 total).
- **Shared settings across all 5 arms:**
  - `temperature = 0.65`
  - `seed = 42`
  - `num_predict` (max tokens) = `140`
  - `num_ctx = 4096`
  - `response_format = "json"`
  - Arm C (`qwen3:4b`) explicitly sets `"think": false` in the Ollama payload so reasoning tokens do not distort TTFT.
- **Evidence artifacts:**
  - Summary CSV: [five_arm_summary.csv](../backend/benchmarks/results/five_arm_summary.csv)
  - Summary JSON: [five_arm_summary.json](../backend/benchmarks/results/five_arm_summary.json)
  - Blind-scoring CSV (model names hidden, shuffled): [blind_scoring.csv](../backend/benchmarks/results/blind_scoring.csv) (key in [blind_scoring_key.json](../backend/benchmarks/results/blind_scoring_key.json))
  - Raw per-arm outputs: `backend/benchmarks/results/raw_arm_*.json`

---

## 3. Five-Arm Comparison

| Arm | Model | Errors | Median TTFT (ms) | p95 TTFT (ms) | SLA (< 800 ms) | Throughput (tok/s) | Peak VRAM (MiB) | Within-Run 4-gram Rep. | Naturalness (1–5 rubric) | Reply-Check Pass Rate |
| --- | --- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| **A** | `qwen2.5:3b-instruct-q4_K_M` *(baseline)* | 0 | 221.73 | **359.21** | PASS | 48.90 | **2665.0** | 0.0550 | 4.81 | 87.96% |
| **B** | `qwen2.5:7b` | 0 | 417.27 | 632.85 | PASS | 22.12 | 4766.0 | **0.0138** | 4.84 | 90.74% |
| **C** | `qwen3:4b` *(thinking OFF)* | 0 | 275.25 | 483.67 | PASS | 42.14 | 3691.0 | 0.0235 | **4.92** | **95.37%** |
| **D** | `gemma3:4b` | 2 | 508.27 | 730.94 | PASS | 39.82 | 4287.0 | 0.0179 | 4.86 | 93.52% |
| **E** | `llama3.2:3b` | 0 | **206.83** | 372.17 | PASS | **56.63** | 3075.0 | 0.0182 | 4.90 | 93.52% |

*Notes:*
- *VRAM was sampled via `nvidia-smi` during each arm's run. All 5 models fit within the `6144 MiB` limit (including `qwen2.5:7b` at `4766.0 MiB`).*
- *Throughput (`tok/s`) uses Ollama's `eval_count / eval_duration`.*
- *Repetition is computed within each run and averaged across the 3 runs.*
- *Arm D (`gemma3:4b`) hit 2 timeouts (`error_count = 2`), which are counted as SLA misses and `1.0` naturalness in the 108-turn averages.*

---

## 4. Recommendation

**Current recommendation:** **Hold off on switching `OLLAMA_MODEL` until manual blind scoring of `blind_scoring.csv` is complete.**

Based on the corrected automated metrics:
1. **Top candidate for quality & reliability:** **`qwen3:4b` (thinking OFF, Arm C)** achieved the highest automated naturalness rubric (`4.92 / 5.0`) and highest production reply-check pass rate (`95.37%`) with `0` errors, `275.25 ms` median TTFT (`483.67 ms` p95), `42.14 tok/s`, `3691.0 MiB` peak VRAM, and `0.0235` within-run repetition (vs `0.0550` for the baseline).
2. **Top candidate for speed & variety:** **`llama3.2:3b` (Arm E)** achieved the fastest median TTFT (`206.83 ms`, `372.17 ms` p95) and highest throughput (`56.63 tok/s`) with `0` errors, `0.0182` repetition, `4.90 / 5.0` rubric, and `93.52%` reply-check pass rate.
3. **Why not `gemma3:4b` (Arm D):** After fixing the guard and per-run repetition calculation, `gemma3:4b` had the slowest TTFT (`508.27 ms` median, `730.94 ms` p95) and `2` timeouts, without beating `qwen3:4b` or `llama3.2:3b` on automated naturalness or reliability.

**Next step:** Complete manual 1–5 blind scoring in [blind_scoring.csv](../backend/benchmarks/results/blind_scoring.csv) to confirm human preference between `qwen3:4b` (thinking OFF) and `llama3.2:3b` before updating `OLLAMA_MODEL`.

---

## 5. Web Client & `.env.example` Confirmation

- In [backend/.env.example](../backend/.env.example), `OLLAMA_MODEL` is currently documented as `# OLLAMA_MODEL=qwen2.5:3b-instruct-q4_K_M`.
- Note that if `qwen3:4b` is chosen after blind scoring, `src/llm/engine_runner.py` would also need `"think": false` wired into production Ollama payloads so thinking mode does not distort live TTFT.
- **Honest verification note:** An interactive end-to-end playthrough in the web client has **not** yet been executed in this session and should be run after selecting the final model from blind scoring.

---

## 6. Traceability

- **Acceptance Criterion:** `#10` (Local model selection benchmark for natural suspect dialogue within hardware/TTFT limits)
- **Jira / Task:** `S3-MOD-01`
- **Benchmark & Evidence:** `backend/benchmarks/five_arm_benchmark.py`, `backend/benchmarks/results/`
- **Unit Tests:** `backend/tests/unit/test_five_arm_benchmark.py` (`9 passed`), plus `286` existing regression tests (`295 passed` total excluding 6 pre-existing collection errors from missing `httpx2` / legacy imports)
- **PR:** *Pending — link PR URL when opened*
