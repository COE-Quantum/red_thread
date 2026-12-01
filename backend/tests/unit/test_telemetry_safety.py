"""Supporting G1 tests: check that telemetry stores measurements, not story text."""

import csv
import inspect

import pytest

from shared.contracts.dialogue import GenerationMetrics
from src.llm.profiler import LatencyProfiler, TurnMetricRecord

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


def make_test_metrics():
    # Use fixed numbers so the test result is always repeatable.
    return GenerationMetrics(
        model_id="test-model",
        time_to_first_token_ms=120.0,
        generation_time_ms=900.0,
        prompt_tokens=80,
        completion_tokens=30,
    )


def test_profiler_record_contains_measurements_only():
    # Arrange: create the profiler and sample performance measurements.
    profiler = LatencyProfiler(target_ttft_ms=800.0)
    metrics = make_test_metrics()

    # Act: save one turn's measurements.
    record = profiler.record_turn(1, "request-001", "suspect_001", metrics)

    # Verify: the record stores timing data, not dialogue or story text.
    assert isinstance(record, TurnMetricRecord)
    assert record.ttft_ms == 120.0
    assert record.generation_time_ms == 900.0
    assert record.sla_passed is True
    assert not hasattr(record, "prompt")
    assert not hasattr(record, "response_text")
    assert not hasattr(record, "fact_statements")


def test_profiler_csv_contains_only_approved_columns(tmp_path):
    # Arrange: record one sample and choose a temporary CSV file.
    profiler = LatencyProfiler()
    profiler.record_turn(1, "request-001", "suspect_001", make_test_metrics())
    csv_file = tmp_path / "metrics.csv"

    # Act: export the measurements to CSV.
    profiler.export_csv(csv_file)

    # Read the CSV header and rows so we can check them.
    with csv_file.open(newline="", encoding="utf-8") as file:
        csv_data = csv.DictReader(file)
        column_names = csv_data.fieldnames
        rows = list(csv_data)

    # Verify: only approved columns were written, with the correct ID values.
    assert set(column_names) == EXPECTED_COLUMNS
    assert len(rows) == 1
    assert rows[0]["request_id"] == "request-001"
    assert rows[0]["suspect_id"] == "suspect_001"


def test_profiler_method_does_not_take_prompt_or_story_text():
    # Arrange: inspect which inputs record_turn accepts.
    method_inputs = inspect.signature(LatencyProfiler.record_turn).parameters

    # Verify: it accepts IDs and performance metrics only.
    assert "turn_id" in method_inputs
    assert "request_id" in method_inputs
    assert "suspect_id" in method_inputs
    assert "metrics" in method_inputs
    assert "prompt" not in method_inputs
    assert "response_text" not in method_inputs
    assert "fact_statement" not in method_inputs


def test_ttft_sla_passes_fast_response_and_fails_slow_response():
    # Arrange: the target is 800 milliseconds.
    profiler = LatencyProfiler(target_ttft_ms=800.0)

    fast_metrics = make_test_metrics()  # 120 ms: within the target.
    slow_metrics = GenerationMetrics(
        model_id="test-model",
        time_to_first_token_ms=950.0,  # 950 ms: slower than the target.
        generation_time_ms=1200.0,
        prompt_tokens=80,
        completion_tokens=30,
    )

    # Act: record both sample turns.
    fast_record = profiler.record_turn(1, "request-fast", "suspect_001", fast_metrics)
    slow_record = profiler.record_turn(2, "request-slow", "suspect_001", slow_metrics)

    # Verify: the profiler applies the 800 ms target correctly.
    assert fast_record.sla_passed is True
    assert slow_record.sla_passed is False
