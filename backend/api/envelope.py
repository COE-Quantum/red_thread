"""Response envelope and JSON serialization.

Every response, success or failure, has the same shape::

    {"request_id", "success", "data", "error": {"code","message","details","schema_version"},
     "schema_version"}
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any

from fastapi.responses import JSONResponse
from pydantic import BaseModel

SCHEMA_VERSION = "1.0"

__all__ = ["to_jsonable", "success", "failure", "success_body", "failure_body"]


def to_jsonable(value: Any) -> Any:
    """Convert contracts, pydantic models, enums, tuples and datetimes into JSON types."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, Enum):
        return to_jsonable(value.value)
    if is_dataclass(value) and not isinstance(value, type):
        return {item.name: to_jsonable(getattr(value, item.name)) for item in fields(value)}
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (set, frozenset)):
        return [to_jsonable(item) for item in sorted(value, key=str)]
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    raise TypeError(f"Value of type {type(value).__name__} is not JSON serializable.")


def _envelope(request_id: str, data: Any, error: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "success": error is None,
        "data": None if error is not None else to_jsonable(data),
        "error": error,
        "schema_version": SCHEMA_VERSION,
    }


def success_body(request_id: str, data: Any) -> dict[str, Any]:
    return _envelope(request_id, data, None)


def failure_body(
    request_id: str, code: str, message: str, details: tuple[str, ...] | list[str] = ()
) -> dict[str, Any]:
    # Details are trimmed, blank ones dropped and duplicates removed (order kept).
    cleaned = list(dict.fromkeys(item.strip() for item in details if item and item.strip()))
    error = {"code": code, "message": message, "details": cleaned, "schema_version": SCHEMA_VERSION}
    return _envelope(request_id, None, error)


def success(
    request_id: str,
    data: Any,
    status_code: int = 200,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        success_body(request_id, data), status_code=status_code, headers=dict(headers or {})
    )


def failure(
    request_id: str,
    status_code: int,
    code: str,
    message: str,
    details: tuple[str, ...] | list[str] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        failure_body(request_id, code, message, details),
        status_code=status_code,
        headers=dict(headers or {}),
    )
