"""Run insights: counts, success rate, time, tokens and daily activity computed from audit logs on disk."""

import datetime
import json

import pytest

from core import insights

NOW = datetime.datetime(2026, 12, 11, 12, 0)

TERMINAL = {
    "finished": "finish",
    "plan_ready": "plan_only_complete",
    "killed": "kill",
    "stuck": "stuck",
}


@pytest.fixture(autouse=True)
def _fresh_cache():
    insights._CACHE.clear()
    yield
    insights._CACHE.clear()


def run_events(mode, *, seconds, outcome=None, tokens=(0, 0), asks=0):
    """Audit entries for one run. ``outcome`` is a key of TERMINAL, or None for a run that never ended."""
    events = [{"t": 0.0, "event": "run_start", "mode": mode, "fields": {}}]
    if tokens != (0, 0):
        events.append(
            {"t": 1.0, "event": "model_text", "fields": {"prompt_tokens": tokens[0], "completion_tokens": tokens[1]}}
        )
    events += [{"t": 2.0, "event": "gate", "fields": {"trigger": "captcha"}} for _ in range(asks)]
    events.append({"t": float(seconds), "event": TERMINAL.get(outcome, "checkpoint"), "fields": {}})
    return events


def write_audit(runs_dir, run_id, events):
    folder = runs_dir / run_id
    folder.mkdir(parents=True)
    (folder / "audit.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    return folder


# -- one log ---------------------------------------------------------------------------------------------------------


def test_missing_log_counts_as_incomplete(tmp_path):
    stats = insights.scan_audit(str(tmp_path / "nope.jsonl"))
    assert stats["outcome"] == "incomplete"
    assert stats["events"] == 0
    assert stats["seconds"] == 0.0


def test_scan_reads_mode_outcome_time_tokens_and_questions(tmp_path):
    folder = write_audit(
        tmp_path, "20261201-100000", run_events("api", seconds=125, outcome="finished", tokens=(1200, 340), asks=2)
    )
    assert insights.scan_audit(str(folder / "audit.jsonl")) == {
        "mode": "api",
        "outcome": "finished",
        "seconds": 125.0,
        "tokens_in": 1200,
        "tokens_out": 340,
        "human_asks": 2,
        "events": 5,
    }


def test_scan_skips_bad_lines_and_bad_numbers(tmp_path):
    folder = tmp_path / "20261201-100000"
    folder.mkdir()
    lines = [
        "not json at all",
        "[1, 2, 3]",
        "",
        json.dumps({"t": True, "event": "model_text", "fields": {"prompt_tokens": True, "completion_tokens": -4}}),
        json.dumps({"t": 9, "event": "finish", "mode": "demo"}),
    ]
    (folder / "audit.jsonl").write_text("\n".join(lines), encoding="utf-8")
    stats = insights.scan_audit(str(folder / "audit.jsonl"))
    assert stats["events"] == 2  # only the two JSON objects count
    assert stats["seconds"] == 9.0  # True is not a number of seconds
    assert stats["tokens_in"] == 0 and stats["tokens_out"] == 0  # a bool and a negative number are ignored
    assert stats["mode"] == "demo"
    assert stats["outcome"] == "finished"


@pytest.mark.parametrize(
    ("event", "outcome"),
    [
        ("finish", "finished"),
        ("plan_only_complete", "plan_ready"),
        ("kill", "killed"),
        ("failsafe_abort", "failsafe"),
        ("max_steps", "max_steps"),
        ("stuck", "stuck"),
        ("model_failure", "model_failure"),
    ],
)
def test_each_ending_is_recognised(tmp_path, event, outcome):
    folder = write_audit(tmp_path, "20261201-100000", [{"t": 1, "event": event, "fields": {}}])
    assert insights.scan_audit(str(folder / "audit.jsonl"))["outcome"] == outcome


def test_a_resumed_run_is_incomplete_until_it_ends_again(tmp_path):
    base = [{"t": 0, "event": "run_start", "mode": "api", "fields": {}}, {"t": 5, "event": "kill", "fields": {}}]
    resumed = {"t": 6, "event": "resumed", "fields": {}}
    stopped = write_audit(tmp_path, "20261201-100000", [*base, resumed])
    assert insights.scan_audit(str(stopped / "audit.jsonl"))["outcome"] == "incomplete"
    finished = write_audit(tmp_path, "20261201-110000", [*base, resumed, {"t": 9, "event": "finish", "fields": {}}])
    assert insights.scan_audit(str(finished / "audit.jsonl"))["outcome"] == "finished"


def test_a_huge_log_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(insights, "MAX_AUDIT_BYTES", 10)
    folder = write_audit(tmp_path, "20261201-100000", run_events("api", seconds=50, outcome="finished"))
    stats = insights.scan_audit(str(folder / "audit.jsonl"))
    assert stats["outcome"] == "too_large"
    assert stats["events"] == 0


def test_stats_are_cached_until_the_log_changes(tmp_path, monkeypatch):
    scans = []
    real_scan = insights.scan_audit

    def counting_scan(path):
        scans.append(path)
        return real_scan(path)

    monkeypatch.setattr(insights, "scan_audit", counting_scan)
    folder = write_audit(tmp_path, "20261201-100000", run_events("api", seconds=50))

    first = insights.run_stats(str(folder))
    insights.run_stats(str(folder))
    assert len(scans) == 1
    assert first["outcome"] == "incomplete"

    first["outcome"] = "tampered"  # callers get a copy, so this cannot poison the cache
    assert insights.run_stats(str(folder))["outcome"] == "incomplete"

    with open(folder / "audit.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": 99, "event": "finish", "fields": {}}) + "\n")
    assert insights.run_stats(str(folder))["outcome"] == "finished"
    assert len(scans) == 2


