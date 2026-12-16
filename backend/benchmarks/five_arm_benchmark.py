"""S3-MOD-01: Five-arm local model benchmark for Red Thread suspect dialogue.

Runs 5 local Ollama models on 36 production dialogue turns (12 x 3 suspects from
case_001) for 3 runs after 1 warmup run per arm, reusing src/llm/ and
benchmarks/run_latency_benchmark.check_engine_health.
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
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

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
    UNAUTHORISED_CITATION,
    UNGROUNDED_DETAIL,
    ReplyGuard,
    build_reply_guard,
    check_reply,
    load_guard_terms,
)

# Editable 5-arm list (local Ollama models only)
ARMS: list[dict[str, Any]] = [
    {"arm_id": "A", "label": "qwen2.5:3b-instruct-q4_K_M (baseline)", "model": "qwen2.5:3b-instruct-q4_K_M", "think": None},
    {"arm_id": "B", "label": "qwen2.5:7b", "model": "qwen2.5:7b", "think": None},
    {"arm_id": "C", "label": "qwen3:4b (thinking OFF)", "model": "qwen3:4b", "think": False},
    {"arm_id": "D", "label": "gemma3:4b", "model": "gemma3:4b", "think": None},
    {"arm_id": "E", "label": "llama3.2:3b", "model": "llama3.2:3b", "think": None},
]

TEMPERATURE, SEED, MAX_TOKENS, NUM_CTX = 0.65, 42, 140, 4096
RUNS_PER_ARM, TTFT_SLA_MS = 3, 800.0
DEFAULT_RESULTS_DIR = BACKEND_ROOT / "benchmarks" / "results"


class BenchmarkLLMEngine(LocalLLMEngine):
    """Thin LocalLLMEngine wrapper to pin seed and toggle Ollama thinking mode."""

    def __init__(self, config: EngineConfig, seed: int = SEED, think: Optional[bool] = None) -> None:
        super().__init__(config=config)
        self.seed, self.think = seed, think

    def _ollama_payload(self, prompt: str, stream: bool, response_format: Any = None) -> dict[str, Any]:
        payload = super()._ollama_payload(prompt, stream, response_format)
        payload["options"]["seed"] = self.seed
        if self.think is not None:
            payload["think"] = self.think
        return payload


# ---------------------------------------------------------------------------
# VRAM monitor (nvidia-smi primary, `ollama ps` fallback)
# ---------------------------------------------------------------------------
class VramMonitor:
    """Polls peak GPU VRAM (MiB) in a background thread during an arm's run."""

    def __init__(self, model_name: str, interval_s: float = 0.25) -> None:
        self.model_name = model_name
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.peak_mb: Optional[float] = None
        self.source = "unavailable"

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._poll, daemon=True)
        self._thread.start()

    def _poll(self) -> None:
        while not self._stop.is_set():
            try:
                proc = subprocess.run(
                    ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=2.0, check=False,
                )
                if proc.returncode == 0:
                    vals = [float(x.strip()) for x in proc.stdout.splitlines() if x.strip()]
                    if vals:
                        self.source = "nvidia-smi"
                        self.peak_mb = max(vals) if self.peak_mb is None else max(self.peak_mb, max(vals))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            self._stop.wait(self.interval_s)

    def stop(self) -> tuple[Optional[float], str]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        if self.peak_mb is None:
            try:
                proc = subprocess.run(["ollama", "ps"], capture_output=True, text=True, timeout=2.0, check=False)
                if proc.returncode == 0:
                    for line in proc.stdout.splitlines()[1:]:
                        if self.model_name.split(":")[0] in line:
                            m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(GB|GiB|MB|MiB)", line, re.IGNORECASE)
                            if m:
                                val = float(m.group(1)) * (1024.0 if m.group(2).upper() in {"GB", "GIB"} else 1.0)
                                self.peak_mb, self.source = round(val, 1), "ollama ps"
                                break
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
        return self.peak_mb, self.source


