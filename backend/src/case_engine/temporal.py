"""Timeline timestamps: ``"<free text> [<certainty>]"``, e.g. ``"Day 1, 9 PM [approximate]"``."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

__all__ = ["TemporalCertainty", "TemporalDescriptor", "parse_timestamp"]


class TemporalCertainty(str, Enum):
    """The certainty tag every timestamp must end with. There is deliberately no EXACT."""

    APPROXIMATE = "approximate"
    ESTIMATED = "estimated"
    UNVERIFIED = "unverified"
    UNDETERMINED = "undetermined"


@dataclass(frozen=True, slots=True)
class TemporalDescriptor:
    raw: str  # exactly as in timeline.json
    text: str  # raw without the trailing [tag]
    certainty: TemporalCertainty


_TAG_RE = re.compile(r"^(?P<text>.*\S)\s*\[(?P<tag>[^\[\]]+)\]$")


def parse_timestamp(raw: str) -> TemporalDescriptor:
    """Split a timestamp into text and certainty. Raise ``ValueError`` without a valid tag."""
    if not isinstance(raw, str):
        raise TypeError(f"timestamp must be a str, got {type(raw).__name__}.")

    match = _TAG_RE.match(raw.strip())
    if match is None:
        raise ValueError(
            f"timestamp {raw!r} has no trailing certainty tag such as "
            "[approximate]; it cannot be treated as exact."
        )
    tag = match.group("tag")
    try:
        certainty = TemporalCertainty(tag)
    except ValueError:
        allowed = ", ".join(f"[{c.value}]" for c in TemporalCertainty)
        raise ValueError(
            f"timestamp {raw!r} has unrecognised certainty tag [{tag}]; "
            f"expected one of {allowed}."
        ) from None
    return TemporalDescriptor(raw=raw, text=match.group("text"), certainty=certainty)
