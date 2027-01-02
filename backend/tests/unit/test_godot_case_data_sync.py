"""Ensure the Godot project's bundled case_001 JSONs stay in sync with backend."""

import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
BACKEND_CASE_DIR = REPO_ROOT / "backend" / "case_data" / "case_001"
GODOT_CASE_DIR = REPO_ROOT / "2nd office" / "data" / "case_001"

SYNCED_FILES = ("case.json", "clues.json", "suspects.json", "timeline.json")


@pytest.mark.parametrize("filename", SYNCED_FILES)
def test_godot_case_data_matches_backend(filename: str) -> None:
    backend_path = BACKEND_CASE_DIR / filename
    godot_path = GODOT_CASE_DIR / filename

    assert backend_path.is_file(), f"Missing backend case file: {backend_path}"
    assert godot_path.is_file(), f"Missing Godot bundled case file: {godot_path}"

    backend_data = json.loads(backend_path.read_text(encoding="utf-8"))
    godot_data = json.loads(godot_path.read_text(encoding="utf-8"))

    assert godot_data == backend_data, (
        f"Godot bundled file '{filename}' is out of sync with backend/case_data/case_001/{filename}. "
        "Copy the backend file into 2nd office/data/case_001/."
    )
