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


def test_login_marker_roundtrip_and_stale_warning(tmp_path):
    import json
    import time

    from core.readiness import _login_check, login_marker_path, record_login

    assert _login_check(str(tmp_path)).status == "fail"
    record_login(str(tmp_path))
    fresh = _login_check(str(tmp_path))
    assert fresh.status == "pass" and "today" in fresh.detail
    with open(login_marker_path(str(tmp_path)), "w") as f:
        json.dump({"time": time.time() - 45 * 86400}, f)
    assert _login_check(str(tmp_path)).status == "warn"


def test_summary_counts_only_required_checks():
    from core.readiness import PASS, WARN, Check, summarize

    out = summarize([Check("a", "A", PASS), Check("b", "B", "fail"), Check("c", "C", WARN, required=False)])
    assert out["ready"] is False and out["missing"] == ["B"] and out["total"] == 2 and out["passed"] == 1


def test_report_counts_tokens(tmp_path):
    run = tmp_path / "20261212-070707"
    log(
        run,
        [
            ("model_text", {"text": "a", "prompt_tokens": 1200, "completion_tokens": 300}),
            ("model_text", {"text": "b", "prompt_tokens": 800}),
            ("finish", {"summary": "ok"}),
        ],
    )
    assert "Model tokens used: 2,000 in, 300 out" in build_report(str(run), 0)
    log(run, [("finish", {"summary": "ok"})])
    assert "tokens used: not recorded" in build_report(str(run), 0)


def test_exit_9_budget_cap_and_pricing_estimate(tmp_path):
    from core.run_report import build_report_html

    run = tmp_path / "20261224-090909"
    log(
        run,
        [
            ("model_text", {"text": "step 1", "prompt_tokens": 500_000, "completion_tokens": 100_000}),
            ("budget_warning", {"message": "Heads-up: 80% of the token limit for this run is used."}),
            ("budget_exceeded", {"reason": "The token limit for this run was reached (600000 of 600000)."}),
        ],
    )
    md_unpriced = build_report(str(run), 9, idea="budget demo", env={})
    assert "Stopped: usage limit reached (exit 9)" in md_unpriced
    assert "not configured" in md_unpriced
    assert "HUSH_PRICE_IN_PER_M" in md_unpriced
    assert "Heads-up: 80%" in md_unpriced
    assert "600000 of 600000" in md_unpriced

    # 0.5M * $2.00 + 0.1M * $10.00 = $2.0000
    env = {"HUSH_PRICE_IN_PER_M": "2.0", "HUSH_PRICE_OUT_PER_M": "10.0"}
    md_priced = build_report(str(run), 9, idea="budget demo", env=env)
    html_priced = build_report_html(str(run), 9, idea="budget demo", env=env)
    assert "$2.0000" in md_priced
    assert "at your configured prices" in md_priced
    assert "Model calls: 1" in md_priced
    assert "$2.0000" in html_priced
    assert "Exit code 9" in html_priced
    assert "badge-warn" in html_priced


def test_time_breakdown_and_user_interactions(tmp_path):
    from core.run_report import build_report_html

    run = tmp_path / "20261224-101010"
    run.mkdir()
    entries = [
        (1.0, "tool_call", {"tool": "list_files", "args": {}}),
        (10.0, "paused", {}),
        (25.0, "resumed_from_pause", {}),
        (30.0, "gate", {"trigger": "human_notification", "reason": "Pick SQLite or Postgres?"}),
        (45.0, "gate_halt", {"reason": "SQLite", "aborted": False}),
        (50.0, "escalation_prompted", {"target": "delete_file", "preview": "rm old.db"}),
        (55.0, "escalation_approved", {"target": "delete_file"}),
        (60.0, "human_note", {"text": "Keep the UI simple."}),
        (70.0, "finish", {"summary": "Done."}),
    ]
    with open(run / "audit.jsonl", "w", encoding="utf-8") as f:
        for i, (t, event, fields) in enumerate(entries, 1):
            f.write(json.dumps({"seq": i, "t": t, "event": event, "fields": fields}) + "\n")

    md = build_report(str(run), 0, idea="db app")
    html_out = build_report_html(str(run), 0, idea="db app")

    # Wall: 70 s; Wait: (25-10) + (45-30) + (55-50) = 15 + 15 + 5 = 35 s; Active: 35 s
    assert "Wall clock: 1m 10s" in md
    assert "Active time: 35 s" in md
    assert "Wait / paused time: 35 s" in md
    assert "Pick SQLite or Postgres?" in md
    assert "Escalation: delete_file" in md
    assert "Approved: delete_file" in md
    assert "Keep the UI simple." in md
    assert "Escalation: delete_file" in html_out
    assert "1m 10s" in html_out


