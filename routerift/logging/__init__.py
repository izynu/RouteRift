"""Application and Tor-service log readers with a bounded in-memory ring."""

from __future__ import annotations

import logging
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
MAX_READ_BYTES = 512 * 1024


def configure(level: str = "info", log_dir: Path | None = None) -> logging.Logger:
    logger = logging.getLogger("routerift")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()
    logger.propagate = False

    if log_dir is not None:
        try:
            log_dir.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(log_dir / "routerift.log", encoding="utf-8")
            handler.setFormatter(logging.Formatter(LOG_FORMAT))
            logger.addHandler(handler)
        except OSError:
            pass
    return logger


def get_logger(name: str = "routerift") -> logging.Logger:
    return logging.getLogger(name)


def read_tail(path: Path, max_lines: int = 200, max_bytes: int = MAX_READ_BYTES) -> list[str]:
    """Read the last max_lines lines without loading the whole file."""
    if not path.exists():
        return []
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()  # drop partial first line
            data = fh.read()
        lines = data.decode("utf-8", errors="replace").splitlines()
        return lines[-max_lines:]
    except OSError:
        return []


class ActivityRing:
    """Bounded, thread-visible activity history for the UI."""

    def __init__(self, size: int = 200) -> None:
        self._items: deque[tuple[datetime, str, str]] = deque(maxlen=size)

    def add(self, level: str, message: str) -> None:
        self._items.append((datetime.now(timezone.utc), level, message))

    def recent(self, count: int = 50) -> list[tuple[datetime, str, str]]:
        items = list(self._items)
        return items[-count:]

    def extend(self, entries: Iterable[tuple[datetime, str, str]]) -> None:
        for entry in entries:
            self._items.append(entry)
