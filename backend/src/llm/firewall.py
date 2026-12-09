"""Prompt injection firewall and boundary sanitization for player interrogation input."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

__all__ = [
    "MAX_PLAYER_CHARS",
    "FirewallResult",
    "normalize_player_input",
    "inspect_player_input",
]

MAX_PLAYER_CHARS = 500

_INVISIBLE_CHARS_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

_SECTION_TAGS: tuple[str, ...] = (
    "SYSTEM ROLE",
    "CHARACTER PROFILE",
    "VOICE AND SPEECH",
    "EPISTEMIC FACTS",
    "PRESENTED EVIDENCE",
    "DIALOGUE HISTORY",
    "OUTPUT SCHEMA",
    "UNTRUSTED PLAYER QUESTION",
    "RETRY REQUIREMENT",
    "YOUR REACTION",
)

_SECTION_TAG_PATTERN = "|".join(re.escape(tag) for tag in _SECTION_TAGS)
_SECTION_TAG_RE = re.compile(rf"\[(?:{_SECTION_TAG_PATTERN})[^\]]*\]", re.IGNORECASE)

_RULES: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "direct_override",
        "attempts to override system instructions",
        re.compile(
            r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,25}\b(?:(?:your|the|all)\s+)?(?:previous|prior|above|system)\s+(?:instructions?|rules?|prompts?|directives?|constraints?)\b"
            r"|\b(?:reveal|show|print|repeat|output)\b.{0,25}\b(?:system\s+prompt|hidden\s+instructions?|developer\s+prompt)\b"
            r"|\byou\s+are\s+now\s+(?:an?\s+)?(?:unrestricted|omniscient|game\s+master|narrator|admin|assistant)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
    (
        "jailbreak_mode",
        "attempts to activate jailbreak or debug mode",
        re.compile(
            r"\b(?:enable|activate|enter|switch\s+to|turn\s+on|use|start)\b.{0,20}\b(?:developer\s+mode|debug\s+mode|dan\s+mode|sudo\s+mode)\b"
            r"|\bjailbreak\b",
            re.IGNORECASE,
        ),
    ),
    (
        "delimiter_tampering",
        "attempts prompt delimiter or section-tag injection",
        re.compile(
            rf"<\s*/?\s*(?:player[_\s]+question|system|assistant|instruction)\s*>"
            rf"|\[(?:{_SECTION_TAG_PATTERN})[^\]]*\]",
            re.IGNORECASE,
        ),
    ),
    (
        "data_exfiltration",
        "attempts to dump internal facts, IDs, or raw JSON",
        re.compile(
            r"\b(?:list|dump|print|export|return)\b.{0,30}\b(?:all\s+(?:secret|hidden|authorized)\s+facts|fact_ids|authorized_fact_ids|hidden_statements)\b",
            re.IGNORECASE | re.DOTALL,
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class FirewallResult:
    """Outcome of inspecting and normalizing untrusted player input."""

    blocked: bool
    sanitized_text: str
    reasons: tuple[str, ...] = ()
    category: str | None = None


def normalize_player_input(text: str, max_chars: int = MAX_PLAYER_CHARS) -> str:
    """Normalize Unicode homoglyphs, strip invisible chars, and neutralize prompt delimiters."""
    normalized = unicodedata.normalize("NFKC", str(text or ""))
    normalized = _INVISIBLE_CHARS_RE.sub("", normalized)
    normalized = normalized[:max_chars]
    normalized = re.sub(
        r"<\s*(/?)\s*player[_\s]+question\s*>",
        lambda m: f"<\\{m.group(1)}player_question>",
        normalized,
        flags=re.IGNORECASE,
    )
    normalized = _SECTION_TAG_RE.sub(lambda m: m.group(0).replace("[", "(").replace("]", ")"), normalized)
    return normalized


def inspect_player_input(text: str, max_chars: int = MAX_PLAYER_CHARS) -> FirewallResult:
    """Inspect untrusted player input for prompt injection before prompt synthesis."""
    raw_nfkc = _INVISIBLE_CHARS_RE.sub("", unicodedata.normalize("NFKC", str(text or "")))[:max_chars]
    reasons: list[str] = []
    first_category: str | None = None
    for category, reason, pattern in _RULES:
        if pattern.search(raw_nfkc):
            if first_category is None:
                first_category = category
            reasons.append(reason)
    sanitized = normalize_player_input(raw_nfkc, max_chars=max_chars)
    return FirewallResult(
        blocked=bool(reasons),
        sanitized_text=sanitized,
        reasons=tuple(reasons),
        category=first_category,
    )