def test_files_artifacts_and_safe_paths(tmp_path):
    run = tmp_path / "20261224-111111"
    proj = run / "project" / "src"
    proj.mkdir(parents=True)
    (proj / "app.py").write_text("print('hi')\n", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("secret outside", encoding="utf-8")
    # Symlink escaping run_dir must be ignored
    (proj / "escape.txt").symlink_to(outside)

    log(
        run,
        [
            ("tool_call", {"tool": "write_file", "args": {"path": "../evil.txt"}}),
            ("tool_call", {"tool": "write_file", "args": {"path": "/etc/passwd"}}),
            ("tool_call", {"tool": "write_file", "args": {"path": "src/app.py"}}),
            ("finish", {"summary": "Built app."}),
        ],
    )
    save_artifact(str(run), "build_prompt_1", "Build it")

    md = build_report(str(run), 0, idea="files demo")
    assert "`artifacts/build_prompt_1.txt` (8 B)" in md
    assert "`project/src/app.py`" in md
    assert "escape.txt" not in md
    assert "evil.txt" not in md
    assert "/etc/passwd" not in md


def test_html_is_self_contained_escaped_and_redacted(tmp_path):
    from core.run_report import build_report_html

    fake_secret = "npm_" + "A" * 24
    xss_idea = f'<script>alert("x")</script> token={fake_secret}'
    xss_summary = '<img src="x" onerror="alert(1)"> finished'

    run = tmp_path / "20261224-121212"
    log(
        run,
        [
            ("gate", {"trigger": "human_notification", "reason": f"<b>Check</b> {fake_secret}"}),
            ("tool_result", {"tool": "run_cmd", "result": f"ERROR: failed with {fake_secret} <svg onload=1>"}),
            ("finish", {"summary": xss_summary}),
        ],
    )

    md = build_report(str(run), 0, idea=xss_idea)
    html_out = build_report_html(str(run), 0, idea=xss_idea)

    # Secret redaction in both formats
    assert fake_secret not in md
    assert fake_secret not in html_out
    assert "[REDACTED]" in md
    assert "[REDACTED]" in html_out

    # Strict HTML escaping
    assert "<script>" not in html_out
    assert "&lt;script&gt;" in html_out
    assert '<img src="x"' not in html_out
    assert "&lt;img src=&quot;x&quot;" in html_out
    assert "<b>Check</b>" not in html_out
    assert "<svg onload=1>" not in html_out

    # Zero external requests, CSP, dark & light mode
    assert "Content-Security-Policy" in html_out
    assert "default-src 'none'" in html_out
    assert "prefers-color-scheme: dark" in html_out
    assert "http://" not in html_out
    assert "https://" not in html_out
    assert "<link " not in html_out.lower()
    assert "@import" not in html_out.lower()


def test_write_reports_writes_md_and_html_atomically(tmp_path):
    from core.run_report import write_report_html, write_reports

    run = tmp_path / "runs" / "20261224-131313"
    log(run, [("finish", {"summary": "all good"})])

    paths = write_reports(str(run), 0, idea="both formats", env={})
    assert paths["markdown"] == str(run / "REPORT.md")
    assert paths["html"] == str(run / "REPORT.html")
    assert (run / "REPORT.md").read_text(encoding="utf-8").startswith("# Run 20261224-131313")
    html_text = (run / "REPORT.html").read_text(encoding="utf-8")
    assert html_text.startswith("<!doctype html>")
    assert "all good" in html_text
    assert not (run / "REPORT.md.tmp").exists()
    assert not (run / "REPORT.html.tmp").exists()

    assert write_report_html("/proc/not/writable", 0) is None
    assert write_reports("/proc/not/writable", 0) == {"markdown": None, "html": None}


def test_html_empty_states(tmp_path):
    from core.run_report import build_report_html

    html_out = build_report_html(str(tmp_path / "missing-run"), 1)
    assert "Hush did not ask any questions or request approvals during this run." in html_out
    assert "No files or artifacts were saved for this run." in html_out
    assert "No problems logged during this run." in html_out
    assert "No tool calls were logged." in html_out

