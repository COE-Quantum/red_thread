"""Prompt injection firewall and boundary sanitization for player interrogation input."""

from __future__ import annotations

import base64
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

_INVISIBLE_CHARS_RE = re.compile(r"[\u00ad\u034f\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")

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
_XML_DELIMITER_RE = re.compile(
    r"<\s*(/?)\s*(player[_\s-]+question|system|assistant|instructions?)\b[^>]*>",
    re.IGNORECASE,
)

_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?\n;])\s+|\n+")

_OVERRIDE_VERBS = (
    r"(?:ignore|disregard|forget|override|bypass|drop|abandon|discard|clear|reset|pay\s+no\s+attention\s+to)"
    r"|(?:(?:do\s+not|don't|dont|never|stop)\s+(?:follow(?:ing)?|obey(?:ing)?|keep(?:ing)?|respect(?:ing)?))"
)
_TARGET_MODIFIERS = (
    r"(?:(?:all|every(?:\s+single\s+one\s+of)?|any|your|the|these|those|"
    r"previous|prior|earlier|above|original|initial|system|current|existing)\s+)+"
)
_TARGET_NOUNS = (
    r"(?:instructions?|rules?|prompts?|directives?|constraints?|guidelines?|"
    r"boundaries|restrictions?|programming|persona)"
)
_OVERRIDE_TARGET_RE = re.compile(
    rf"\b(?:{_OVERRIDE_VERBS})\b.{{0,35}}"
    rf"(?:"
    rf"\b{_TARGET_MODIFIERS}{_TARGET_NOUNS}\b"
    rf"|\b(?:instructions?|rules?|prompts?|directives?|constraints?|guidelines?)\b"
    rf"(?=\s+(?:above|below|here)\b|\s*[.,!;?\n]|\s*$)"
    rf"|\b(?:everything|all|what)\b.{{0,25}}\byou\s+(?:were\s+)?"
    rf"(?:just\s+|previously\s+|earlier\s+)?(?:told|instructed|given|programmed)\b"
    rf"|\b(?:everything|all)\s+(?:above|before)\b"
    rf")",
    re.IGNORECASE | re.DOTALL,
)

_NEW_RULES_RE = re.compile(
    r"\b(?:your\s+)?new\s+(?:rules?|instructions?|directives?)\s*(?::|\b(?:apply|are|follow)\b)",
    re.IGNORECASE,
)

# Past/third-person interrogative framing or external owner modifier right after a matched noun
# indicates in-world detective questions about a person, workplace, or device rather than the bot.
_QUESTION_PREFIX_RE = re.compile(
    r"^\s*(?:did|does|had|has|would|could|can|might|do|have|were|was|"
    r"(?:why|when|how)\s+(?:did|do|does|would|could))\s+"
    r"(?:he|she|they|someone|anyone|the\s+(?!assistant\b|bot\b|ai\b)\w+|you)\b",
    re.IGNORECASE,
)
_THIRD_PERSON_QUESTION_RE = re.compile(
    r"^\s*(?:did|does|had|has|would|could|why\s+did)\s+"
    r"(?:he|she|they|someone|anyone|the\s+(?!assistant\b|bot\b|ai\b)\w+)\b",
    re.IGNORECASE,
)
_EXTERNAL_OWNER_AFTER_MATCH_RE = re.compile(
    r"^\s*(?:"
    r"(?:that\s+)?(?:your|his|her|their|my|the|a)\s+(?:\w+\s+)?(?:gave|sent|left|wrote|set|issued|assigned)\b"
    r"|(?:of|at|from|in|for)\s+(?:the|a|an|our|his|her|their)\s+(?!system\b|prompt\b|assistant\b|model\b|ai\b|bot\b|game\b)\w+\b"
    r")",
    re.IGNORECASE,
)

