"""Field checks shared by the contracts and the JSON loaders (one copy of each message)."""

from __future__ import annotations

from typing import Any


def require_string(field_name: str, value: object) -> None:
    """``value`` must be a non-empty, non-whitespace string."""
    if not isinstance(value, str):
        raise TypeError(f"'{field_name}' must be a str, got {type(value).__name__}.")
    if not value.strip():
        raise ValueError(f"'{field_name}' must not be empty or whitespace.")


def require_optional_string(field_name: str, value: object) -> None:
    """``value`` must be ``None`` or a non-empty, non-whitespace string."""
    if value is None:
        return
    if not isinstance(value, str):
        raise TypeError(f"'{field_name}' must be a str or None, got {type(value).__name__}.")
    if not value.strip():
        raise ValueError(f"'{field_name}' must not be empty or whitespace when provided.")


def require_id_tuple(field_name: str, value: object, *, non_empty: bool = False) -> None:
    """``value`` must be a tuple of unique, non-blank string IDs."""
    if not isinstance(value, tuple):
        raise TypeError(f"'{field_name}' must be a tuple, got {type(value).__name__}.")
    if non_empty and not value:
        raise ValueError(f"'{field_name}' must not be empty.")
    seen: set[str] = set()
    for index, item in enumerate(value):
        require_string(f"{field_name}[{index}]", item)
        if item in seen:
            raise ValueError(f"'{field_name}' contains duplicate ID: {item!r}.")
        seen.add(item)


def reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """``json.loads`` hook: a repeated key would silently drop data, so refuse it."""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key!r}")
        result[key] = value
    return result