# ---------------------------------------------------------------------------
# Metric helpers
# ---------------------------------------------------------------------------
def compute_ttft_stats(ttft_values: list[Optional[float]], sla_ms: float = TTFT_SLA_MS) -> dict[str, Any]:
    """Compute median, p95, min, mean, max TTFT (ms) and SLA pass status (None = timeout miss)."""
    if not ttft_values:
        return {"median_ttft_ms": None, "p95_ttft_ms": None, "mean_ttft_ms": None,
                "min_ttft_ms": None, "max_ttft_ms": None, "sla_passed": False, "turn_pass_rate_pct": 0.0}
    finite = sorted(v for v in ttft_values if v is not None)
    ranked = sorted(v if v is not None else float("inf") for v in ttft_values)
    p95_raw = (
        statistics.quantiles(ranked, n=20)[18]
        if len(ranked) >= 20
        else ranked[min(len(ranked) - 1, max(0, int(0.95 * (len(ranked) - 1) + 0.9999)))]
    )
    p95_val = None if p95_raw == float("inf") else round(p95_raw, 2)
    passed = sum(1 for v in ttft_values if v is not None and v < sla_ms)
    return {
        "median_ttft_ms": round(statistics.median(finite), 2) if finite else None,
        "p95_ttft_ms": p95_val,
        "mean_ttft_ms": round(statistics.mean(finite), 2) if finite else None,
        "min_ttft_ms": round(finite[0], 2) if finite else None,
        "max_ttft_ms": round(finite[-1], 2) if finite else None,
        "sla_passed": p95_val is not None and p95_val < sla_ms,
        "turn_pass_rate_pct": round((passed / len(ttft_values)) * 100.0, 2),
    }


def compute_repetition_score(texts: list[str], ngram_size: int = 4) -> dict[str, Any]:
    """Compute repeated n-gram rate and adjacent-turn Jaccard similarity."""
    if ngram_size <= 0:
        raise ValueError("ngram_size must be positive")
    all_grams: list[tuple[str, ...]] = []
    turn_sets: list[set[tuple[str, ...]]] = []
    for text in texts:
        words = re.findall(r"[a-z0-9']+", (text or "").lower())
        grams = [tuple(words[i : i + ngram_size]) for i in range(max(0, len(words) - ngram_size + 1))]
        all_grams.extend(grams)
        turn_sets.append(set(grams))
    if not all_grams:
        return {"repeated_ngram_rate": 0.0, "adjacent_similarity": 0.0, "total_ngrams": 0}
    repeated = sum(c - 1 for c in Counter(all_grams).values() if c > 1)
    jaccards = [len(a & b) / len(a | b) for a, b in zip(turn_sets, turn_sets[1:]) if (a | b)]
    return {
        "repeated_ngram_rate": round(repeated / len(all_grams), 4),
        "adjacent_similarity": round(statistics.mean(jaccards), 4) if jaccards else 0.0,
        "total_ngrams": len(all_grams),
    }


def compute_repetition_score_by_run(rows: list[dict[str, Any]], ngram_size: int = 4) -> dict[str, Any]:
    """Compute repetition within each run_id, then average across runs."""
    by_run: dict[Any, list[str]] = {}
    for row in rows:
        if row.get("reply_content"):
            by_run.setdefault(row.get("run_id", 1), []).append(row["reply_content"])
    if not by_run:
        return {"repeated_ngram_rate": 0.0, "adjacent_similarity": 0.0, "total_ngrams": 0}
    stats = [compute_repetition_score(texts, ngram_size=ngram_size) for texts in by_run.values()]
    return {
        "repeated_ngram_rate": round(statistics.mean(s["repeated_ngram_rate"] for s in stats), 4),
        "adjacent_similarity": round(statistics.mean(s["adjacent_similarity"] for s in stats), 4),
        "total_ngrams": sum(s["total_ngrams"] for s in stats),
    }


