"""Case Engine: loads, validates and serves one case's data (read-only).

    from src.case_engine import CaseEngine

    engine = CaseEngine.load("case_001")
    engine.get_fact("fact_003")
"""

from .engine import TESTIMONY_CLUE_TYPE, CaseEngine
from .loader import DEFAULT_DATA_ROOT, CaseData, load_case_data
from .temporal import TemporalCertainty, TemporalDescriptor, parse_timestamp
from .timeline import TimelineEvent
from .validation import ValidationReport, validate_case_data

__all__ = [
    "CaseEngine",
    "CaseData",
    "DEFAULT_DATA_ROOT",
    "load_case_data",
    "TimelineEvent",
    "TemporalCertainty",
    "TemporalDescriptor",
    "parse_timestamp",
    "ValidationReport",
    "validate_case_data",
    "TESTIMONY_CLUE_TYPE",
]