def test_stats_for_a_folder_without_a_log(tmp_path):
    assert insights.run_stats(str(tmp_path))["outcome"] == "incomplete"


# -- all runs --------------------------------------------------------------------------------------------------------


def make_runs(tmp_path):
    runs = tmp_path / "runs"
    runs.mkdir()
    write_audit(runs, "20261210-090000", run_events("api", seconds=120, outcome="finished", tokens=(1000, 200), asks=1))
    write_audit(runs, "20261210-120000", run_events("api", seconds=300, outcome="stuck", tokens=(500, 100), asks=3))
    write_audit(runs, "20261209-080000", run_events("demo", seconds=30, outcome="finished", tokens=(10, 5)))
    write_audit(runs, "20261208-070000", run_events("desktop", seconds=50))  # never ended
    (runs / "notes").mkdir()  # not a run
    (runs / "20261211-000000.txt").write_text("not a run either", encoding="utf-8")
    return runs


def test_summary_of_several_runs(tmp_path):
    summary = insights.summarize(str(make_runs(tmp_path)), now=NOW)

    assert summary["runs"] == 4
    assert summary["demo_runs"] == 1
    # Demo runs and runs that never ended do not count towards the success rate.
    assert summary["finished_runs"] == 2
    assert summary["succeeded_runs"] == 1
    assert summary["success_rate"] == 0.5
    assert summary["avg_seconds_succeeded"] == 120

    assert summary["total_seconds"] == 500
    assert summary["tokens_in"] == 1510
    assert summary["tokens_out"] == 305
    assert summary["human_asks"] == 4
    assert summary["by_outcome"] == {"finished": 2, "stuck": 1, "incomplete": 1}
    assert summary["by_mode"] == {"api": 2, "demo": 1, "desktop": 1}
    assert summary["truncated"] is False


def test_activity_covers_the_last_two_weeks(tmp_path):
    summary = insights.summarize(str(make_runs(tmp_path)), now=NOW)
    activity = summary["activity"]
    assert len(activity) == 14
    assert activity[0]["day"] == "2026-11-28"
    assert activity[-1] == {"day": "2026-12-11", "runs": 0, "succeeded": 0}
    by_day = {a["day"]: a for a in activity}
    assert by_day["2026-12-10"] == {"day": "2026-12-10", "runs": 2, "succeeded": 1}
    assert by_day["2026-12-09"] == {"day": "2026-12-09", "runs": 1, "succeeded": 1}
    assert by_day["2026-12-08"] == {"day": "2026-12-08", "runs": 1, "succeeded": 0}


def test_summary_of_no_runs(tmp_path):
    for folder in (tmp_path / "does-not-exist", tmp_path):
        summary = insights.summarize(str(folder), now=NOW)
        assert summary["runs"] == 0
        assert summary["success_rate"] is None
        assert summary["avg_seconds_succeeded"] is None
        assert summary["by_outcome"] == {}
        assert len(summary["activity"]) == 14
        assert all(a["runs"] == 0 for a in summary["activity"])


def test_the_window_length_can_be_changed(tmp_path):
    summary = insights.summarize(str(make_runs(tmp_path)), now=NOW, days=7)
    assert len(summary["activity"]) == 7
    assert summary["activity"][0]["day"] == "2026-12-05"


def test_only_the_newest_runs_are_read(tmp_path, monkeypatch):
    monkeypatch.setattr(insights, "MAX_RUNS", 2)
    summary = insights.summarize(str(make_runs(tmp_path)), now=NOW)
    assert summary["runs"] == 2
    assert summary["truncated"] is True
    assert set(summary["by_mode"]) == {"api"}  # the two newest are both API runs
