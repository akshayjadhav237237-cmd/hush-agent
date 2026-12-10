"""Tests for the anti-loop progress guard."""

from core.progress_guard import ProgressGuard, is_failure, project_signature


def test_idle_turns_escalate_then_abort():
    g = ProgressGuard(max_idle_turns=2, max_escalations=2)
    assert g.idle_turn().ok
    assert g.idle_turn().action == "escalate"
    assert g.idle_turn().ok
    assert g.idle_turn().action == "escalate"
    assert g.idle_turn().ok
    v = g.idle_turn()
    assert v.action == "abort" and "asked for help 2 times" in v.reason


def test_a_tool_call_resets_idle_count():
    g = ProgressGuard(max_idle_turns=2)
    g.idle_turn()
    g.tool_result("wait", "Waited 1s")
    assert g.idle_turn().ok  # counter started over


def test_repeated_failures_of_one_tool_escalate_but_other_tools_do_not_mix():
    g = ProgressGuard(max_consecutive_failures=3)
    assert g.tool_result("click", "ERROR in click: x").ok
    assert g.tool_result("paste_text", "BLOCKED: nope").ok
    assert g.tool_result("click", "ERROR in click: x").ok
    v = g.tool_result("click", "ERROR in click: x")
    assert v.action == "escalate" and "click" in v.reason


def test_success_resets_failure_streak():
    g = ProgressGuard(max_consecutive_failures=2)
    g.tool_result("click", "ERROR: a")
    g.tool_result("click", "Clicked (1,2)")
    assert g.tool_result("click", "ERROR: b").ok


def test_stall_without_progress_escalates_and_progress_resets_it():
    g = ProgressGuard(stall_steps=3)
    sig = (1, 1.0, 10)
    assert g.step_done(sig).ok and g.step_done(sig).ok
    assert g.step_done(sig).action == "escalate"
    g2 = ProgressGuard(stall_steps=3)
    g2.step_done(sig)
    g2.step_done(sig)
    g2.tool_result("save_artifact", "Saved research_prompt (10 chars)")
    assert g2.step_done(sig).ok  # progress tool reset the counter


def test_file_changes_count_as_progress():
    g = ProgressGuard(stall_steps=3)
    for i in range(6):
        assert g.step_done((i, float(i), i * 10)).ok  # something changes every step


def test_repeated_loop_alerts_end_the_run_without_asking_twice():
    g = ProgressGuard(max_loop_alerts=3)
    assert g.loop_alert().ok  # the loop breaker already asked the human
    assert g.loop_alert().ok
    v = g.loop_alert()
    assert v.action == "abort" and "3 times" in v.reason


def test_failure_detection_and_project_signature(tmp_path):
    assert is_failure("ERROR in x") and is_failure("  Blocked: y") and is_failure("Timed out waiting")
    assert not is_failure("Saved research_prompt") and not is_failure("Clicked (1,2)")
    assert project_signature(str(tmp_path)) == (0, 0.0, 0)
    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("ignored")
    count, newest, total = project_signature(str(tmp_path))
    assert count == 1 and total == 5 and newest > 0
    assert project_signature("/definitely/missing/folder") == (0, 0.0, 0)


def test_pipeline_notices_flag_a_stale_saved_pipeline():
    from core.pipeline import default_pipeline, pipeline_notices

    good = default_pipeline()
    assert pipeline_notices(good, real=True, custom_saved=False) == []
    assert "saved pipeline" in pipeline_notices(good, real=True, custom_saved=True)[0]

    stale = default_pipeline()
    for stage in stale["stages"]:
        stage["instructions"] = "Click the prompt box, paste the text and press Enter."
    notes = pipeline_notices(stale, real=True, custom_saved=True)
    assert any("never uses the browser" in n for n in notes)
    assert pipeline_notices(stale, real=False, custom_saved=False) == []  # demo mode does not need those tools
