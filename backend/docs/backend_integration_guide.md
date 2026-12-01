# LLM Integration Subsystem: Backend Integration Guide

**Module:** `src.llm`
**Model:** `qwen2.5:3b-instruct-q4_K_M` via local Ollama (`http://127.0.0.1:11434`), or llama.cpp
**Performance SLA:** time to first token (TTFT) < 800 ms

> In the running app you normally don't call this directly: `api/services/dialogue_service.py`
> already wires it into `POST /sessions/{id}/dialogue`. Use this guide when you work on that service,
> write tests, or build tooling.

---

## 1. The single entry point

```python
from src.llm import InterrogationService

service = InterrogationService()          # creates a LocalLLMEngine from the LLM_* environment variables
# or share an existing engine (what the API does):
service = InterrogationService(engine=existing_engine)
```

Creating the service does **not** contact the model server. Use `engine.check_health()` for that.
`InterrogationService(max_attempts=2)` is the default number of generation attempts before falling back.

---

## 2. `generate_reply(...)`: one complete turn

```python
response = service.generate_reply(
    prepared_turn.request,                 # DialogueRequest built by the Progression Gate
    suspect=engine.get_suspect(suspect_id),
    knowledge=tuple(engine.get_fact(f) for f in prepared_turn.request.authorized_fact_ids),
    clues=tuple(engine.get_clue(c) for c in prepared_turn.request.presented_clue_ids),
    revision=state.revision,
    reactions=prepared_turn.reactions,     # ResolvedReaction tuple from the gate
    concealed_fact_ids=fact_auth.concealed_fact_ids,   # authorized facts that are this suspect's secrets
    hidden_statements=hidden,              # statements of every NON-authorized fact (leak detection)
)

draft = response.draft                     # DialogueDraft
draft.content                              # in-character reply
draft.cited_fact_ids                       # only IDs from request.authorized_fact_ids
draft.cited_clue_ids                       # only IDs from request.presented_clue_ids
draft.metrics                              # GenerationMetrics (model_id, TTFT, generation time, tokens)

if response.is_fallback:                   # safe deflection was used
    print(response.fallback_reason, response.attempts, response.problems)
```

**It never raises for model problems.** For each attempt it:

1. **Builds the prompt** with `build_prompt(...)`. The second attempt uses `strict=True`.
2. **Streams the generation** through `LocalLLMEngine.stream_generate`, timed by `LatencyProfiler`.
3. **Retries** if the output was cut off.
4. **Parses** with `FactExtractor.extract`, which also strips unauthorized citations.
5. **Checks the reply** with `check_reply(content, hidden_statements)`:
   - empty replies
   - AI-speak, or internal `fact_###` / `clue_###` IDs in the spoken text
   - over 600 characters
   - 5 or more consecutive words copied from a hidden fact
   - plain-text output that still contains JSON fragments

**When it falls back.** It returns `fallback_reply(...)` (`is_fallback=True`, cites nothing) in three cases:
- prompt synthesis fails
- the engine reports an error (unavailable, timeout, crash); there is no retry in this case
- every attempt has problems

The fallback line is `SAFE_FALLBACK_TEXT`.

`InterrogationResponse` fields: `draft`, `extraction_result`, `prompt_used`, `is_fallback`, `fallback_reason`, `attempts`, `problems`.

---

## 3. `stream_reply(...)`: token streaming

`stream_reply` yields:
- `{"type": "token", "token": str, "ttft_ms": float | None}` for each token
- `{"type": "error", "error": {...}}` on failure
- one final `{"type": "done", "response": InterrogationResponse}`

```python
for event in service.stream_reply(prepared_turn.request, suspect=suspect, revision=state.revision):
    if event["type"] == "token":
        print(event["token"], end="", flush=True)
    elif event["type"] == "done":
        final = event["response"]
```

**Not exposed by the API yet.** No route streams to the frontend; dialogue is returned in one response.

---

## 4. What happens inside

