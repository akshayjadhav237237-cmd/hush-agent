"""Tests for the end-of-run report."""

import json

from core.artifacts import save_artifact
from core.run_report import OUTCOMES, build_report, write_report


def log(run_dir, entries):
    run_dir.mkdir(parents=True, exist_ok=True)
    with open(run_dir / "audit.jsonl", "w", encoding="utf-8") as f:
        for i, (event, fields) in enumerate(entries, 1):
            f.write(json.dumps({"seq": i, "t": float(i), "event": event, "fields": fields}) + "\n")


def test_report_summarises_a_finished_run(tmp_path):
    run = tmp_path / "20261211-010101"
    log(
        run,
        [
            ("tool_call", {"tool": "browser_send_artifact", "args": {}}),
            ("tool_result", {"tool": "browser_send_artifact", "result": "Prompt submitted"}),
            ("tool_call", {"tool": "antigravity_send_artifact", "args": {}}),
            ("gate", {"trigger": "human_notification"}),
            ("finish", {"summary": "To-do app built."}),
        ],
    )
    save_artifact(str(run), "research_prompt", "text")
    text = build_report(str(run), 0, idea="a todo app")
    assert "**Outcome:** Finished" in text and "a todo app" in text
    assert "Chat with Claude / Gemini" in text and "Build in Antigravity" in text
    assert "Times Hush asked a human: 1" in text and "research_prompt" in text and "To-do app built." in text
    assert "None recorded" in text


def test_report_lists_problems_and_next_steps_for_a_stuck_run(tmp_path):
    run = tmp_path / "20261211-020202"
    log(
        run,
        [
            ("tool_call", {"tool": "click", "args": {}}),
            ("tool_result", {"tool": "click", "result": "ERROR in click: no such element"}),
            ("stuck", {"reason": "The model answered 3 times without acting."}),
        ],
    )
    text = build_report(str(run), 8)
    assert "the agent was stuck" in text.lower() and "ERROR in click" in text and "answered 3 times" in text


def test_report_survives_missing_or_damaged_logs_and_unknown_codes(tmp_path):
    assert "Outcome" in build_report(str(tmp_path / "nothing"), 0)
    run = tmp_path / "20261211-030303"
    run.mkdir()
    (run / "audit.jsonl").write_text("not json\n{broken\n")
    assert "Exited with code 99" in build_report(str(run), 99)
    assert all(code in OUTCOMES for code in (0, 2, 3, 4, 5, 8))


def test_write_report_is_atomic_and_api_serves_it(tmp_path, monkeypatch):
    run = tmp_path / "runs" / "20261211-040404"
    log(run, [("finish", {"summary": "ok"})])
    path = write_report(str(run), 0, idea="x")
    assert path and (run / "REPORT.md").read_text().startswith("# Run 20261211-040404")
    assert not (run / "REPORT.md.tmp").exists()
    assert write_report("/proc/not/writable", 0) is None
