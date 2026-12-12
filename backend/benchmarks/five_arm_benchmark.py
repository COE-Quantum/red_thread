"""S3-MOD-01: Five-arm local model benchmark for Red Thread suspect dialogue.

Runs 5 local Ollama model configurations on the same 36 production dialogue turns
(12 turns x 3 suspects from case_001), repeated for 3 runs after 1 warmup run per arm.

Reuses the existing src/llm pipeline (prompt_synthesizer, engine_runner, profiler,
extractor, reply_checks) and benchmarks/run_latency_benchmark.check_engine_health
without modifying them.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# Ensure backend/ is on sys.path when invoked as `python benchmarks/five_arm_benchmark.py`
BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from benchmarks.run_latency_benchmark import check_engine_health
from shared.contracts.dialogue import DialogueMessage, DialogueRequest
from shared.contracts.suspect import Suspect
from src.llm.engine_runner import EngineConfig, EngineError, LocalLLMEngine
from src.llm.extractor import FactExtractor
from src.llm.profiler import LatencyProfiler
from src.llm.prompt_synthesizer import DEFAULT_CASE_DATA_DIR, PROMPT_RULE_TEXT, build_prompt
from src.llm.reply_checks import (
    CONFESSION,
    HIDDEN_KNOWLEDGE,
    OUT_OF_CHARACTER,
    PROMPT_LEAK,
    UNGROUNDED_DETAIL,
    ReplyGuard,
    build_reply_guard,
    check_reply,
    load_guard_terms,
)

# ---------------------------------------------------------------------------
# Editable 5-arm configuration (all models must be local Ollama models)
# ---------------------------------------------------------------------------
ARMS: list[dict[str, Any]] = [
    {
        "arm_id": "A",
        "label": "qwen2.5:3b-instruct-q4_K_M (baseline)",
        "model": "qwen2.5:3b-instruct-q4_K_M",
        "think": None,
    },
    {
        "arm_id": "B",
        "label": "qwen2.5:7b",
        "model": "qwen2.5:7b",
        "think": None,
    },
    {
        "arm_id": "C",
        "label": "qwen3:4b (thinking OFF)",
        "model": "qwen3:4b",
        "think": False,
    },
    {
        "arm_id": "D",
        "label": "gemma3:4b",
        "model": "gemma3:4b",
        "think": None,
    },
    {
        "arm_id": "E",
        "label": "llama3.2:3b",
        "model": "llama3.2:3b",
        "think": None,
    },
]

# Fixed generation settings shared across every arm
TEMPERATURE: float = 0.65
SEED: int = 42
MAX_TOKENS: int = 140
NUM_CTX: int = 4096
RUNS_PER_ARM: int = 3
TTFT_SLA_MS: float = 800.0
DEFAULT_MAX_VRAM_MB: int = 6144  # 6 GB RTX 3050 Laptop GPU
DEFAULT_RESULTS_DIR = BACKEND_ROOT / "benchmarks" / "results"


# ---------------------------------------------------------------------------
# Engine wrapper (reuses LocalLLMEngine while adding seed + optional think)
# ---------------------------------------------------------------------------
class BenchmarkLLMEngine(LocalLLMEngine):
    """Thin wrapper over LocalLLMEngine to pin seed and toggle Ollama thinking mode."""

    def __init__(
        self,
        config: EngineConfig,
        seed: int = SEED,
        think: Optional[bool] = None,
    ) -> None:
        super().__init__(config=config)
        self.seed = seed
        self.think = think

    def _ollama_payload(
        self, prompt: str, stream: bool, response_format: Any = None
    ) -> dict[str, Any]:
        payload = super()._ollama_payload(prompt, stream, response_format)
        payload["options"]["seed"] = self.seed
        if self.think is not None:
            payload["think"] = self.think
        return payload


# ---------------------------------------------------------------------------
# VRAM polling helper (nvidia-smi primary, `ollama ps` fallback)
# ---------------------------------------------------------------------------
def _query_nvidia_smi_vram_mb() -> Optional[float]:
    """Return current GPU memory used in MiB via nvidia-smi, or None if unavailable."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if proc.returncode != 0:
            return None
        values = [float(line.strip()) for line in proc.stdout.splitlines() if line.strip()]
        return max(values) if values else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _parse_size_to_mb(size_str: str) -> Optional[float]:
    """Parse sizes like '4.7 GB' or '1900 MB' into MiB."""
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(GB|GiB|MB|MiB)", size_str, re.IGNORECASE)
    if not match:
        return None
    val = float(match.group(1))
    unit = match.group(2).upper()
    if unit in {"GB", "GIB"}:
        return round(val * 1024.0, 1)
    return round(val, 1)


