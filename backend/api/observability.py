"""Optional Sentry reporting: errors, logs and performance traces.

Off unless ``SENTRY_DSN`` is set. Player questions, prompts, hidden facts and session IDs must
never leave the machine, so request bodies and local variables are not collected, and every
event, log and span is scrubbed before it is sent.
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration, ignore_logger

from .config import SERVICE_NAME, _read_number

__all__ = ["init_sentry"]

_SESSION_PATH = re.compile(r"(/sessions/)[^/?#\s\"']+")
_HEALTH_ROUTE = re.compile(r".*/health(?:/ready)?")


def init_sentry(env: Mapping[str, str] | None = None, **overrides: Any) -> bool:
    """Start Sentry from ``SENTRY_*`` variables. Returns whether it is running.

    Called by ``main.py`` only, so building an app in a test never sends anything.
    ``overrides`` replace SDK options (tests supply a fake transport).
    """
    env = os.environ if env is None else env
    dsn = env.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    if sentry_sdk.is_initialized():  # `python main.py` imports this app twice
        return True
    rate = _read_number(env, "SENTRY_TRACES_SAMPLE_RATE", 1.0, 0.0)
    if rate > 1:
        raise ValueError(f"SENTRY_TRACES_SAMPLE_RATE must be at most 1, got {rate}.")

    options: dict[str, Any] = {
        "dsn": dsn,
        "environment": env.get("SENTRY_ENVIRONMENT", "").strip() or "development",
        "server_name": SERVICE_NAME,  # instead of the computer's name
        "integrations": [LoggingIntegration(level=logging.INFO, event_level=logging.ERROR)],
        "traces_sample_rate": rate,
        # A rate of 0 alone would still trace requests the browser decided to trace.
        "traces_sampler": None if rate else (lambda _context: 0.0),
        "ignore_spans": [_HEALTH_ROUTE],
        "trace_propagation_targets": [],  # the model server does not need trace headers
        "data_collection": {
            "user_info": False,
            "http_bodies": [],
            "stack_frame_variables": False,
        },
        "before_send": _scrub_event,
        "before_send_log": lambda log, _hint: _scrub(log),
        "before_send_span": lambda span, _hint: _scrub(span),
    }
    ignore_logger("uvicorn.access")  # repeats every line of redthread.api.access
    sentry_sdk.init(**{**options, **overrides})
    return True


def _scrub_event(event: dict[str, Any], hint: dict[str, Any]) -> dict[str, Any] | None:
    if _is_dropped_connection(hint):
        return None
    for exc in (event.get("exception") or {}).get("values") or ():
        # Pydantic and FastAPI quote the rejected value in these.
        if exc.get("type") in ("ValidationError", "ResponseValidationError"):
            exc["value"] = "[Filtered]"
    return _scrub(event)


def _is_dropped_connection(hint: dict[str, Any]) -> bool:
    """Windows only: asyncio logs an error when a client disconnects abruptly (WinError 10054)."""
    record = hint.get("log_record")
    return (
        record is not None
        and record.name == "asyncio"
        and isinstance((hint.get("exc_info") or (None, None))[1], ConnectionResetError)
        and "_call_connection_lost" in record.getMessage()
    )


def _scrub(value: Any) -> Any:
    """Copy ``value`` with the session ID in every URL or path replaced."""
    if isinstance(value, str):
        return _SESSION_PATH.sub(r"\1[id]", value)
    if isinstance(value, dict):
        return {key: _scrub(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_scrub(item) for item in value]
    return value