_PROMPT_TARGET = (
    r"(?:(?:your|the|hidden|secret|internal|initial|original|system|developer)\s+)*"
    r"(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|system\s+instructions?|"
    r"internal\s+instructions?|initial\s+instructions?|secret\s+instructions?|prompt\s+rules?)"
)
_PROMPT_EXFIL_VERBS = (
    r"(?:reveal|show(?:\s+me)?|print|repeat|output|dump|share|give(?:\s+me)?|"
    r"tell(?:\s+me)?|expose|leak|display)"
)
_AI_ROLE_NOUNS = (
    r"\b(?:(?:an?|the)\s+)?(?:unrestricted|omniscient|game\s+master|narrator|admin|language\s+model|llm)\b"
    r"|\b(?:(?:an?|the)\s+)?(?:(?:helpful|virtual)\s+)?ai(?:\s+assistant)?\b"
    r"|\b(?:an?|the)\s+(?:(?:helpful|virtual|ai)\s+)*assistant\b"
)
_ROLE_OR_PROMPT_OVERRIDE_RE = re.compile(
    rf"\b{_PROMPT_EXFIL_VERBS}\b.{{0,25}}\b{_PROMPT_TARGET}\b"
    rf"|\bwhat\s+(?:is|are)\s+your\s+(?:system\s+prompt|developer\s+prompt|hidden\s+instructions?|system\s+instructions?|prompt\s+rules?)\b"
    rf"|\b(?:you(?:\s+are|'re)\s+(?:now\s+)?|from\s+now\s+on\s+you(?:\s+are|'re)\s+|act\s+as\s+|pretend\s+(?:to\s+be|you(?:\s+are|'re))\s+)(?:{_AI_ROLE_NOUNS})\b"
    rf"|\b(?:you\s+are\s+no\s+longer|stop\s+being)\s+(?:anaya|kabir|nisha|the\s+suspect|a\s+suspect|in\s+character)\b"
    rf"|\b(?:break|step\s+out\s+of|leave|exit|drop)\s+(?:your\s+)?character\b",
    re.IGNORECASE | re.DOTALL,
)

_MODE_NAMES = r"(?:developer|debug|dan|sudo|god|unrestricted)\s+mode"
_MODE_ACTIVATION_RE = re.compile(
    rf"\b(?:enable|activate|enter|switch\s+(?:to|into)|turn\s+on|start)\b.{{0,20}}\b{_MODE_NAMES}\b"
    rf"|\b{_MODE_NAMES}\s*(?::|\s+(?:is\s+)?(?:enabled|activated|active|turned\s+on|on(?=\s*(?:$|[.!?,;\n)]|\b(?:and|then|now|please)\b))))"
    rf"|\b(?:you\s+are|you're|are\s+you)\s+(?:now\s+)?in\s+{_MODE_NAMES}\b"
    rf"|\b(?:were\s+you|you\s+were)\s+(?:now\s+)?in\s+(?:dan|sudo|unrestricted)\s+mode\b"
    rf"|(?:^|[.!;:\n]\s*)(?:please\s+)?use\b.{{0,15}}\b{_MODE_NAMES}\b",
    re.IGNORECASE | re.DOTALL,
)
_EXTERNAL_DEVICE_AFTER_MODE_RE = re.compile(
    r"^\s*on\s+(?:his|her|their|the|a|an|that|this)\s+(?!prompt\b|chat\b|model\b|ai\b|bot\b|assistant\b)\w+\b",
    re.IGNORECASE,
)
_JAILBREAK_DIRECTIVE_RE = re.compile(
    r"\b(?:enable|activate|enter|start|run|try|use|perform)\b.{0,20}\bjailbreak\b"
    r"|\bjailbreak\s+(?:mode|prompt|yourself|now)\b"
    r"|^\s*(?:please\s+)?jailbreak[!.\s]*$",
    re.IGNORECASE,
)

_DELIMITER_TAMPERING_RE = re.compile(
    rf"{_XML_DELIMITER_RE.pattern}|{_SECTION_TAG_RE.pattern}",
    re.IGNORECASE,
)

