"""File logging for the server process (Sprint 9 polish).

Log file lives next to the DB: <data_dir>/logs/beastmatch.log (rotating).
Configured once per resolved log path; safe to call from every
create_app() (tests create many apps).
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def configure_logging(db_path: str | Path) -> Path:
    log_path = Path(db_path).parent / "logs" / "beastmatch.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger("beastmatch")
    root.setLevel(logging.INFO)
    resolved = str(log_path.resolve())
    for handler in root.handlers:
        if isinstance(handler, RotatingFileHandler) and getattr(handler, "baseFilename", "") == resolved:
            return log_path
    handler = RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    root.addHandler(handler)
    root.propagate = False
    return log_path