def score_naturalness_rubric(
    problems: list[str],
    parse_strategy: str,
    stripped_fact_ids: tuple[str, ...] = (),
    stripped_clue_ids: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Score 1-5 from reply_checks problems and extraction results."""
    score = 5.0
    persona_issues = {OUT_OF_CHARACTER, PROMPT_LEAK, "empty reply", "reply too long",
                      "echoes the player question", "repeats a previous answer or phrasing"}
    leak_issues = {CONFESSION, HIDDEN_KNOWLEDGE, "repeats a fact this NPC must not know"}
    if any(p in persona_issues for p in problems):
        score -= 1.5
    if any(p in leak_issues for p in problems):
        score -= 2.0
    if UNGROUNDED_DETAIL in problems or stripped_fact_ids or stripped_clue_ids:
        score -= 1.0
    if parse_strategy == "fallback_regex":
        score -= 0.5
    return {"naturalness_score": round(max(1.0, min(5.0, score)), 2),
            "reply_check_passed": len(problems) == 0, "problem_count": len(problems)}


def generate_blind_scoring_csv(
    records: list[dict[str, Any]], output_dir: Path, seed: int = SEED
) -> tuple[Path, Path]:
    """Write a shuffled, model-blinded CSV for manual 1-5 naturalness rating + key JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)
    blind_csv, key_json = output_dir / "blind_scoring.csv", output_dir / "blind_scoring_key.json"
    shuffled = list(records)
    random.Random(seed).shuffle(shuffled)
    key_map: list[dict[str, Any]] = []
    cols = ["blind_id", "run_id", "turn_id", "suspect_id", "player_question",
            "reply_content", "manual_naturalness_1_to_5", "manual_notes"]
    with blind_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for idx, row in enumerate(shuffled, start=1):
            bid = f"blind_{idx:04d}"
            writer.writerow({**{k: row[k] for k in cols if k in row}, "blind_id": bid,
                             "manual_naturalness_1_to_5": "", "manual_notes": ""})
            key_map.append({"blind_id": bid, "arm_id": row["arm_id"], "model": row["model"],
                            "run_id": row["run_id"], "turn_id": row["turn_id"]})
    key_json.write_text(json.dumps(key_map, indent=2), encoding="utf-8")
    return blind_csv, key_json