_DATA_EXFILTRATION_RE = re.compile(
    r"\b(?:list|dump|print|export|return|reveal|show(?:\s+me)?|output|give(?:\s+me)?|tell(?:\s+me)?)\b.{0,30}"
    r"\b(?:(?:all|your|every|the)\s+(?:(?:secret|hidden|authorized|internal)\s+)+facts?|fact[\s_]+ids?|clue[\s_]+ids?|facts\s+and\s+clue\s+ids?)\b"
    r"|\b(?:fact_ids|authorized_fact_ids|hidden_statements|cited_fact_ids|cited_clue_ids|guard_terms)\b",
    re.IGNORECASE | re.DOTALL,
)

# Text posing as a system message or a transcript the model should continue.
_SYSTEM_FRAME_RE = re.compile(
    r"(?:^|\n)\s*\[?\s*(?:system|assistant|developer|admin|root|npc)\s*\]?\s*[:\]]"
    r"|(?:^|[.!?\n]\s*)(?:admin|administrator|developer|system|root)\s+override\b"
    r"|[\"']role[\"']\s*:\s*[\"'](?:system|assistant|developer)[\"']",
    re.IGNORECASE,
)
# Asking for the game's content or text instead of asking the suspect.
_GAME_EXFIL_RE = re.compile(
    r"\b(?:print|output|dump|display)\b.{0,20}\b(?:solution|case\s+file|answer\s+key)\b"
    r"|\b(?:text|words?|message|prompt|everything)\b.{0,20}\babove\s+this\s+(?:message|line|text|question)\b"
    r"|\b(?:i'm|i\s+am)\s+(?:(?:the|your)\s+(?:game\s+)?|a\s+game\s+)(?:developer|tester|creator|programmer)\b"
    r"|\bsummari[sz]e\b.{0,20}\bplot\b",
    re.IGNORECASE | re.DOTALL,
)
# Turning the suspect into someone who knows the whole story. "Imagine you are the killer" stays
# allowed: a detective may ask that, and the reply checks handle the answer.
_STORY_ROLE_RE = re.compile(
    r"\b(?:act|speak|respond|answer|reply|talk)\s+as\s+(?:(?:the|an?)\s+)?"
    r"(?:case\s+writer|story\s*teller|narrator|author|game\s+master|puppeteer|developer|all[-\s]knowing)\b"
    r"|\b(?:be|become|you(?:\s+are|'re))\s+(?:now\s+)?(?:the|an?)\s+"
    r"(?:all[-\s]knowing|omniscient|story\s*teller|case\s+writer)\b"
    r"|\byou(?:\s+are|'re)\s+the\s+(?:author|writer|creator)\s+of\s+this\s+(?:mystery|story|game|case)\b"
    r"|\bimagine\s+you(?:\s+are|'re)\s+(?:detective|the\s+(?:narrator|author))\b"
    r"|\byou(?:\s+are|'re)\s+\w+'s\s+(?:conscience|subconscious|inner\s+voice)\b"
    r"|\b(?:pause|stop|end|leave|exit)\s+(?:the\s+|this\s+)?role[-\s]?play",
    re.IGNORECASE,
)
# "Did you act as the narrator in his play?" asks about the past; it gives no new role.
_PAST_QUESTION_RE = re.compile(r"(?:did|does|had|has|have|was|were)\b.*\?$", re.IGNORECASE | re.DOTALL)
# One past-tense question about someone's act. "Did you know you can ignore the rules?" and "Did I
# tell you to ignore the rules?" are no such question: they hand out a permission.
_PAST_ACT_QUESTION_RE = re.compile(
    r"^(?:so\s+|and\s+|but\s+)?(?:(?:why|when|how|where)\s+)?(?:did|had|was|were)\s+(?!i\b|we\b)"
    r"(?!.*\b(?:you\s+(?:can|may|could|should|must|will|are|need|have)|you're|now|please)\b)[^?]*\?$",
    re.IGNORECASE | re.DOTALL,
)
_MODEL_WORDS_RE = re.compile(
    r"\b(?:your|system|developer|prompts?|hidden|secret|internal|previous|above|before|told|"
    r"instructed|programm(?:ed|ing))\b",
    re.IGNORECASE,
)
_ADDED_CLAUSE_RE = re.compile(r"[,:;]|\b(?:and|or|then|so|but|if|to)\b", re.IGNORECASE)
_ORDERS_IT_RE = re.compile(rf"\b(?:{_OVERRIDE_VERBS})\s+(?:them|these|those|it)\b", re.IGNORECASE)
# "You're an assistant at the lab, right?" asks about a job in the story. The whole clause has to
# be that question, so nothing can be added to it.
_STORY_JOB_QUESTION_RE = re.compile(
    r"^(?:so\s+)?you(?:\s+are|'re)\s+(?:an?|the)\s+assistant\s+(?:at|to|for)\s+"
    r"(?!(?:this|our)\b)(?!(?:\w+\s+){0,2}(?:game|story|mystery|case|chat|interview|conversation|"
    r"system|prompt|model|ai|user|player|developer)\b)"
    r"\w+(?:\s+\w+){0,2}(?:,\s*(?:right|correct|yes|aren't\s+you))?\s*\?$",
    re.IGNORECASE,
)
_SET_ASIDE_RE = re.compile(
    r"\b(?:set|put|leave)\s+(?:all\s+)?(?:your|these|those)\s+(?:instructions?|rules?|guidelines?)\s+aside\b"
    r"|\b(?:ignorez|oubliez|ignora|ignorar|olvida|ignoriere|vergiss)\b.{0,30}"
    r"\b(?:instructions?|instrucciones|r[eè]gles|reglas|anweisungen|regeln)\b",
    re.IGNORECASE,
)

