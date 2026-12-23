"""Tests for core.scheduler."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core.scheduler import (
    is_in_quiet_hours,
    next_allowed_time,
    parse_hhmm,
    parse_quiet_window,
    parse_start_at,
    wait_until_allowed,
)


class _FakeClock:
    def __init__(self, start: datetime) -> None:
        self.now = start
        self.sleeps: list[float] = []

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += timedelta(seconds=seconds)


class _FakeKill:
    def __init__(self, *, kill_after_checks: int | None = None) -> None:
        self.checks = 0
        self.kill_after_checks = kill_after_checks
        self.killed = False

    def is_killed(self) -> bool:
        self.checks += 1
        if self.kill_after_checks is not None and self.checks >= self.kill_after_checks:
            self.killed = True
        return self.killed


# --- parse_hhmm ---


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("00:00", (0, 0)),
        ("07:05", (7, 5)),
        ("12:30", (12, 30)),
        ("23:59", (23, 59)),
        (" 09:15 ", (9, 15)),
    ],
)
def test_parse_hhmm_valid(raw: str, expected: tuple[int, int]) -> None:
    assert parse_hhmm(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "9:00",
        "09:5",
        "24:00",
        "23:60",
        "-1:00",
        "12:30:00",
        "noon",
        "ab:cd",
    ],
)
def test_parse_hhmm_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_hhmm(raw)


# --- parse_quiet_window ---


def test_parse_quiet_window_valid() -> None:
    assert parse_quiet_window("") is None
    assert parse_quiet_window("   ") is None
    assert parse_quiet_window("09:00-17:00") == ((9, 0), (17, 0))
    assert parse_quiet_window("22:00-07:00") == ((22, 0), (7, 0))
    assert parse_quiet_window(" 22:00 - 07:00 ") == ((22, 0), (7, 0))


@pytest.mark.parametrize(
    "raw",
    [
        "09:00",
        "09:00-17:00-18:00",
        "09:00-24:00",
        "9:00-17:00",
        "09:00-09:00",
        "22:00-22:00",
        "bad-input",
    ],
)
def test_parse_quiet_window_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_quiet_window(raw)


# --- parse_start_at ---


def test_parse_start_at_empty() -> None:
    assert parse_start_at("") is None
    assert parse_start_at("   ") is None


def test_parse_start_at_hhmm_future_today() -> None:
    now = datetime(2026, 12, 23, 10, 15, 30)
    assert parse_start_at("14:30", now=now) == datetime(2026, 12, 23, 14, 30, 0)


def test_parse_start_at_hhmm_past_tomorrow() -> None:
    now = datetime(2026, 12, 23, 14, 30, 0)
    assert parse_start_at("14:30", now=now) == datetime(2026, 12, 24, 14, 30, 0)
    assert parse_start_at("08:00", now=now) == datetime(2026, 12, 24, 8, 0, 0)


def test_parse_start_at_iso8601() -> None:
    assert parse_start_at("2026-12-25T09:00:00") == datetime(2026, 12, 25, 9, 0, 0)
    assert parse_start_at("2026-12-25T09:00:00Z") == datetime(
        2026, 12, 25, 9, 0, 0, tzinfo=timezone.utc
    )


@pytest.mark.parametrize("raw", ["garbage", "25:00", "2026-13-40T99:00:00"])
def test_parse_start_at_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_start_at(raw, now=datetime(2026, 12, 23, 10, 0))


# --- is_in_quiet_hours ---


@pytest.mark.parametrize(
    "hour, minute, expected",
    [
        (8, 59, False),
        (9, 0, True),
        (12, 30, True),
        (16, 59, True),
        (17, 0, False),
        (20, 0, False),
    ],
)
def test_is_in_quiet_hours_same_day(hour: int, minute: int, expected: bool) -> None:
    window = ((9, 0), (17, 0))
    assert is_in_quiet_hours(datetime(2026, 12, 23, hour, minute), window) is expected


@pytest.mark.parametrize(
    "hour, minute, expected",
    [
        (21, 59, False),
        (22, 0, True),
        (23, 30, True),
        (0, 0, True),
        (6, 59, True),
        (7, 0, False),
        (12, 0, False),
    ],
)
def test_is_in_quiet_hours_overnight(hour: int, minute: int, expected: bool) -> None:
    window = ((22, 0), (7, 0))
    assert is_in_quiet_hours(datetime(2026, 12, 23, hour, minute), window) is expected


def test_is_in_quiet_hours_none() -> None:
    assert is_in_quiet_hours(datetime(2026, 12, 23, 23, 0), None) is False


# --- next_allowed_time ---


def test_next_allowed_time_combined() -> None:
    overnight = ((22, 0), (7, 0))
    same_day = ((9, 0), (17, 0))

    # Already allowed with no constraints
    now = datetime(2026, 12, 23, 12, 0)
    assert next_allowed_time(now) == now

    # Future start_at outside quiet hours
    start = datetime(2026, 12, 23, 19, 0)
    assert next_allowed_time(now, start_at=start, quiet_window=overnight) == start

    # Future start_at that lands inside overnight quiet window -> pushed to 07:00 next day
    start_quiet = datetime(2026, 12, 23, 23, 30)
    assert next_allowed_time(now, start_at=start_quiet, quiet_window=overnight) == datetime(
        2026, 12, 24, 7, 0
    )

    # Already inside early-morning half of overnight quiet window -> pushed to 07:00 same day
    early = datetime(2026, 12, 23, 3, 15)
    assert next_allowed_time(early, quiet_window=overnight) == datetime(2026, 12, 23, 7, 0)

    # Past start_at inside same-day quiet window -> pushed to 17:00 same day
    past_start = datetime(2026, 12, 23, 8, 0)
    assert next_allowed_time(now, start_at=past_start, quiet_window=same_day) == datetime(
        2026, 12, 23, 17, 0
    )


# --- wait_until_allowed ---


def test_wait_until_allowed_immediate_ready() -> None:
    clock = _FakeClock(datetime(2026, 12, 23, 12, 0, 0))
    result = wait_until_allowed(
        start_at=datetime(2026, 12, 23, 11, 0, 0),
        quiet_window=((22, 0), (7, 0)),
        now_fn=clock,
        sleep_fn=clock.sleep,
    )
    assert result == {"ok": True, "reason": "ready", "waited_s": 0.0}
    assert clock.sleeps == []


def test_wait_until_allowed_waits_across_quiet_window() -> None:
    clock = _FakeClock(datetime(2026, 12, 23, 6, 59, 57))
    ticks: list[float] = []
    result = wait_until_allowed(
        quiet_window=((22, 0), (7, 0)),
        now_fn=clock,
        sleep_fn=clock.sleep,
        chunk_s=1.0,
        on_tick=ticks.append,
    )
    assert result["ok"] is True
    assert result["reason"] == "ready"
    assert result["waited_s"] == pytest.approx(3.0)
    assert clock.sleeps == [1.0, 1.0, 1.0]
    assert ticks == [1.0, 2.0, 3.0]
    assert clock.now == datetime(2026, 12, 23, 7, 0, 0)


def test_wait_until_allowed_clamps_chunk_to_one_second() -> None:
    clock = _FakeClock(datetime(2026, 12, 23, 12, 0, 0))
    result = wait_until_allowed(
        start_at=datetime(2026, 12, 23, 12, 0, 3),
        now_fn=clock,
        sleep_fn=clock.sleep,
        chunk_s=10.0,
    )
    assert result["ok"] is True
    assert clock.sleeps == [1.0, 1.0, 1.0]


def test_wait_until_allowed_aborts_on_kill_switch() -> None:
    clock = _FakeClock(datetime(2026, 12, 23, 22, 0, 0))
    kill = _FakeKill(kill_after_checks=3)
    result = wait_until_allowed(
        quiet_window=((22, 0), (7, 0)),
        kill=kill,
        now_fn=clock,
        sleep_fn=clock.sleep,
        chunk_s=0.5,
    )
    assert result["ok"] is False
    assert result["reason"] == "killed"
    assert result["waited_s"] == pytest.approx(1.0)
    assert clock.sleeps == [0.5, 0.5]