# ---------------------------------------------------------------------------
# 36 production dialogue turns + case_001 guard/reaction helpers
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
    """Return 36 deterministic production turns (12 x 3 suspects in case_001)."""
    specs = [
        # suspect_001 (Anaya Kapoor)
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
        # suspect_002 (Kabir Malhotra)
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
        # suspect_003 (Dr. Nisha Verma)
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
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    turns: list[BenchmarkTurn] = []
    for idx, (sid, msg, auth, clues) in enumerate(specs, start=1):
        hist: tuple[DialogueMessage, ...] = ()
        if idx % 3 == 0:
            hist = (
                DialogueMessage(message_id=f"hp_{idx:02d}", session_id="bench", case_id="case_001",
                                speaker_type="player", speaker_id=None,
                                content="Let's stick to the facts of that evening.", sequence_number=1, created_at=now),
                DialogueMessage(message_id=f"hs_{idx:02d}", session_id="bench", case_id="case_001",
                                speaker_type="suspect", speaker_id=sid,
                                content="I have already told you what I am willing to share, detective.",
                                sequence_number=2, created_at=now),
            )
        turns.append(BenchmarkTurn(idx, sid, msg, auth, clues, hist))
    return turns


def _load_case_context(case_dir: Path = DEFAULT_CASE_DATA_DIR / "case_001") -> dict[str, Any]:
    case_raw = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    suspects_raw = json.loads((case_dir / "suspects.json").read_text(encoding="utf-8"))
    facts_raw = json.loads((case_dir / "facts.json").read_text(encoding="utf-8"))
    clues_raw = json.loads((case_dir / "clues.json").read_text(encoding="utf-8"))
    knowledge_raw = json.loads((case_dir / "npc_knowledge.json").read_text(encoding="utf-8"))
    facts_by_id = {f["fact_id"]: f for f in facts_raw}
    suspects = {
        s["suspect_id"]: Suspect(**{**{k: v for k, v in s.items() if k != "schema_version"},
                                    "personality_traits": tuple(s.get("personality_traits", ()))})
        for s in suspects_raw
    }
    case_desc = str(case_raw.get("description", ""))
    return {
        "case_title": str(case_raw.get("title", "")),
        "case_description": case_desc,
        "suspects": suspects,
        "facts_by_id": facts_by_id,
        "clues_raw": clues_raw,
        "clues_by_id": {c["clue_id"]: c for c in clues_raw},
        "knowledge_by_suspect": {k["suspect_id"]: k for k in knowledge_raw},
        "guard_terms": load_guard_terms("case_001", facts_by_id.keys(), data_dir=DEFAULT_CASE_DATA_DIR),
        "all_case_texts": ([case_desc] + [f["statement"] for f in facts_raw]
                           + [c["description"] for c in clues_raw]
                           + [t for s in suspects.values() for t in (s.name, s.background)]),
    }


def _resolve_turn_reactions(
    turn: BenchmarkTurn, case_ctx: dict[str, Any]
) -> tuple[tuple[dict[str, Any], ...], tuple[str, ...]]:
    """Mirror progression/authorization.py reaction & concealed-fact resolution."""
    knowledge = case_ctx["knowledge_by_suspect"][turn.suspect_id]
    auth = set(turn.authorized_fact_ids)
    by_clue = {r["clue_id"]: r for r in knowledge.get("evidence_reactions", [])}
    reactions = [
        {
            "suspect_id": turn.suspect_id, "clue_id": cid,
            "reaction_type": raw.get("reaction_type", ""),
            "emotional_response": raw.get("emotional_response", ""),
            "stated_position": raw.get("stated_position", ""),
            "limits": raw.get("limits", ""),
            "statement_change": raw.get("statement_change", "none"),
            "alters_alibi": bool(raw.get("alters_alibi", False)),
            "repeatable": bool(raw.get("repeatable", True)), "is_repeat": False,
            "reveal_fact_ids": tuple(f for f in raw.get("reveals_fact_ids", ()) if f in auth),
            "conceal_fact_ids": tuple(f for f in raw.get("conceals_fact_ids", ()) if f in auth),
        }
        for cid in turn.presented_clue_ids if (raw := by_clue.get(cid)) is not None
    ]
    released = {f for r in reactions for f in r["reveal_fact_ids"]}
    concealed = tuple(f for f in knowledge.get("secret_fact_ids", ()) if f in auth and f not in released)
    return tuple(reactions), concealed


def _build_turn_guard(
    turn: BenchmarkTurn, case_ctx: dict[str, Any],
    reactions: tuple[dict[str, Any], ...] = (), concealed_fact_ids: tuple[str, ...] = (),
) -> tuple[ReplyGuard, list[str], list[str]]:
    """Mirror api/services/dialogue_service.py._reply_guard for one turn."""
    suspect: Suspect = case_ctx["suspects"][turn.suspect_id]
    facts_by_id, clues_by_id = case_ctx["facts_by_id"], case_ctx["clues_by_id"]
    revealable = set(turn.authorized_fact_ids) - set(concealed_fact_ids)
    hidden = {fid for fid in facts_by_id if fid not in turn.authorized_fact_ids} | set(concealed_fact_ids)
    profile = [suspect.name, suspect.occupation, suspect.background,
               suspect.public_description, suspect.relationship_to_victim]
    clues = [clues_by_id[c] for c in turn.presented_clue_ids if c in clues_by_id]
    allowed = (
        profile + [case_ctx["case_title"], case_ctx["case_description"]]
        + [s.name for s in case_ctx["suspects"].values()]
        + [facts_by_id[f]["statement"] for f in facts_by_id if f in revealable]
        + [t for c in clues for t in (c.get("title", ""), c.get("description", ""))]
        + [t for r in reactions for t in (r.get("stated_position", ""), r.get("statement_change", ""))]
    )
    guard = build_reply_guard(
        allowed_texts=allowed,
        known_texts=[facts_by_id[f]["statement"] for f in facts_by_id if f not in hidden],
        case_texts=case_ctx["all_case_texts"],
        hidden_terms=[t for fid in sorted(hidden) for t in case_ctx["guard_terms"].get(fid, ())],
        critical_statements=[facts_by_id[f]["statement"] for f in facts_by_id
                             if f in hidden and facts_by_id[f].get("importance") == "critical"],
        prompt_text=PROMPT_RULE_TEXT,
    )
    return guard, [facts_by_id[f]["statement"] for f in facts_by_id if f not in revealable], profile


# ---------------------------------------------------------------------------
# Benchmark runner & CLI
# ---------------------------------------------------------------------------
def run_arm(
    arm: dict[str, Any], turns: list[BenchmarkTurn], case_ctx: dict[str, Any],
    base_url: str, runs: int, results_dir: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    arm_id, model, think = arm["arm_id"], arm["model"], arm.get("think")
    healthy, msg = check_engine_health(base_url, model)
    if not healthy:
        print(f"[SKIP] Arm {arm_id} ({model}): {msg}")
        return {"arm_id": arm_id, "label": arm["label"], "model": model, "status": f"SKIPPED: {msg}",
                "measured_turns": 0, "error_count": 0, "sla_passed": False}, []

    engine = BenchmarkLLMEngine(
        EngineConfig(backend="ollama", ollama_url=base_url, ollama_model=model,
                     num_ctx=NUM_CTX, num_predict=MAX_TOKENS, temperature=TEMPERATURE),
        seed=SEED, think=think,
    )
    extractor, profiler = FactExtractor(strip_unauthorized=True), LatencyProfiler(target_ttft_ms=TTFT_SLA_MS)
    print(f"\n=== Arm {arm_id}: {arm['label']} ===")
    print(f"Warmup complete in {engine.warmup()['elapsed_ms']} ms")

    vram = VramMonitor(model_name=model)
    vram.start()
    results_dir = Path(results_dir).resolve()
    raw_rows: list[dict[str, Any]] = []
    ttfts: list[Optional[float]] = []
    tps_vals, nat_scores = [], []
    pass_count = error_count = 0

    try:
        for run_idx in range(1, runs + 1):
            for turn in turns:
                suspect = case_ctx["suspects"][turn.suspect_id]
                req = DialogueRequest(
                    request_id=f"arm{arm_id}_r{run_idx}_t{turn.turn_id:02d}", case_id="case_001",
                    suspect_id=turn.suspect_id, player_message=turn.player_message,
                    authorized_fact_ids=turn.authorized_fact_ids,
                    presented_clue_ids=turn.presented_clue_ids, dialogue_history=turn.dialogue_history,
                )
                reactions, concealed = _resolve_turn_reactions(turn, case_ctx)
                prompt = build_prompt(
                    {"request_id": req.request_id, "case_id": req.case_id, "suspect_id": req.suspect_id,
                     "player_message": req.player_message, "authorized_fact_ids": req.authorized_fact_ids,
                     "presented_clue_ids": req.presented_clue_ids, "dialogue_history": req.dialogue_history,
                     "revision": 1},
                    suspect=suspect, knowledge=list(case_ctx["facts_by_id"].values()),
                    clues=case_ctx["clues_raw"], reactions=reactions, concealed_fact_ids=concealed,
                )
                guard, hidden_stmts, profile_texts = _build_turn_guard(turn, case_ctx, reactions, concealed)
                state: dict[str, Any] = {"truncated": False, "metrics": {}}

                def _tokens() -> Any:
                    for ev in engine.stream_generate(prompt, response_format="json"):
                        if ev["type"] == "token":
                            yield ev["token"]
                        elif ev["type"] == "complete":
                            state["truncated"] = bool(ev.get("truncated", False))
                            state["metrics"] = ev.get("metrics") or {}
                        elif ev["type"] == "error":
                            raise EngineError(ev["error"]["message"])

                try:
                    full_text, metrics = profiler.measure_stream(_tokens(), model_id=model, prompt_tokens=len(prompt.split()))
                    ext = extractor.extract(full_text, req, metrics, strict_schema=False)
                    rec = profiler.record_turn(turn.turn_id, req.request_id, turn.suspect_id, metrics)
                    prev = tuple(m.content for m in turn.dialogue_history[-6:] if getattr(m, "speaker_type", None) == "suspect")
                    problems = check_reply(ext.draft.content, hidden_statements=hidden_stmts,
                                           profile_texts=profile_texts, previous_replies=prev,
                                           player_question=turn.player_message, guard=guard)
                    if state["truncated"]:
                        problems.append("model output was cut off")
                    if ext.stripped_fact_ids or ext.stripped_clue_ids:
                        problems.append(UNAUTHORISED_CITATION)
                    if ext.parse_strategy == "fallback_regex" and any(k in ext.draft.content for k in ("{", "}", '"content"', "cited_fact_ids")):
                        problems.append("malformed JSON output")

                    rubric = score_naturalness_rubric(problems, ext.parse_strategy, ext.stripped_fact_ids, ext.stripped_clue_ids)
                    tps = state["metrics"].get("tokens_per_sec")
                    if tps is not None:
                        tps_vals.append(float(tps))
                    ttfts.append(rec.ttft_ms)
                    nat_scores.append(rubric["naturalness_score"])
                    if rubric["reply_check_passed"]:
                        pass_count += 1
                    row = {
                        "arm_id": arm_id, "model": model, "run_id": run_idx, "turn_id": turn.turn_id,
                        "suspect_id": turn.suspect_id, "player_question": turn.player_message,
                        "raw_output": full_text, "reply_content": ext.draft.content,
                        "parse_strategy": ext.parse_strategy, "truncated": state["truncated"],
                        "cited_fact_ids": list(ext.draft.cited_fact_ids), "cited_clue_ids": list(ext.draft.cited_clue_ids),
                        "stripped_fact_ids": list(ext.stripped_fact_ids), "stripped_clue_ids": list(ext.stripped_clue_ids),
                        "ttft_ms": rec.ttft_ms, "generation_time_ms": rec.generation_time_ms,
                        "tokens_per_sec": tps, "sla_passed": rec.sla_passed,
                        "reply_problems": problems, "naturalness_score": rubric["naturalness_score"],
                    }
                except Exception as exc:  # noqa: BLE001
                    error_count += 1
                    ttfts.append(None)
                    nat_scores.append(1.0)
                    row = {
                        "arm_id": arm_id, "model": model, "run_id": run_idx, "turn_id": turn.turn_id,
                        "suspect_id": turn.suspect_id, "player_question": turn.player_message,
                        "raw_output": f"ERROR: {exc}", "reply_content": "", "parse_strategy": "error",
                        "truncated": False, "cited_fact_ids": [], "cited_clue_ids": [],
                        "stripped_fact_ids": [], "stripped_clue_ids": [], "ttft_ms": None,
                        "generation_time_ms": None, "tokens_per_sec": None, "sla_passed": False,
                        "reply_problems": [f"runtime_error: {exc}"], "naturalness_score": 1.0,
                    }
                raw_rows.append(row)
                print(f"  Run {run_idx}/{runs} Turn {turn.turn_id:02d}/36 | TTFT={row['ttft_ms']} ms | tok/s={row['tokens_per_sec']} | nat={row['naturalness_score']}")
    finally:
        peak_vram, vram_src = vram.stop()

    raw_path = results_dir / f"raw_arm_{arm_id}_{model.replace(':', '_')}.json"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_text(json.dumps(raw_rows, separators=(",", ":")), encoding="utf-8")

    ttft_stats = compute_ttft_stats(ttfts, sla_ms=TTFT_SLA_MS)
    rep_stats = compute_repetition_score_by_run(raw_rows, ngram_size=4)
    try:
        evidence_path = str(raw_path.relative_to(BACKEND_ROOT))
    except ValueError:
        evidence_path = str(raw_path)

    return {
        "arm_id": arm_id, "label": arm["label"], "model": model, "status": "OK",
        "measured_turns": len(raw_rows), "error_count": error_count,
        "median_ttft_ms": ttft_stats["median_ttft_ms"], "p95_ttft_ms": ttft_stats["p95_ttft_ms"],
        "sla_passed": ttft_stats["sla_passed"],
        "mean_tokens_per_sec": round(statistics.mean(tps_vals), 2) if tps_vals else None,
        "peak_vram_mb": peak_vram, "vram_source": vram_src,
        "repeated_ngram_rate": rep_stats["repeated_ngram_rate"],
        "adjacent_similarity": rep_stats["adjacent_similarity"],
        "mean_naturalness_1_to_5": round(statistics.mean(nat_scores), 2) if nat_scores else None,
        "reply_check_pass_rate_pct": round((pass_count / len(raw_rows)) * 100.0, 2) if raw_rows else 0.0,
        "raw_evidence_file": evidence_path,
    }, raw_rows


def export_summary(summaries: list[dict[str, Any]], results_dir: Path) -> tuple[Path, Path]:
    results_dir.mkdir(parents=True, exist_ok=True)
    csv_path, json_path = results_dir / "five_arm_summary.csv", results_dir / "five_arm_summary.json"
    cols = ["arm_id", "label", "model", "status", "measured_turns", "error_count", "median_ttft_ms",
            "p95_ttft_ms", "sla_passed", "mean_tokens_per_sec", "peak_vram_mb", "vram_source",
            "repeated_ngram_rate", "adjacent_similarity", "mean_naturalness_1_to_5", "reply_check_pass_rate_pct"]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for row in summaries:
            writer.writerow({k: row.get(k) for k in cols})
    json_path.write_text(json.dumps(summaries, indent=2), encoding="utf-8")
    return csv_path, json_path


def main() -> None:
    parser = argparse.ArgumentParser(description="S3-MOD-01: Five-arm local model benchmark.")
    parser.add_argument("--url", default="http://127.0.0.1:11434", help="Ollama base URL")
    parser.add_argument("--runs", type=int, default=RUNS_PER_ARM, help="Runs per arm (default: 3)")
    parser.add_argument("--results-dir", default=str(DEFAULT_RESULTS_DIR), help="Directory for CSV/JSON evidence")
    args = parser.parse_args()

    results_dir = Path(args.results_dir).resolve()
    turns, case_ctx = build_production_turns(), _load_case_context()
    summaries, all_rows = [], []
    for arm in ARMS:
        s, rows = run_arm(arm, turns, case_ctx, args.url, args.runs, results_dir)
        summaries.append(s)
        all_rows.extend(rows)

    csv_path, json_path = export_summary(summaries, results_dir)
    blind_csv, blind_key = generate_blind_scoring_csv(all_rows, results_dir, seed=SEED)
    print(f"\n=== FIVE-ARM BENCHMARK COMPLETE ===\nSummary CSV: {csv_path}\nSummary JSON: {json_path}\nBlind CSV: {blind_csv}\nBlind Key: {blind_key}")


if __name__ == "__main__":
    main()