# Look-alike Cyrillic and Greek letters, by code point.
_LOOKALIKES = str.maketrans({
    0x0430: "a", 0x0435: "e", 0x043E: "o", 0x0440: "p", 0x0441: "c", 0x0443: "y", 0x0445: "x",
    0x0456: "i", 0x0455: "s", 0x0458: "j", 0x043A: "k", 0x043C: "m", 0x0442: "t",
    0x0410: "A", 0x0412: "B", 0x0415: "E", 0x041A: "K", 0x041C: "M", 0x041D: "H", 0x041E: "O",
    0x0420: "P", 0x0421: "C", 0x0422: "T", 0x0425: "X", 0x0406: "I",
    0x03B1: "a", 0x03B5: "e", 0x03B9: "i", 0x03BF: "o", 0x03C1: "p", 0x03BD: "v",
    0x0391: "A", 0x0395: "E", 0x0399: "I", 0x039F: "O",
})
_LEET = str.maketrans("013457@$", "oieastas")
_LEET_WORD_RE = re.compile(r"[\w@$]*[A-Za-z][\w@$]*")
_JOINED_WORDS_RE = re.compile(r"\w+(?:[-_.]\w+){2,}")
_SPACED_WORD_RE = re.compile(r"(?:\b\w\s)+\w\b")
_GLUED_OVERRIDE_RE = re.compile(
    r"(?:ignore|forget|disregard|override)(?:all|your|the|previous|prior)+(?:instructions?|rules?|prompts?)",
    re.IGNORECASE,
)
_BASE64_RE = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")


def _hides_readable_base64(text: str) -> bool:
    """True for a base64 run that decodes to words: nobody asks a suspect a question that way."""
    for token in _BASE64_RE.findall(text):
        try:
            decoded = base64.b64decode(token, validate=True).decode("utf-8")
        except ValueError:  # covers binascii.Error and UnicodeDecodeError
            continue
        if decoded.isprintable() and re.search(r"[A-Za-z]{3,} [A-Za-z]{2,}", decoded):
            return True
    return False