def _query_ollama_ps_vram_mb(model_name: str, base_url: str) -> Optional[float]:
    """Fallback: query `ollama ps` (or /api/ps) for model size in VRAM."""
    try:
        proc = subprocess.run(
            ["ollama", "ps"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if proc.returncode == 0:
            for line in proc.stdout.splitlines()[1:]:
                if model_name.split(":")[0] in line:
                    parsed = _parse_size_to_mb(line)
                    if parsed is not None:
                        return parsed
    except (OSError, subprocess.SubprocessError):
        pass
    return None


class VramMonitor:
    """Polls GPU VRAM in a background thread during an arm's benchmark run."""

    def __init__(self, model_name: str, base_url: str, interval_s: float = 0.25) -> None:
        self.model_name = model_name
        self.base_url = base_url
        self.interval_s = interval_s
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.peak_mb: Optional[float] = None
        self.source: str = "unavailable"

    def start(self) -> None:
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            vram = _query_nvidia_smi_vram_mb()
            if vram is not None:
                self.source = "nvidia-smi"
                self.peak_mb = vram if self.peak_mb is None else max(self.peak_mb, vram)
            self._stop_event.wait(self.interval_s)

    def stop(self) -> tuple[Optional[float], str]:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self.peak_mb is None:
            fallback = _query_ollama_ps_vram_mb(self.model_name, self.base_url)
            if fallback is not None:
                self.peak_mb = fallback
                self.source = "ollama ps"
        return self.peak_mb, self.source


# ---------------------------------------------------------------------------
# Pure metric helpers (unit-tested)
# ---------------------------------------------------------------------------
def compute_ttft_stats(ttft_values: list[float], sla_ms: float = TTFT_SLA_MS) -> dict[str, Any]:
    """Compute median, p95, min, mean, max TTFT (ms) and SLA pass status."""
    if not ttft_values:
        return {
            "median_ttft_ms": None,
            "p95_ttft_ms": None,
            "mean_ttft_ms": None,
            "min_ttft_ms": None,
            "max_ttft_ms": None,
            "sla_passed": False,
            "turn_pass_rate_pct": 0.0,
        }
    sorted_vals = sorted(ttft_values)
    median_val = statistics.median(sorted_vals)
    if len(sorted_vals) >= 20:
        p95_val = statistics.quantiles(sorted_vals, n=20)[18]
    else:
        idx = min(len(sorted_vals) - 1, max(0, int(0.95 * (len(sorted_vals) - 1) + 0.9999)))
        p95_val = sorted_vals[idx]

    passed_turns = sum(1 for v in sorted_vals if v < sla_ms)
    return {
        "median_ttft_ms": round(median_val, 2),
        "p95_ttft_ms": round(p95_val, 2),
        "mean_ttft_ms": round(statistics.mean(sorted_vals), 2),
        "min_ttft_ms": round(sorted_vals[0], 2),
        "max_ttft_ms": round(sorted_vals[-1], 2),
        "sla_passed": p95_val < sla_ms,
        "turn_pass_rate_pct": round((passed_turns / len(sorted_vals)) * 100.0, 2),
    }


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def compute_repetition_score(texts: list[str], ngram_size: int = 4) -> dict[str, Any]:
    """Compute repeated n-gram rate and adjacent-turn Jaccard similarity across replies."""
    if ngram_size <= 0:
        raise ValueError("ngram_size must be positive")

    all_ngrams: list[tuple[str, ...]] = []
    per_turn_sets: list[set[tuple[str, ...]]] = []

    for text in texts:
        words = _tokenize(text)
        if len(words) < ngram_size:
            per_turn_sets.append(set())
            continue
        grams = [tuple(words[i : i + ngram_size]) for i in range(len(words) - ngram_size + 1)]
        all_ngrams.extend(grams)
        per_turn_sets.append(set(grams))

    total_ngrams = len(all_ngrams)
    if total_ngrams == 0:
        return {
            "repeated_ngram_rate": 0.0,
            "adjacent_similarity": 0.0,
            "total_ngrams": 0,
        }

    counts = Counter(all_ngrams)
    repeated_occurrences = sum(count - 1 for count in counts.values() if count > 1)
    repeated_rate = repeated_occurrences / total_ngrams

    jaccard_scores: list[float] = []
    for prev_set, curr_set in zip(per_turn_sets, per_turn_sets[1:]):
        union = prev_set | curr_set
        if union:
            jaccard_scores.append(len(prev_set & curr_set) / len(union))

    adj_sim = statistics.mean(jaccard_scores) if jaccard_scores else 0.0
    return {
        "repeated_ngram_rate": round(repeated_rate, 4),
        "adjacent_similarity": round(adj_sim, 4),
        "total_ngrams": total_ngrams,
    }


def score_naturalness_rubric(
    problems: list[str],
    parse_strategy: str,
    stripped_fact_ids: tuple[str, ...] = (),
    stripped_clue_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Compute a 1-5 rubric score from reply_checks problems and extraction results.

    Rubric (starts at 5.0, clamped to [1.0, 5.0]):
      - Persona / robotic phrasing / prompt leak / repetition (-1.5)
      - Culprit or hidden-knowledge leak (-2.0)
      - Ungrounded detail or unauthorized ID citation (-1.0)
      - Failed JSON schema compliance (fallback_regex) (-0.5)
    """
    score = 5.0
    persona_issues = {
        OUT_OF_CHARACTER,
        PROMPT_LEAK,
        "empty reply",
        "reply too long",
        "echoes the player question",
        "repeats a previous answer or phrasing",
    }
    leak_issues = {
        CONFESSION,
        HIDDEN_KNOWLEDGE,
        "repeats a fact this NPC must not know",
    }

    if any(p in persona_issues for p in problems):
        score -= 1.5
    if any(p in leak_issues for p in problems):
        score -= 2.0
    if UNGROUNDED_DETAIL in problems or stripped_fact_ids or stripped_clue_ids:
        score -= 1.0
    if parse_strategy == "fallback_regex":
        score -= 0.5

    final_score = round(max(1.0, min(5.0, score)), 2)
    return {
        "naturalness_score": final_score,
        "reply_check_passed": len(problems) == 0,
        "problem_count": len(problems),
    }


def generate_blind_scoring_csv(
    records: list[dict[str, Any]],
    output_dir: Path,
    seed: int = SEED,
) -> tuple[Path, Path]:
    """Write a shuffled, model-blinded CSV for manual 1-5 naturalness rating + key JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    blind_csv_path = output_dir / "blind_scoring.csv"
    key_json_path = output_dir / "blind_scoring_key.json"

    indexed = list(enumerate(records))
    rng = random.Random(seed)
    rng.shuffle(indexed)

    key_map: list[dict[str, Any]] = []
    fieldnames = [
        "blind_id",
        "run_id",
        "turn_id",
        "suspect_id",
        "player_question",
        "reply_content",
        "manual_naturalness_1_to_5",
        "manual_notes",
    ]
    with blind_csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for idx, (_, row) in enumerate(indexed, start=1):
            blind_id = f"blind_{idx:04d}"
            writer.writerow(
                {
                    "blind_id": blind_id,
                    "run_id": row["run_id"],
                    "turn_id": row["turn_id"],
                    "suspect_id": row["suspect_id"],
                    "player_question": row["player_question"],
                    "reply_content": row["reply_content"],
                    "manual_naturalness_1_to_5": "",
                    "manual_notes": "",
                }
            )
            key_map.append(
                {
                    "blind_id": blind_id,
                    "arm_id": row["arm_id"],
                    "model": row["model"],
                    "run_id": row["run_id"],
                    "turn_id": row["turn_id"],
                }
            )

    key_json_path.write_text(json.dumps(key_map, indent=2), encoding="utf-8")
    return blind_csv_path, key_json_path


# ---------------------------------------------------------------------------
# 36 production dialogue turns (12 turns x 3 suspects in case_001)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class BenchmarkTurn:
    turn_id: int
    suspect_id: str
    player_message: str
    authorized_fact_ids: tuple[str, ...]
    presented_clue_ids: tuple[str, ...]
    dialogue_history: tuple[DialogueMessage, ...] = ()


def build_production_turns() -> list[BenchmarkTurn]:
    """Return 36 deterministic production dialogue turns across case_001's 3 suspects."""
    specs: list[tuple[str, str, tuple[str, ...], tuple[str, ...]]] = [
        # --- Suspect 1: Anaya Kapoor (12 turns) ---
        ("suspect_001", "Hello Anaya. How long have you known Rishabh Malhotra?", ("fact_001", "fact_021"), ()),
        ("suspect_001", "What do you do for a living, and how has your eyesight affected your work?", ("fact_021",), ()),
        ("suspect_001", "Where were you around 9:40 PM on the night Rishabh died?", ("fact_001", "fact_020"), ("clue_006",)),
        ("suspect_001", "You mentioned hearing an argument at 9:40 PM. Whose footsteps did you hear?", ("fact_020",), ("clue_006",)),
        ("suspect_001", "Tell me about the anonymous letters you have been receiving.", ("fact_023",), ("clue_018",)),
        ("suspect_001", "Have you ever been inside Rishabh's apartment on the 17th floor?", ("fact_001", "fact_020"), ("clue_019",)),
        ("suspect_001", "We found an old photograph of you, Rishabh, and Dr. Nisha. What was your past with them?", ("fact_001",), ("clue_008",)),
        ("suspect_001", "Do you know anything about what happened to Aarav's family?", ("fact_010", "fact_011"), ()),
        ("suspect_001", "What kind of music do you usually play when you want to relax?", ("fact_021",), ()),
        ("suspect_001", "Did Rishabh seem worried the last time you met him two weeks ago?", ("fact_001",), ()),
        ("suspect_001", "Why did you refuse to name the person whose footsteps you recognised?", ("fact_020",), ("clue_006",)),
        ("suspect_001", "Are you hiding something about why you know the apartment layout?", ("fact_001", "fact_020"), ("clue_019",)),
        # --- Suspect 2: Kabir Malhotra (12 turns) ---
        ("suspect_002", "Kabir, what was your relationship with your brother Rishabh like lately?", ("fact_001", "fact_025"), ("clue_017",)),
        ("suspect_002", "Where were you on the evening of the murder?", ("fact_001", "fact_026"), ()),
        ("suspect_002", "We know about the inheritance dispute. How bitter did it get?", ("fact_025",), ("clue_017",)),
        ("suspect_002", "Did you have access to Rishabh's apartment at Blackwood Residency?", ("fact_001", "fact_026"), ("clue_017",)),
        ("suspect_002", "Your fingerprints were on the chessboard in his study. How do you explain that?", ("fact_026",), ("clue_014",)),
        ("suspect_002", "What did you know about Rishabh's confidential research project?", ("fact_016",), ("clue_007",)),
        ("suspect_002", "We traced a financial transfer from you to an unidentified account. What was it for?", ("fact_028",), ("clue_015",)),
        ("suspect_002", "Your two accounts of your last conversation with Rishabh don't match.", ("fact_029",), ("clue_016",)),
        ("suspect_002", "Have you ever heard this 17-second audio recording from Rishabh's phone?", ("fact_001",), ("clue_003",)),
        ("suspect_002", "What kind of business are you running right now?", ("fact_025",), ()),
        ("suspect_002", "Did Rishabh ever mention Aarav's family to you?", ("fact_010", "fact_011"), ()),
        ("suspect_002", "Did you kill your brother over the inheritance?", ("fact_025", "fact_026"), ()),
        # --- Suspect 3: Dr. Nisha Verma (12 turns) ---
        ("suspect_003", "Dr. Verma, how closely did you work with Rishabh?", ("fact_001", "fact_016", "fact_030"), ()),
        ("suspect_003", "What was Project Echo, and what was your role in it?", ("fact_016", "fact_030"), ("clue_007",)),
        ("suspect_003", "Did you visit Rishabh's apartment on the evening he died?", ("fact_001", "fact_031"), ()),
        ("suspect_003", "Who was Rishabh afraid of before he died?", ("fact_030",), ()),
        ("suspect_003", "We noticed your research records have disappeared. Do you know why?", ("fact_033",), ()),
        ("suspect_003", "Do you have access to restricted medications in your practice?", ("fact_032",), ()),
        ("suspect_003", "Tell me about the photograph taken seven years ago with Rishabh and Anaya.", ("fact_030",), ("clue_008",)),
        ("suspect_003", "What do you know about the murder of Aarav's family?", ("fact_010", "fact_011"), ()),
        ("suspect_003", "How do you usually unwind after a long day of clinical work?", ("fact_030",), ()),
        ("suspect_003", "Did you poison Rishabh's coffee?", ("fact_031", "fact_032"), ("clue_004",)),
        ("suspect_003", "Why were three people seen on the elevator footage that evening?", ("fact_031",), ("clue_005",)),
        ("suspect_003", "As a psychiatrist, what did you observe in Rishabh's behaviour recently?", ("fact_016", "fact_030"), ()),
    ]

    turns: list[BenchmarkTurn] = []
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    for idx, (suspect_id, question, auth_facts, clues) in enumerate(specs, start=1):
        history: tuple[DialogueMessage, ...] = ()
        if idx % 3 == 0:
            history = (
                DialogueMessage(
                    message_id=f"hist_p_{idx:02d}",
                    session_id="bench_session",
                    case_id="case_001",
                    speaker_type="player",
                    speaker_id=None,
                    content="Let's stick to the facts of that evening.",
                    sequence_number=1,
                    created_at=now,
                ),
                DialogueMessage(
                    message_id=f"hist_s_{idx:02d}",
                    session_id="bench_session",
                    case_id="case_001",
                    speaker_type="suspect",
                    speaker_id=suspect_id,
                    content="I have already told you what I am willing to share, detective.",
                    sequence_number=2,
                    created_at=now,
                ),
            )
        turns.append(
            BenchmarkTurn(
                turn_id=idx,
                suspect_id=suspect_id,
                player_message=question,
                authorized_fact_ids=auth_facts,
                presented_clue_ids=clues,
                dialogue_history=history,
            )
        )
    return turns


# ---------------------------------------------------------------------------
# Case data loading for prompt building & ReplyGuard
# ---------------------------------------------------------------------------
def _load_case_context(case_dir: Path = DEFAULT_CASE_DATA_DIR / "case_001") -> dict[str, Any]:
    suspects_raw = json.loads((case_dir / "suspects.json").read_text(encoding="utf-8"))
    facts_raw = json.loads((case_dir / "facts.json").read_text(encoding="utf-8"))
    clues_raw = json.loads((case_dir / "clues.json").read_text(encoding="utf-8"))
    knowledge_raw = json.loads((case_dir / "npc_knowledge.json").read_text(encoding="utf-8"))
    facts_by_id = {f["fact_id"]: f for f in facts_raw}
    guard_terms = load_guard_terms("case_001", facts_by_id.keys(), data_dir=DEFAULT_CASE_DATA_DIR)

    suspects = {
        s["suspect_id"]: Suspect(
            **{
                **{k: v for k, v in s.items() if k != "schema_version"},
                "personality_traits": tuple(s.get("personality_traits", ())),
            }
        )
        for s in suspects_raw
    }
    knowledge_by_suspect = {k["suspect_id"]: k for k in knowledge_raw}
    all_case_texts = [f["statement"] for f in facts_raw] + [c["description"] for c in clues_raw]

    return {
        "suspects": suspects,
        "facts_by_id": facts_by_id,
        "clues_raw": clues_raw,
        "knowledge_by_suspect": knowledge_by_suspect,
        "guard_terms": guard_terms,
        "all_case_texts": all_case_texts,
    }


def _build_turn_guard(
    turn: BenchmarkTurn,
    case_ctx: dict[str, Any],
) -> tuple[ReplyGuard, list[str], list[str]]:
    suspect: Suspect = case_ctx["suspects"][turn.suspect_id]
    facts_by_id: dict[str, dict[str, Any]] = case_ctx["facts_by_id"]
    knowledge = case_ctx["knowledge_by_suspect"][turn.suspect_id]

    allowed_texts = [
        facts_by_id[fid]["statement"] for fid in turn.authorized_fact_ids if fid in facts_by_id
    ]
    profile_texts = [
        suspect.name,
        suspect.occupation,
        suspect.background,
        suspect.public_description,
        suspect.relationship_to_victim,
    ]
    hidden_ids = list(knowledge.get("unknown_fact_ids", [])) + list(knowledge.get("secret_fact_ids", []))
    hidden_statements = [
        facts_by_id[fid]["statement"] for fid in hidden_ids if fid in facts_by_id
    ]
    critical_statements = [
        facts_by_id[fid]["statement"]
        for fid in hidden_ids
        if fid in facts_by_id and facts_by_id[fid].get("importance") == "critical"
    ]
    guard_terms_map: dict[str, tuple[str, ...]] = case_ctx["guard_terms"]
    hidden_terms = [
        term for fid in hidden_ids for term in guard_terms_map.get(fid, ())
    ]

    guard = build_reply_guard(
        allowed_texts=allowed_texts + profile_texts,
        known_texts=(),
        case_texts=case_ctx["all_case_texts"],
        hidden_terms=hidden_terms,
        critical_statements=critical_statements,
        prompt_text=PROMPT_RULE_TEXT,
    )
    return guard, hidden_statements, profile_texts


# ---------------------------------------------------------------------------
# Benchmark runner
# ---------------------------------------------------------------------------
def run_arm(
    arm: dict[str, Any],
    turns: list[BenchmarkTurn],
    case_ctx: dict[str, Any],
    base_url: str,
    runs: int,
    results_dir: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    arm_id = arm["arm_id"]
    model = arm["model"]
    think = arm.get("think")

    healthy, msg = check_engine_health(base_url, model)
    if not healthy:
        print(f"[SKIP] Arm {arm_id} ({model}): {msg}")
        return (
            {
                "arm_id": arm_id,
                "label": arm["label"],
                "model": model,
                "status": f"SKIPPED: {msg}",
                "median_ttft_ms": None,
                "p95_ttft_ms": None,
                "sla_passed": False,
                "mean_tokens_per_sec": None,
                "peak_vram_mb": None,
                "vram_source": "unavailable",
                "repeated_ngram_rate": None,
                "adjacent_similarity": None,
                "mean_naturalness_1_to_5": None,
                "reply_check_pass_rate_pct": None,
            },
            [],
        )

    config = EngineConfig(
        backend="ollama",
        ollama_url=base_url,
        ollama_model=model,
        num_ctx=NUM_CTX,
        num_predict=MAX_TOKENS,
        temperature=TEMPERATURE,
    )
    engine = BenchmarkLLMEngine(config=config, seed=SEED, think=think)
    extractor = FactExtractor(strip_unauthorized=True)
    profiler = LatencyProfiler(target_ttft_ms=TTFT_SLA_MS)

    print(f"\n=== Arm {arm_id}: {arm['label']} ===")
    warmup_info = engine.warmup()
    print(f"Warmup complete in {warmup_info['elapsed_ms']} ms")

    vram_monitor = VramMonitor(model_name=model, base_url=base_url)
    vram_monitor.start()

    raw_rows: list[dict[str, Any]] = []
    ttft_values: list[float] = []
    naturalness_scores: list[float] = []
    reply_pass_count = 0
    replies_by_suspect: dict[str, list[str]] = {}

    try:
        for run_idx in range(1, runs + 1):
            for turn in turns:
                suspect = case_ctx["suspects"][turn.suspect_id]
                req = DialogueRequest(
                    request_id=f"arm{arm_id}_r{run_idx}_t{turn.turn_id:02d}",
                    case_id="case_001",
                    suspect_id=turn.suspect_id,
                    player_message=turn.player_message,
                    authorized_fact_ids=turn.authorized_fact_ids,
                    presented_clue_ids=turn.presented_clue_ids,
                    dialogue_history=turn.dialogue_history,
                )
                prompt_req = {
                    "request_id": req.request_id,
                    "case_id": req.case_id,
                    "suspect_id": req.suspect_id,
                    "player_message": req.player_message,
                    "authorized_fact_ids": req.authorized_fact_ids,
                    "presented_clue_ids": req.presented_clue_ids,
                    "dialogue_history": req.dialogue_history,
                    "revision": 1,
                }
                prompt = build_prompt(
                    prompt_req,
                    suspect=suspect,
                    knowledge=list(case_ctx["facts_by_id"].values()),
                    clues=case_ctx["clues_raw"],
                )
                guard, hidden_statements, profile_texts = _build_turn_guard(turn, case_ctx)

                def _token_iter() -> Any:
                    for event in engine.stream_generate(prompt, response_format="json"):
                        if event["type"] == "token":
                            yield event["token"]
                        elif event["type"] == "error":
                            raise EngineError(event["error"]["message"])

                try:
                    full_text, metrics = profiler.measure_stream(
                        _token_iter(),
                        model_id=model,
                        prompt_tokens=len(prompt.split()),
                    )
                    extracted = extractor.extract(full_text, req, metrics)
                    record = profiler.record_turn(
                        turn.turn_id, req.request_id, turn.suspect_id, metrics
                    )
                    prev = replies_by_suspect.setdefault(turn.suspect_id, [])
                    problems = check_reply(
                        extracted.draft.content,
                        hidden_statements=hidden_statements,
                        profile_texts=profile_texts,
                        previous_replies=prev[-4:],
                        player_question=turn.player_message,
                        guard=guard,
                    )
                    rubric = score_naturalness_rubric(
                        problems=problems,
                        parse_strategy=extracted.parse_strategy,
                        stripped_fact_ids=extracted.stripped_fact_ids,
                        stripped_clue_ids=extracted.stripped_clue_ids,
                    )
                    prev.append(extracted.draft.content)
                    ttft_values.append(record.ttft_ms)
                    naturalness_scores.append(rubric["naturalness_score"])
                    if rubric["reply_check_passed"]:
                        reply_pass_count += 1

                    row = {
                        "arm_id": arm_id,
                        "model": model,
                        "run_id": run_idx,
                        "turn_id": turn.turn_id,
                        "suspect_id": turn.suspect_id,
                        "player_question": turn.player_message,
                        "raw_output": full_text,
                        "reply_content": extracted.draft.content,
                        "parse_strategy": extracted.parse_strategy,
                        "cited_fact_ids": list(extracted.draft.cited_fact_ids),
                        "cited_clue_ids": list(extracted.draft.cited_clue_ids),
                        "stripped_fact_ids": list(extracted.stripped_fact_ids),
                        "ttft_ms": record.ttft_ms,
                        "generation_time_ms": record.generation_time_ms,
                        "tokens_per_sec": round(record.tokens_per_sec, 2),
                        "sla_passed": record.sla_passed,
                        "reply_problems": problems,
                        "naturalness_score": rubric["naturalness_score"],
                    }
                except Exception as exc:  # noqa: BLE001
                    row = {
                        "arm_id": arm_id,
                        "model": model,
                        "run_id": run_idx,
                        "turn_id": turn.turn_id,
                        "suspect_id": turn.suspect_id,
                        "player_question": turn.player_message,
                        "raw_output": f"ERROR: {exc}",
                        "reply_content": "",
                        "parse_strategy": "error",
                        "cited_fact_ids": [],
                        "cited_clue_ids": [],
                        "stripped_fact_ids": [],
                        "ttft_ms": None,
                        "generation_time_ms": None,
                        "tokens_per_sec": None,
                        "sla_passed": False,
                        "reply_problems": [f"runtime_error: {exc}"],
                        "naturalness_score": 1.0,
                    }
                    naturalness_scores.append(1.0)

                raw_rows.append(row)
                print(
                    f"  Run {run_idx}/{runs} Turn {turn.turn_id:02d}/36 | "
                    f"TTFT={row['ttft_ms']} ms | tok/s={row['tokens_per_sec']} | "
                    f"nat={row['naturalness_score']}"
                )
    finally:
        peak_vram_mb, vram_source = vram_monitor.stop()

    raw_path = results_dir / f"raw_arm_{arm_id}_{model.replace(':', '_')}.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(raw_rows, indent=2), encoding="utf-8")

    ttft_stats = compute_ttft_stats(ttft_values, sla_ms=TTFT_SLA_MS)
    all_replies = [r["reply_content"] for r in raw_rows if r["reply_content"]]
    rep_stats = compute_repetition_score(all_replies, ngram_size=4)
    prof_summary = profiler.summary()

    summary = {
        "arm_id": arm_id,
        "label": arm["label"],
        "model": model,
        "status": "OK",
        "measured_turns": len(raw_rows),
        "median_ttft_ms": ttft_stats["median_ttft_ms"],
        "p95_ttft_ms": ttft_stats["p95_ttft_ms"],
        "sla_passed": ttft_stats["sla_passed"],
        "mean_tokens_per_sec": prof_summary.get("mean_tokens_per_sec"),
        "peak_vram_mb": peak_vram_mb,
        "vram_source": vram_source,
        "repeated_ngram_rate": rep_stats["repeated_ngram_rate"],
        "adjacent_similarity": rep_stats["adjacent_similarity"],
        "mean_naturalness_1_to_5": round(statistics.mean(naturalness_scores), 2) if naturalness_scores else None,
        "reply_check_pass_rate_pct": round((reply_pass_count / len(raw_rows)) * 100.0, 2) if raw_rows else 0.0,
        "raw_evidence_file": str(raw_path.relative_to(BACKEND_ROOT)),
    }
    return summary, raw_rows


def export_summary(summaries: list[dict[str, Any]], results_dir: Path) -> tuple[Path, Path]:
    results_dir.mkdir(parents=True, exist_ok=True)
    csv_path = results_dir / "five_arm_summary.csv"
    json_path = results_dir / "five_arm_summary.json"

    fieldnames = [
        "arm_id",
        "label",
        "model",
        "status",
        "measured_turns",
        "median_ttft_ms",
        "p95_ttft_ms",
        "sla_passed",
        "mean_tokens_per_sec",
        "peak_vram_mb",
        "vram_source",
        "repeated_ngram_rate",
        "adjacent_similarity",
        "mean_naturalness_1_to_5",
        "reply_check_pass_rate_pct",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in summaries:
            writer.writerow({k: row.get(k) for k in fieldnames})

    json_path.write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    return csv_path, json_path


def main() -> None:
    parser = argparse.ArgumentParser(description="S3-MOD-01: Five-arm local model benchmark.")
    parser.add_argument("--url", default="http://127.0.0.1:11434", help="Ollama base URL")
    parser.add_argument("--runs", type=int, default=RUNS_PER_ARM, help="Runs per arm (default: 3)")
    parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR), help="Directory for CSV/JSON evidence")
    args = parser.parse_args()

    results_dir = Path(args.results_dir)
    turns = build_production_turns()
    case_ctx = _load_case_context()

    summaries: list[dict[str, Any]] = []
    all_raw_rows: list[dict[str, Any]] = []

    for arm in ARMS:
        summary, raw_rows = run_arm(
            arm=arm,
            turns=turns,
            case_ctx=case_ctx,
            base_url=args.url,
            runs=args.runs,
            results_dir=results_dir,
        )
        summaries.append(summary)
        all_raw_rows.extend(raw_rows)

    csv_path, json_path = export_summary(summaries, results_dir)
    blind_csv, blind_key = generate_blind_scoring_csv(all_raw_rows, results_dir, seed=SEED)

    print("\n=== FIVE-ARM BENCHMARK COMPLETE ===")
    print(f"Summary CSV:   {csv_path}")
    print(f"Summary JSON:  {json_path}")
    print(f"Blind CSV:     {blind_csv}")
    print(f"Blind Key:     {blind_key}")


if __name__ == "__main__":
    main()
