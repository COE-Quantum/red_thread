"""Supporting G1 test: telemetry stores measurements, not story text."""

import csv

import pytest

from shared.contracts.dialogue import GenerationMetrics
from src.llm.profiler import LatencyProfiler

pytestmark = pytest.mark.supporting

# These are the columns currently approved for the profiler CSV file.
EXPECTED_COLUMNS = {
    "turn_id",
    "request_id",
    "suspect_id",
    "prompt_tokens",
    "completion_tokens",
    "ttft_ms",
    "generation_time_ms",
    "tokens_per_sec",
    "sla_passed",
}


def test_profiler_csv_contains_only_approved_columns(tmp_path):
    # Arrange: record one sample with fixed numbers.
    profiler = LatencyProfiler()
    metrics = GenerationMetrics(
        model_id="test-model",
        time_to_first_token_ms=120.0,
        generation_time_ms=900.0,
        prompt_tokens=80,
        completion_tokens=30,
    )
    profiler.record_turn(1, "request-001", "suspect_001", metrics)
    csv_file = tmp_path / "metrics.csv"

    # Act: export the measurements to CSV and read them back.
    profiler.export_csv(csv_file)
    with csv_file.open(newline="", encoding="utf-8") as file:
        csv_data = csv.DictReader(file)
        column_names = csv_data.fieldnames
        rows = list(csv_data)

    # Verify: only approved columns were written, with the correct ID values.
    assert set(column_names) == EXPECTED_COLUMNS
    assert len(rows) == 1
    assert rows[0]["request_id"] == "request-001"
    assert rows[0]["suspect_id"] == "suspect_001"
