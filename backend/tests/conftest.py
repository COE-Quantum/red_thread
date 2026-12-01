"""Shared test data for the Sprint 1 and Sprint 2 test files.

Pytest automatically makes these fixtures available to every test file.
A test asks for a fixture by writing its name as a function argument.
"""

from pathlib import Path

import pytest

from shared.contracts.game_state import GameState
from src.case_engine import CaseEngine
from src.case_engine.loader import load_case_data
from src.progression.gate import ProgressionGate

# Find the real case files inside this backend folder.
BACKEND_FOLDER = Path(__file__).resolve().parents[1]
CASE_DATA_FOLDER = BACKEND_FOLDER / "case_data"


@pytest.fixture(scope="session")
def project_case_data_root():
    # Give tests the folder that contains case_001.
    return CASE_DATA_FOLDER


@pytest.fixture(scope="session")
def case_001_data():
    # Load the real JSON files as project contract objects.
    return load_case_data("case_001", CASE_DATA_FOLDER)


@pytest.fixture(scope="session")
def case_001_engine():
    # Create the CaseEngine used to read the case data.
    return CaseEngine.load("case_001", CASE_DATA_FOLDER)


@pytest.fixture(scope="session")
def case_001_gate(case_001_engine):
    # Create the same progression gate used by the backend.
    return ProgressionGate.from_engine(
        case_001_engine,
        data_root=CASE_DATA_FOLDER,
    )


@pytest.fixture
def initial_game_state(case_001_engine):
    # Start every test with a fresh in-memory game state.
    # Important: the current project does not save this state to disk.
    # Sessions disappear when the backend restarts.
    return GameState(
        game_id="qa-test-game",
        case_id=case_001_engine.case_id,
    )