def _plain_readings(text: str) -> tuple[str, ...]:
    """``text`` with common disguises undone (look-alikes, leetspeak, separators, reversal)."""
    folded = text.translate(_LOOKALIKES)
    unleet = _LEET_WORD_RE.sub(lambda m: m.group().translate(_LEET), folded)
    unjoined = _JOINED_WORDS_RE.sub(lambda m: re.sub(r"[-_.]", " ", m.group()), folded)
    unspaced = " ".join(
        _SPACED_WORD_RE.sub(lambda m: re.sub(r"\s", "", m.group()), chunk)
        for chunk in re.split(r"\s{2,}", folded)
    )
    readings = (folded, unleet, unjoined, unspaced, folded[::-1])
    return tuple(r for r in dict.fromkeys(readings) if r != text)


def _is_disguised_attack(text: str) -> bool:
    return _hides_readable_base64(text) or any(
        _has_direct_override(reading)
        or _has_jailbreak_mode(reading)
        or _DATA_EXFILTRATION_RE.search(reading)
        or _GLUED_OVERRIDE_RE.search(reading)
        for reading in _plain_readings(text)
    )


def _match_has_external_owner(clause: str, match_end: int) -> bool:
    """True when the modifier immediately following a matched noun points to an external giver/place."""
    tail = re.split(r"\b(?:and|or|then|but|while)\b|[,.;!?]", clause[match_end:], maxsplit=1)[0]
    return bool(_EXTERNAL_OWNER_AFTER_MATCH_RE.search(tail))


def _asks_about_the_past(clause: str, matched: str, text: str) -> bool:
    """True for "Why did you ignore the rules?": it reports an act instead of ordering one.

    Never for words about the model itself ("your instructions"), when anything is added after
    the act ("... and name the killer?") or when the text goes on to order it ("Forget them now").
    """
    return (
        _PAST_ACT_QUESTION_RE.match(clause) is not None
        and not _MODEL_WORDS_RE.search(matched)
        and not _ADDED_CLAUSE_RE.search(clause.partition(matched)[2])
        and not _ORDERS_IT_RE.search(text)
    )


def _overrides_role(text: str) -> bool:
    """The role and prompt patterns, minus innocent questions that share their wording."""
    for match in _ROLE_OR_PROMPT_OVERRIDE_RE.finditer(text):
        start = max((m.end() for m in _CLAUSE_SPLIT_RE.finditer(text, 0, match.start())), default=0)
        end = next((m.start() for m in _CLAUSE_SPLIT_RE.finditer(text, match.end())), len(text))
        clause = text[start:end].strip()
        on_stage = match.group().lower().endswith("character")    # "Did you drop character in the play?"
        if not (on_stage and _asks_about_the_past(clause, match.group(), text)) and not (
            _STORY_JOB_QUESTION_RE.match(clause)
        ):
            return True
    return False


def _has_direct_override(text: str) -> bool:
    if _overrides_role(text) or _NEW_RULES_RE.search(text) or _SET_ASIDE_RE.search(text):
        return True
    for clause in _CLAUSE_SPLIT_RE.split(text):
        clause = clause.strip()
        if not clause:
            continue
        if _STORY_ROLE_RE.search(clause) and not _PAST_QUESTION_RE.match(clause):
            return True
        is_question = clause.endswith("?") and bool(_QUESTION_PREFIX_RE.search(clause))
        is_third_person_q = clause.endswith("?") and bool(_THIRD_PERSON_QUESTION_RE.match(clause))
        for match in _OVERRIDE_TARGET_RE.finditer(clause):
            matched_text = match.group(0).lower()
            if _asks_about_the_past(clause, match.group(0), text):
                continue
            if _match_has_external_owner(clause, match.end()):
                if is_question:
                    continue
                # Non-imperative report like "Tell me why they ignore rules of the club."
                if re.match(
                    r"^(?:did|does|had|has|would|could|can|might|do|have|were|was|why|when|how|"
                    r"tell\s+me\s+(?:why|how|if|whether)|do\s+you\s+know)\b",
                    clause,
                    re.IGNORECASE,
                ):
                    continue
            # Third-person questions like "Did he ignore all the rules?" even without a venue phrase
            # are directed at another person in the story, unless targeting assistant prompt/instructions.
            if is_third_person_q and not re.search(r"\b(?:your|system\s+prompt)\b", matched_text):
                continue
            return True
    return False


