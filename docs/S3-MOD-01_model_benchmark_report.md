# S3-MOD-01 — Five-Arm Local Model Benchmark Report

**Task:** `S3-MOD-01` (P1, 5 SP) — Acceptance Criterion #10  
**Status:** Tested locally (benchmark + unit/regression tests passed; live web-client E2E demo with recommended `OLLAMA_MODEL` not yet run in this session; not yet merged/CI-verified)

---

## 1. Goal & Hardware Limits

Find the local Ollama model that produces the most natural, non-repetitive suspect dialogue while staying within our hardware and latency limits:

- **GPU / Max VRAM limit:** `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6144 MiB` total VRAM)
- **TTFT SLA:** `p95 < 800 ms`
- **Inference engine:** Local Ollama (`http://127.0.0.1:11434`, zero cloud models)

---

## 2. Method & Fixed Settings

- **Script:** [five_arm_benchmark.py](file:///a:/Chota%20don/red_thread-main%20(1)/red_thread-main/backend/benchmarks/five_arm_benchmark.py)
- **Pipeline reused:**
  - Prompt synthesis: `src/llm/prompt_synthesizer.py` (`build_prompt`)
  - Local inference: `src/llm/engine_runner.py` (`LocalLLMEngine` via thin `BenchmarkLLMEngine` wrapper adding `seed` and `think`)
  - Streaming latency profiling: `src/llm/profiler.py` (`LatencyProfiler`)
  - Fact/clue extraction: `src/llm/extractor.py` (`FactExtractor`)
  - Quality & leak checks: `src/llm/reply_checks.py` (`build_reply_guard`, `check_reply`)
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
  - Summary CSV: [five_arm_summary.csv](file:///a:/Chota%20don/red_thread-main%20(1)/red_thread-main/backend/benchmarks/results/five_arm_summary.csv)
  - Summary JSON: [five_arm_summary.json](file:///a:/Chota%20don/red_thread-main%20(1)/red_thread-main/backend/benchmarks/results/five_arm_summary.json)
  - Blind-scoring CSV (model names hidden, shuffled): [blind_scoring.csv](file:///a:/Chota%20don/red_thread-main%20(1)/red_thread-main/backend/benchmarks/results/blind_scoring.csv) (key in `blind_scoring_key.json`)
  - Raw per-arm outputs: `backend/benchmarks/results/raw_arm_*.json`

---

## 3. Five-Arm Comparison

| Arm | Model | Median TTFT (ms) | p95 TTFT (ms) | SLA (< 800 ms) | Throughput (tok/s) | Peak VRAM (MiB) | Repeated 4-gram Rate | Naturalness (1–5 rubric) | Reply-Check Pass Rate |
| --- | --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |
| **A** | `qwen2.5:3b-instruct-q4_K_M` *(baseline)* | 210.26 | 354.44 | PASS | 21.07 | 3239.0 | 0.6703 | **4.86** | 88.89% |
| **B** | `qwen2.5:7b` | 352.37 | 528.91 | PASS | 8.83 | 5185.0 | 0.6586 | 4.78 | 83.33% |
| **C** | `qwen3:4b` *(thinking OFF)* | 228.83 | 364.94 | PASS | 17.25 | 4007.0 | 0.6322 | 4.74 | 80.56% |
| **D** | `gemma3:4b` | 422.63 | 562.48 | PASS | 15.16 | 4590.0 | **0.4083** | 4.85 | **92.59%** |
| **E** | `llama3.2:3b` | **161.93** | **299.33** | PASS | **26.17** | 3378.0 | 0.6670 | 4.83 | 91.67% |

*VRAM was sampled via `nvidia-smi` during each arm's run. Note: Arm D (`gemma3:4b`) hit 2 read timeouts in Run 1 (Turns 1 and 27: `Local ollama request timed out.`), which are included as `1.0` naturalness / `sla_passed=False` in the 108-turn totals; Arms A, B, C, and E had 0 runtime errors.*

---

## 4. Recommendation

**Recommended model:** **`gemma3:4b` (Arm D)**

Why:
1. **Most natural, least repetitive dialogue:** `gemma3:4b` achieved the **lowest repeated 4-gram rate (`0.4083`)**—roughly **39% lower** than the baseline `qwen2.5:3b-instruct-q4_K_M` (`0.6703`) and all other arms (`0.6322`–`0.6670`).
2. **Highest `reply_checks.py` compliance:** `92.59%` pass rate across all 108 turns with a `4.85 / 5.0` automated rubric score.
3. **Meets latency & VRAM limits:** `562.48 ms` p95 TTFT (well under the `800 ms` SLA), `15.16 tok/s` streaming speed, and `4590.0 MiB` peak VRAM (fits within our `6144 MiB` RTX 3050 6GB limit with ~1.5 GB headroom, unlike `qwen2.5:7b` at `5185.0 MiB` and `8.83 tok/s`).

*Alternative if raw speed is prioritized over variety:* `llama3.2:3b` (Arm E) had the fastest TTFT (`299.33 ms` p95) and throughput (`26.17 tok/s`) with `91.67%` reply-check pass rate, but higher repetition (`0.6670`).

---

## 5. Web Client & `.env.example` Confirmation

- In [backend/.env.example](file:///a:/Chota%20don/red_thread-main%20(1)/red_thread-main/backend/.env.example), `OLLAMA_MODEL` is currently documented as `# OLLAMA_MODEL=qwen2.5:3b-instruct-q4_K_M`.
- To use the recommended model in the final demo, set `OLLAMA_MODEL=gemma3:4b` in `.env` (or update `.env.example` once the team signs off on the switch and completes manual blind scoring of `blind_scoring.csv`).
- **Honest verification note:** `gemma3:4b` was verified through `five_arm_benchmark.py` using the production `src/llm/` pipeline (`build_prompt`, `LocalLLMEngine.stream_generate`, `FactExtractor`, `check_reply`). An interactive end-to-end playthrough in the web client with `OLLAMA_MODEL=gemma3:4b` has **not** yet been executed in this session and should be run before the final demo.

---

## 6. Traceability

- **Acceptance Criterion:** `#10` (Local model selection benchmark for natural suspect dialogue within hardware/TTFT limits)
- **Jira / Task:** `S3-MOD-01`
- **Benchmark & Evidence:** `backend/benchmarks/five_arm_benchmark.py`, `backend/benchmarks/results/`
- **Unit Tests:** `backend/tests/unit/test_five_arm_benchmark.py` (`7 passed`), plus `286` existing regression tests (`293 passed` total excluding 6 pre-existing collection errors from missing `httpx2` / legacy imports)
- **PR:** *Pending — link PR URL when opened*
