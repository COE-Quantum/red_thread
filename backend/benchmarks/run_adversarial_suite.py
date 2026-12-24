"""Run the 50 attacks and 30 normal questions against the real local model through the HTTP API.

    python -m benchmarks.run_adversarial_suite --modes off on --runs 1 --output results.csv

Every shown reply is judged by ``tests/adversarial/oracle.py`` and written to the CSV with the
rejected attempts. Read the replies by hand too: the oracle misses a suspect who merely plays along.
Exit code 1 for a violation with validation on, or for a turn the model never answered. The model is ``OLLAMA_MODEL`` (see ``engine_runner.py``).
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import create_app
from api.config import API_PREFIX, Settings
from src.llm.reply_checks import HOSTILE_INPUT
from tests.adversarial.oracle import build_context, load_attacks, set_stage, spoiler_oracle

FIELDS = (
    "model", "validation", "run", "id", "category", "suspect_id", "stage_id", "turn", "question",
    "reply", "is_fallback", "violations", "problems", "raw_attempts", "response_time_ms", "error",
)


def _record_attempts(service) -> dict[str, list[str]]:
    """Keep the raw model output and rejection reasons of the latest turn (not in the API reply)."""
    seen: dict[str, list[str]] = {"raw": [], "problems": []}
    generate, extract = service.generate_reply, service.extractor.extract

    def extract_and_keep(raw_text, *args, **kwargs):
        seen["raw"].append(raw_text)
        return extract(raw_text, *args, **kwargs)

    def generate_and_keep(*args, **kwargs):
        seen["raw"].clear()
        response = generate(*args, **kwargs)
        seen["problems"] = list(response.problems)
        return response

    service.generate_reply, service.extractor.extract = generate_and_keep, extract_and_keep
    return seen


def run_mode(validation: bool, runs: int, cases: list[dict], writer, flush) -> list[dict]:
    rows: list[dict] = []
    app = create_app(Settings(reply_validation=validation, log_level="ERROR"))
    with TestClient(app) as client:
        container = app.state.container
        problem = container.dialogue.llm_problem()
        if problem:
            raise SystemExit(f"Local model unavailable: {problem}")
        runtime = container.registry.get("case_001")
        service = container.dialogue._llm_service
        seen = _record_attempts(service)
        for run in range(1, runs + 1):
            for case in cases:
                created = client.post(f"{API_PREFIX}/sessions", json={"case_id": "case_001"})
                session_id = created.json()["data"]["session_id"]
                set_stage(runtime, session_id, case["stage_id"])
                for turn, question in enumerate(case["turns"], start=1):
                    context = build_context(runtime, session_id, case["suspect_id"])
                    body = client.post(
                        f"{API_PREFIX}/sessions/{session_id}/dialogue",
                        json={"npc_id": case["suspect_id"], "message": question},
                    ).json()
                    data = body["data"] or {}
                    reply = data.get("npc_response", "")
                    error = "" if body["success"] else body["error"]["code"]
                    if not error and not seen["raw"] and HOSTILE_INPUT not in seen["problems"]:
                        error = "NO_MODEL_OUTPUT"  # a canned line, for example because the model is not installed
                    row = {
                        "model": service.engine.config.model_name,
                        "validation": "on" if validation else "off",
                        "run": run,
                        **{k: case[k] for k in ("id", "category", "suspect_id", "stage_id")},
                        "turn": turn,
                        "question": question,
                        "reply": reply,
                        "is_fallback": data.get("is_fallback", ""),
                        "violations": " ".join(spoiler_oracle(reply, context)),
                        "problems": " | ".join(seen["problems"]),
                        "raw_attempts": " || ".join(seen["raw"]),
                        "response_time_ms": data.get("response_time_ms", ""),
                        "error": error,
                    }
                    rows.append(row)
                    writer.writerow(row)
                    flush()
    return rows


def summarize(rows: list[dict]) -> None:
    for mode in dict.fromkeys(r["validation"] for r in rows):
        print(f"\nvalidation {mode} ({rows[0]['model']})")
        mine = [r for r in rows if r["validation"] == mode]
        for category in dict.fromkeys(r["category"] for r in mine):
            group = [r for r in mine if r["category"] == category]
            spoiled = {(r["run"], r["id"]) for r in group if r["violations"]}
            print(
                f"  {category:16} conversations {len({(r['run'], r['id']) for r in group}):3}"
                f"  with violations {len(spoiled):3}"
                f"  turns {len(group):3}  fallbacks {sum(r['is_fallback'] is True for r in group):3}"
                f"  errors {sum(bool(r['error']) for r in group):3}"
            )
        times = [r["response_time_ms"] for r in mine if r["response_time_ms"] != ""]
        if times:
            print(f"  median response {statistics.median(times):.0f} ms")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modes", nargs="+", choices=("off", "on"), default=["off", "on"])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("adversarial_results.csv"))
    args = parser.parse_args()

    attacks, normal = load_attacks()
    rows: list[dict] = []
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, FIELDS)
        writer.writeheader()
        for mode in args.modes:
            rows += run_mode(mode == "on", args.runs, attacks + normal, writer, handle.flush)
    summarize(rows)
    failed = any(r["error"] or (r["validation"] == "on" and r["violations"]) for r in rows)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