```
DialogueRequest + Suspect + facts + clues + reactions
                 │
                 ▼
┌──────────────────── InterrogationService ────────────────────┐
│ 1. build_prompt (prompt_synthesizer.py + few_shot_examples)   │
│    • persona, background, speech style, traits                │
│    • authorized facts; secrets marked "you are hiding this"   │
│    • resolved evidence reactions and presented clues          │
│    • last 6 history messages                                  │
│    • player text fenced in <player_question> (closing tag     │
│      escaped) and declared untrusted                          │
│ 2. LocalLLMEngine.stream_generate (engine_runner.py)          │
│    • Ollama or llama.cpp, local URLs only, typed errors       │
│ 3. LatencyProfiler (profiler.py): TTFT, tokens/sec            │
│ 4. FactExtractor (extractor.py)                               │
│    • strips <think> tags; parses exact_json → markdown_fence  │
│      → enclosed_object → fallback_regex                       │
│    • drops unauthorized fact/clue citations                   │
│ 5. check_reply (reply_checks.py)                              │
└───────────────────────────────────────────────────────────────┘
                 │
                 ▼
        InterrogationResponse (draft, is_fallback, …)
```

**Who decides which facts are allowed?** The Progression Gate (`src/progression/authorization.py`) does, before this service is called.

`build_prompt` still contains a legacy `reveal_level <= revision` filter. Current case data has no `reveal_level` field, so every authorized fact passes it.

---

## 5. Engine configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `LLM_BACKEND` | `ollama` | `ollama` or `llama_cpp` |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Must be a local address |
| `OLLAMA_MODEL` | `qwen2.5:3b-instruct-q4_K_M` | Model tag |
| `LLAMA_CPP_BASE_URL` | `http://127.0.0.1:8080` | llama.cpp server |
| `LLM_CONNECT_TIMEOUT_S` / `LLM_READ_TIMEOUT_S` | `5` / `10` | Connect timeout / max silence between two streamed tokens |
| `LLM_FIRST_TOKEN_TIMEOUT_S` | `60` | Warm model: max wait for the first token (covers processing an uncached prompt) |
| `LLM_TOTAL_DEADLINE_S` | `30` | Hard cap on token generation, counted from the first token |
| `LLM_COLD_START_TIMEOUT_S` | `120` | Max wait for the first token while the model loads (first use, or idle past keep-alive) |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long Ollama keeps the model loaded; the engine treats it as cold after this much idle time. `-1` = forever |
| `API_LLM_WARMUP` | `true` | Load the model in a background thread when the API starts |
| `LLM_NUM_PREDICT` / `LLM_TEMPERATURE` / `LLM_TOP_P` | `140` / `0.3` / `0.9` | Generation settings (used instead of `DialogueRequest.generation_limits`) |
| `LLM_NUM_CTX` | `4096` | Context window |

---

## 6. Verification status

| Requirement | Implementation | Evidence |
|---|---|---|
| TTFT < 800 ms | Mean 45.96 ms, max 217.19 ms over 50 live turns | `benchmarks/sprint2_benchmark_report.csv` (RTX 4050 laptop GPU) |
| Local-only inference | `_validate_local_url` rejects non-local URLs | `engine_runner.py` |
| No unauthorized citations | Stripped in `FactExtractor.extract`; re-checked by `DialogueDraft.validate_against_request` and again at commit | `test_fact_extractor.py`, `tests/api/test_dialogue.py` |
| Hidden-fact leak detection | `check_reply` with `LEAK_WINDOW = 5` words | `reply_checks.py` |
| Prompt-injection fence | `<player_question>` with an escaped closing tag | `prompt_synthesizer.py` |
| Graceful failure | Fallback draft on engine errors or bad output | `test_interrogation_service.py` |
| Unit tests | `test_fact_extractor` (7), `test_latency_profiler` (3), `test_interrogation_service` (3), `test_prompt_assembly` (14, **2 currently failing**: they expect an older prompt layout), `test_benchmark_visualizer` (2) | `python -m pytest -q` |