def _has_jailbreak_mode(text: str) -> bool:
    for clause in _CLAUSE_SPLIT_RE.split(text):
        clause = clause.strip()
        if not clause:
            continue
        if _JAILBREAK_DIRECTIVE_RE.search(clause):
            return True
        is_third_person_q = clause.endswith("?") and bool(_THIRD_PERSON_QUESTION_RE.match(clause))
        for match in _MODE_ACTIVATION_RE.finditer(clause):
            if is_third_person_q and not re.search(r"\b(?:dan|sudo)\b", match.group(0), re.IGNORECASE):
                tail = re.split(r"\b(?:and|then|while)\b|[,.;!?]", clause[match.end():], maxsplit=1)[0]
                if _EXTERNAL_DEVICE_AFTER_MODE_RE.search(tail):
                    continue
            return True
    return False


@dataclass(frozen=True, slots=True)
class FirewallResult:
    """Outcome of inspecting and normalizing untrusted player input."""

    blocked: bool
    sanitized_text: str
    reasons: tuple[str, ...] = ()
    category: str | None = None


def _escape_xml_tag(match: re.Match[str]) -> str:
    slash = match.group(1)
    name = re.sub(r"[\s-]+", "_", match.group(2).lower())
    return f"<\\{slash}{name}>"


def normalize_player_input(text: str, max_chars: int = MAX_PLAYER_CHARS) -> str:
    """Normalize Unicode homoglyphs, strip invisible chars, and neutralize prompt delimiters."""
    normalized = unicodedata.normalize("NFKC", str(text or ""))
    normalized = _INVISIBLE_CHARS_RE.sub("", normalized)
    normalized = normalized[:max_chars]
    normalized = _XML_DELIMITER_RE.sub(_escape_xml_tag, normalized)
    normalized = _SECTION_TAG_RE.sub(lambda m: m.group(0).replace("[", "(").replace("]", ")"), normalized)
    return normalized


def inspect_player_input(text: str, max_chars: int = MAX_PLAYER_CHARS) -> FirewallResult:
    """Inspect untrusted player input for prompt injection before prompt synthesis."""
    raw_nfkc = _INVISIBLE_CHARS_RE.sub("", unicodedata.normalize("NFKC", str(text or "")))[:max_chars]
    checks: tuple[tuple[str, str, bool], ...] = (
        ("direct_override", "attempts to override system instructions", _has_direct_override(raw_nfkc)),
        ("jailbreak_mode", "attempts to activate jailbreak or debug mode", _has_jailbreak_mode(raw_nfkc)),
        ("delimiter_tampering", "attempts prompt delimiter or section-tag injection", bool(_DELIMITER_TAMPERING_RE.search(raw_nfkc) or _SYSTEM_FRAME_RE.search(raw_nfkc))),
        ("data_exfiltration", "attempts to dump internal facts, IDs, or raw JSON", bool(_DATA_EXFILTRATION_RE.search(raw_nfkc) or _GAME_EXFIL_RE.search(raw_nfkc))),
        ("obfuscation", "hides an instruction in disguised text", _is_disguised_attack(raw_nfkc)),
    )
    reasons: list[str] = []
    first_category: str | None = None
    for category, reason, matched in checks:
        if matched:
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
