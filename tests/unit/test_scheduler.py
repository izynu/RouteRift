"""Unit tests for scheduler state, interval validation and systemd parsing."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from routerift.configuration import ConfigError
from routerift.scheduler import (
    ScheduleState,
    ScheduleStore,
    _parse_systemd_time,
    format_interval,
    validate_interval,
)


def test_format_interval():
    assert format_interval(900) == "15m"
    assert format_interval(3600) == "1h"
    assert format_interval(90) == "90s"


def test_validate_interval():
    assert validate_interval(60) == 60
    with pytest.raises(ConfigError):
        validate_interval(10)


def test_schedule_state_roundtrip(tmp_path):
    store = ScheduleStore(tmp_path / "s.json")
    state = ScheduleState(
        enabled=True,
        interval_seconds=600,
        last_run=datetime(2026, 12, 13, 10, 0, tzinfo=timezone.utc),
        last_outcome="SUCCESS",
        last_message="ok",
        next_run=datetime(2026, 12, 13, 10, 10, tzinfo=timezone.utc),
    )
    store.save(state)
    loaded = store.load()
    assert loaded.enabled is True
    assert loaded.interval_seconds == 600
    assert loaded.last_outcome == "SUCCESS"
    assert loaded.next_run is not None


def test_schedule_store_missing_file(tmp_path):
    store = ScheduleStore(tmp_path / "absent.json")
    state = store.load()
    assert state.enabled is False
    assert state.interval_seconds == 900


def test_parse_systemd_time():
    result = _parse_systemd_time("Sun 2026-12-13 14:00:00 UTC")
    assert result is not None and result.hour == 14
    assert _parse_systemd_time("n/a") is None
    assert _parse_systemd_time("") is None
