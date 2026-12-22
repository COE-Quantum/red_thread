"""Red Thread backend entry point.

Run from the ``backend/`` directory::

    uvicorn main:app --host 127.0.0.1 --port 8000      # or: python main.py

All configuration comes from environment variables (see ``backend/.env.example``).
"""

from __future__ import annotations

import os
from pathlib import Path

from api.app import create_app
from api.config import Settings
from api.observability import init_sentry


def _load_env_file() -> None:
    """Load backend/.env defaults when launching via python main.py or uvicorn main:app."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key:
            os.environ.setdefault(key, value.strip())


_load_env_file()
init_sentry()  # before create_app(), so a case that fails to load is reported
app = create_app()

if __name__ == "__main__":
    import uvicorn

    settings = Settings.from_env()
    uvicorn.run("main:app", host=settings.host, port=settings.port, log_level=settings.log_level.lower())
