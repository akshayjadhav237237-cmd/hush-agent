"""Visible cursor and control window: state file, controls, notifier answers, glide, rendering and logic."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from PIL import Image

from core import control_files, overlay_launch, overlay_state
from core.desktop_tools import DesktopTools
from core.notify import Notifier, is_yes_no_question
from core.overlay_app import flatten, pick_corner
from core.overlay_glass import BarModel, bar_size, render_bar, wrap_text
from core.overlay_logic import OverlayLogic, format_elapsed, format_tokens, usage_summary
from core.overlay_sprites import (
    CANVAS,
    CursorAnimator,
    SpriteRenderer,
    mood_and_bubble,
    preview_sheet,
)
from core.overlay_state import StatusPublisher, describe_action, is_stale, read_state
from core.overlay_win32 import premultiplied_bgra

# -- status file -----------------------------------------------------------------------------------------------


def test_publisher_writes_state_and_cursor_events(tmp_path: Path) -> None:
    pub = StatusPublisher(str(tmp_path), idea="  build   a todo app ", max_steps=40)
    pub.start()
    try:
        pub.action("browser_send_prompt", {"app": "gemini", "prompt": "SECRET PROMPT TEXT"}, step=3)
        pub.cursor_to(640, 360, "click", 0.5)
        state = read_state(str(tmp_path))
    finally:
        pub.close()
    assert state is not None
    assert state["idea"] == "build a todo app"
    assert state["status"] == "Typing the prompt (Gemini)"
    assert state["kind"] == "type"
    assert state["step"] == 3 and state["max_steps"] == 40
    assert state["cursor"]["x"] == 640 and state["cursor"]["kind"] == "click" and state["cursor"]["duration"] == 0.5
    assert "SECRET PROMPT TEXT" not in json.dumps(state)  # typed text never goes into the window state


def test_cursor_seq_increases_so_the_overlay_notices_repeat_clicks(tmp_path: Path) -> None:
    pub = StatusPublisher(str(tmp_path))
    pub.cursor_to(10, 10, "click")
    first = read_state(str(tmp_path))["cursor"]["seq"]  # type: ignore[index]
    pub.cursor_to(10, 10, "click")
    assert read_state(str(tmp_path))["cursor"]["seq"] == first + 1  # type: ignore[index]


def test_question_finish_and_staleness(tmp_path: Path) -> None:
    now = [1000.0]
    pub = StatusPublisher(str(tmp_path), clock=lambda: now[0])
    pub.set_question("Approve? (yes/no)", yes_no=True)
    state = read_state(str(tmp_path))
    assert state is not None and state["question"]["yes_no"] is True
    pub.clear_question()
    assert read_state(str(tmp_path))["question"] is None  # type: ignore[index]
    assert not is_stale(read_state(str(tmp_path)), now=1005.0)
    assert is_stale(read_state(str(tmp_path)), now=1000.0 + overlay_state.STALE_AFTER_SECONDS + 1)
    pub.finish(0)
    done = read_state(str(tmp_path))
    assert done is not None and done["finished"] and not is_stale(done, now=99999.0)
    assert is_stale(None)


def test_publisher_never_raises_on_unwritable_folder(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    pub = StatusPublisher(str(blocker / "sub"))  # a file where a folder is needed
    pub.update(status="still fine")
    pub.cursor_to(1, 2)
    pub.close()


def test_heartbeat_keeps_the_state_fresh(tmp_path: Path) -> None:
    pub = StatusPublisher(str(tmp_path))
    pub.start()
    try:
        before = read_state(str(tmp_path))["heartbeat"]  # type: ignore[index]
        time.sleep(overlay_state.HEARTBEAT_SECONDS + 0.4)
        assert read_state(str(tmp_path))["heartbeat"] > before  # type: ignore[index]
    finally:
        pub.close()


@pytest.mark.parametrize(
    ("tool", "args", "expected"),
    [
        ("click", {}, "Clicking"),
        ("focus_window", {"title_contains": "Antigravity"}, "Switching to Antigravity"),
        ("browser_wait_done", {"app": "claude"}, "Waiting for the answer (Claude)"),
        ("press_keys", {"keys": "ctrl+v"}, "Pressing ctrl+v"),
        ("some_new_tool", {}, "Working"),
    ],
)
def test_describe_action(tool: str, args: dict[str, Any], expected: str) -> None:
    assert describe_action(tool, args) == expected


# -- controls --------------------------------------------------------------------------------------------------


def test_stop_file_triggers_the_kill_callback(tmp_path: Path) -> None:
    fired = threading.Event()
    control_files.request_stop(str(tmp_path))  # a leftover from before must not stop a fresh start
    done = control_files.watch_for_stop(str(tmp_path), fired.set, poll_seconds=0.05)
    try:
        time.sleep(0.2)
        assert not fired.is_set()
        control_files.request_stop(str(tmp_path))
        assert fired.wait(2.0)
    finally:
        done.set()


def test_answer_roundtrip_and_clear(tmp_path: Path) -> None:
    run = str(tmp_path)
    assert control_files.pop_answer(run) is None
    assert control_files.push_answer(run, "  yes  ") is True
    assert control_files.pop_answer(run) == "yes"
    assert control_files.pop_answer(run) is None
    assert control_files.push_answer(run, "   ") is False
    control_files.push_answer(run, "old")
    control_files.clear_answer(run)
    assert control_files.pop_answer(run) is None


# -- notifier: answers from the overlay (and later a phone) -----------------------------------------------------


def test_is_yes_no_question() -> None:
    assert is_yes_no_question("Approve proceeding? (yes/no)")
    assert is_yes_no_question("Has it completed? [y/N]: ")
    assert not is_yes_no_question("What should the app be called?")
    assert not is_yes_no_question(None)


def test_ask_human_takes_an_answer_from_another_source_and_announces_it() -> None:
    seen: list[Any] = []
    replies = iter([None, None, "yes"])
    block = threading.Event()
    notifier = Notifier(input_fn=lambda: (block.wait(5), "stdin")[1], prompt_timeout_seconds=5.0, chunk_seconds=0.05)
    notifier.answer_sources.append(lambda: next(replies, None))
    notifier.on_question = lambda text, yn: seen.append(("q", text, yn))
    notifier.on_answered = lambda: seen.append(("done",))
    try:
        out = notifier.ask_human("Approve? (yes/no)")
    finally:
        block.set()
    assert out == "Human replied: yes"
    assert seen == [("q", "Approve? (yes/no)", True), ("done",)]


def test_a_broken_answer_source_does_not_break_the_question() -> None:
    def boom() -> str | None:
        raise RuntimeError("down")

    notifier = Notifier(input_fn=lambda: "typed", prompt_timeout_seconds=3.0, chunk_seconds=0.05)
    notifier.answer_sources.append(boom)
    notifier.on_question = MagicMock(side_effect=RuntimeError("view broke"))
    assert notifier.ask_human("Anything?") == "Human replied: typed"


# -- glide + cursor hook on the desktop tools --------------------------------------------------------------------


def _tools(**kw: Any) -> tuple[DesktopTools, MagicMock]:
    pya = MagicMock()
    pya.position.return_value = (0, 0)
    pya.easeInOutQuad = object()
    tools = DesktopTools(pyautogui=pya, pyperclip=False, gw=MagicMock(), webbrowser=MagicMock(), sleep=lambda s: None)
    for key, value in kw.items():
        setattr(tools, key, value)
    return tools, pya


def test_click_without_overlay_is_a_plain_click() -> None:
    tools, pya = _tools()
    tools.click_physical(100, 200)
    pya.click.assert_called_once_with(100, 200)
    pya.moveTo.assert_not_called()


def test_click_with_overlay_reports_the_target_and_glides_first() -> None:
    calls: list[tuple[Any, ...]] = []
    tools, pya = _tools(cursor_hook=lambda *a: calls.append(a), glide=True)
    tools.click_physical(1000, 500)
    assert calls and calls[0][:3] == (1000, 500, "click") and 0.25 <= calls[0][3] <= 0.8
    pya.moveTo.assert_called_once()
    assert pya.moveTo.call_args.args == (1000, 500)
    names = [c[0] for c in pya.method_calls]
    assert names.index("moveTo") < names.index("click")


def test_a_failing_cursor_hook_never_blocks_the_click() -> None:
    tools, pya = _tools(cursor_hook=MagicMock(side_effect=RuntimeError("view")), glide=True)
    tools.click_physical(5, 5)
    pya.click.assert_called_once_with(5, 5)


# -- sprites ---------------------------------------------------------------------------------------------------


def test_sprite_frames_are_transparent_images_of_the_expected_size() -> None:
    r = SpriteRenderer(1.0)
    frame = r.frame(overlay_frame_state("click", "type"))
    assert frame.size == (CANVAS, CANVAS) and frame.mode == "RGBA"
    hx, hy = r.hotspot
    assert frame.getpixel((2, 2))[3] == 0  # corners are see-through
    assert frame.getchannel("A").getbbox() is not None  # and something is drawn
    assert hx < CANVAS and hy < CANVAS


def overlay_frame_state(mood: str, bubble: str | None) -> Any:
    from core.overlay_sprites import CursorFrameState

    return CursorFrameState(mood=mood, bubble=bubble, ring=0.4, trail=[(-20.0, -10.0, 0.8)])


def test_every_mood_and_bubble_renders() -> None:
    sheet = preview_sheet(1.0)
    assert sheet.size[0] > 800


def test_mood_and_bubble_choices() -> None:
    assert mood_and_bubble("type", paused=False, asking=False, finished=False) == ("happy", "type")
    assert mood_and_bubble("move", paused=True, asking=False, finished=False)[0] == "sleep"
    assert mood_and_bubble("move", paused=False, asking=True, finished=False)[1] == "ask"
    assert mood_and_bubble("move", paused=False, asking=False, finished=True)[1] == "done"
    assert mood_and_bubble("move", paused=False, asking=False, finished=False) == ("happy", None)


def test_cursor_animator_glides_to_the_target_and_taps_when_it_arrives() -> None:
    anim = CursorAnimator(100.0, 100.0)
    anim.set_mode("happy", None, True)
    anim.set_target(100.0, 100.0, "move", seq=0)
    anim.step(0.016)
    anim.set_target(900.0, 500.0, "click", seq=1, duration=0.5)
    positions = []
    for _ in range(120):
        anim.step(0.016)
        positions.append(anim.x)
    assert positions == sorted(positions)  # one smooth move, no backtracking
    assert abs(anim.x - 900.0) < 10 and abs(anim.y - 500.0) < 10
    assert anim.opacity > 0.9
    assert anim.ring_started is not None  # the tap ripple started on arrival
    # the same event again changes nothing
    anim.set_target(10.0, 10.0, "click", seq=1)
    assert anim.tx == 900.0


def test_cursor_first_target_appears_in_place() -> None:
    anim = CursorAnimator()
    anim.set_target(700.0, 400.0, "move", seq=0)
    assert (anim.x, anim.y) == (700.0, 400.0)


def test_cursor_fades_out_when_hidden() -> None:
    anim = CursorAnimator(5.0, 5.0)
    anim.set_mode("happy", None, True)
    for _ in range(40):
        anim.step(0.016)
    anim.set_mode("happy", None, False)
    for _ in range(80):
        anim.step(0.016)
    assert anim.opacity < 0.05


# -- glass window ------------------------------------------------------------------------------------------------


def test_bar_has_the_right_buttons_for_each_mode() -> None:
    def names(model: BarModel) -> set[str]:
        return set(render_bar(model)[1].regions)

    assert {"pause", "stop", "send", "input", "collapse"} <= names(BarModel(mode="running", status="x"))
    assert {"resume", "stop"} <= names(BarModel(mode="paused", status="x"))
    assert {"yes", "no"} <= names(BarModel(mode="asking", question="Ok? (yes/no)", yes_no=True))
    asking_free = names(BarModel(mode="asking", question="What name?"))
    assert "yes" not in asking_free and "input" in asking_free
    assert "close" in names(BarModel(mode="done", status="Finished")) and "input" not in names(
        BarModel(mode="done", status="Finished")
    )
    assert names(BarModel(mode="idle")) >= {"input", "send"}
    assert set(render_bar(BarModel(collapsed=True, status="Working"))[1].regions) == {"expand"}


def test_bar_hit_testing_and_input_colours() -> None:
    img, layout = render_bar(BarModel(mode="running", status="Typing", detail="Step 1 of 9", progress=0.1))
    x0, y0, x1, y1 = layout.regions["pause"]
    assert layout.hit((x0 + x1) / 2, (y0 + y1) / 2) == "pause"
    assert layout.hit(1, 1) is None
    assert layout.input_rect is not None and len(layout.input_bg) == 3
    assert (
        img.size
        == layout.size
        == bar_size(BarModel(mode="running", status="Typing", detail="Step 1 of 9", progress=0.1))
    )


def test_bar_grows_for_a_long_question_and_stays_inside_the_screen_width() -> None:
    short = bar_size(BarModel(mode="asking", question="Ok? (yes/no)", yes_no=True))
    long = bar_size(BarModel(mode="asking", question="word " * 200, yes_no=True))
    assert long[0] == short[0] and long[1] >= short[1]


def test_bar_scales_for_high_dpi() -> None:
    small = bar_size(BarModel(mode="running", status="x"), 1.0)
    big = bar_size(BarModel(mode="running", status="x"), 1.5)
    assert big[0] == int(round(small[0] * 1.5))


def test_bar_uses_the_screen_behind_it_when_given_one() -> None:
    bright = Image.new("RGB", (432, 200), (250, 250, 250))
    dark = Image.new("RGB", (432, 200), (10, 10, 20))
    model = BarModel(mode="running", status="x")
    img_b, lay_b = render_bar(model, 1.0, bright)
    img_d, lay_d = render_bar(model, 1.0, dark)
    assert lay_b.input_fg != lay_d.input_fg  # dark text on light glass, light text on dark glass
    assert img_b.getpixel((200, 100)) != img_d.getpixel((200, 100))


def test_wrap_text_shortens_with_an_ellipsis() -> None:
    from core.overlay_sprites import find_font

    font = find_font(13)
    lines = wrap_text("alpha beta gamma delta " * 30, font, 300, 3)
    assert len(lines) == 3 and lines[-1].endswith("...")
    assert wrap_text("hello world", font, 300, 3) == ["hello world"]


def test_flatten_blends_the_glass_into_the_real_backdrop() -> None:
    glass = Image.new("RGBA", (20, 20), (255, 255, 255, 0))
    glass.putpixel((10, 10), (255, 0, 0, 255))
    backdrop = Image.new("RGB", (20, 20), (0, 0, 255))
    out = flatten(glass, backdrop)
    assert out.mode == "RGB" and out.getpixel((1, 1)) == (0, 0, 255) and out.getpixel((10, 10)) == (255, 0, 0)


def test_window_dodges_the_agents_click() -> None:
    work = (0, 0, 1920, 1000)
    size = (432, 190)
    assert pick_corner(work, size, None, "br") == "br"
    assert pick_corner(work, size, (200, 200), "br") == "br"  # far away: stay
    assert pick_corner(work, size, (1700, 900), "br") != "br"  # about to click under it: move
    assert pick_corner(work, size, (1700, 900), "br") in {"bl", "tr", "tl"}


def test_premultiplied_bgra_layout() -> None:
    img = Image.new("RGBA", (1, 1), (200, 100, 50, 128))
    b, g, r, a = premultiplied_bgra(img)
    assert a == 128 and r == pytest.approx(200 * 128 / 255, abs=2) and b == pytest.approx(50 * 128 / 255, abs=2)
    assert g == pytest.approx(100 * 128 / 255, abs=2)


# -- window logic ------------------------------------------------------------------------------------------------


def test_formatters() -> None:
    assert format_elapsed(75) == "1:15" and format_elapsed(3725) == "1:02:05" and format_elapsed(-3) == "0:00"
    assert format_tokens(950) == "950" and format_tokens(18_200) == "18.2k" and format_tokens(2_400_000) == "2.4M"
    assert usage_summary(None) == ""
    chip = usage_summary({"prompt_tokens": 9000, "completion_tokens": 1000, "calls": 12, "token_limit": 20000})
    assert chip == "10.0k tokens · 12 calls · 50% of limit"


def _logic(tmp_path: Path, now: list[float] | None = None) -> tuple[OverlayLogic, StatusPublisher]:
    clock_value = now if now is not None else [time.time()]
    pub = StatusPublisher(str(tmp_path), idea="x", max_steps=20, clock=lambda: clock_value[0])
    pub.update(status="Clicking", step=5)
    logic = OverlayLogic(str(tmp_path), clock=lambda: clock_value[0])
    logic.refresh()
    return logic, pub


def test_modes_follow_the_state(tmp_path: Path) -> None:
    now = [time.time()]
    logic, pub = _logic(tmp_path, now)
    assert logic.mode() == "running"
    model = logic.bar_model()
    assert model.status == "Clicking" and "Step 5 of 20" in model.detail and model.progress == 0.25
    control_files.set_paused(str(tmp_path), True)
    assert logic.mode() == "paused" and logic.bar_model().status == "Pausing after this step..."
    pub.update(paused=True, status="Paused. You are in control.")
    logic.refresh()
    assert logic.bar_model().status == "Paused. You are in control."
    control_files.set_paused(str(tmp_path), False)
    pub.update(paused=False)
    pub.set_question("Ok? (yes/no)", yes_no=True)
    logic.refresh()
    assert logic.mode() == "asking" and logic.bar_model().yes_no
    pub.clear_question()
    pub.finish(0)
    logic.refresh()
    assert logic.mode() == "done" and logic.bar_model().status == "Finished"
    pub.finish(3)
    logic.refresh()
    assert logic.mode() == "stopped"


def test_a_dead_run_is_reported_not_shown_as_running(tmp_path: Path) -> None:
    now = [time.time()]
    logic, _pub = _logic(tmp_path, now)
    now[0] += overlay_state.STALE_AFTER_SECONDS + 5
    assert logic.mode() == "stopped" and logic.bar_model().status == "Lost contact with Hush"
    assert logic.should_exit()


def test_buttons_write_the_control_files(tmp_path: Path) -> None:
    logic, pub = _logic(tmp_path)
    run = str(tmp_path)
    logic.act("pause")
    assert control_files.is_paused(run)
    logic.act("resume")
    assert not control_files.is_paused(run)
    assert logic.act("send", "  use sqlite  ") is None
    assert control_files.pop_notes(run) == ["use sqlite"]
    pub.set_question("Ok? (yes/no)", yes_no=True)
    logic.refresh()
    logic.act("yes")
    assert control_files.pop_answer(run) == "yes"
    logic.act("send", "my own answer")
    assert control_files.pop_answer(run) == "my own answer"
    logic.act("stop")
    assert control_files.stop_requested(run)
    assert logic.act("close") == "quit"


def test_collapse_toggles_and_empty_send_does_nothing(tmp_path: Path) -> None:
    logic, _pub = _logic(tmp_path)
    logic.act("collapse")
    assert logic.collapsed and logic.bar_model().collapsed
    logic.act("expand")
    assert not logic.collapsed
    assert logic.act("send", "   ") is None
    assert control_files.pop_notes(str(tmp_path)) == []


def test_cursor_plan_follows_mode_and_target(tmp_path: Path) -> None:
    logic, pub = _logic(tmp_path)
    pub.action("paste_text", {}, step=6)
    pub.cursor_to(300, 200, "click", 0.4)
    logic.refresh()
    plan = logic.cursor_plan()
    assert plan["visible"] and plan["bubble"] == "type" and plan["cursor"]["x"] == 300


def test_idle_launcher_starts_a_run_and_finds_its_folder(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    runs.mkdir()
    child = SimpleNamespace(pid=4242, poll=lambda: None)
    started: list[str] = []

    def spawner(idea: str) -> Any:
        started.append(idea)
        return child

    logic = OverlayLogic(None, idle=True, spawner=spawner, runs_dir=str(runs))
    assert logic.mode() == "idle" and logic.bar_model().send_label == "Start"
    logic.act("send", "a todo app")
    assert started == ["a todo app"] and logic.mode() == "running"
    assert logic.bar_model().status == "Starting..."
    other = runs / "20260101-000000"
    mine = runs / "20260101-000100"
    StatusPublisher(str(other)).update(status="not mine")
    pub = StatusPublisher(str(mine))
    pub.update(pid=4242, status="Opening Claude")
    logic.refresh()
    assert logic.run_dir == str(mine) and logic.bar_model().status == "Opening Claude"
    pub.finish(0)
    logic.refresh()
    assert logic.mode() == "done"
    logic.act("close")  # the standalone window goes back to asking what to build
    assert logic.mode() == "idle" and not logic.should_exit()


# -- launching ---------------------------------------------------------------------------------------------------


def test_overlay_is_for_real_windows_runs_only() -> None:
    args = SimpleNamespace(no_overlay=False, demo=False)
    ok = {"real_workflow": True, "test_mode": False, "desktop_factory": None, "platform": "win32", "env": {}}
    assert overlay_launch.overlay_enabled(args, **ok) is True
    assert overlay_launch.overlay_enabled(args, **{**ok, "platform": "linux"}) is False
    assert overlay_launch.overlay_enabled(args, **{**ok, "real_workflow": False}) is False
    assert overlay_launch.overlay_enabled(args, **{**ok, "test_mode": True}) is False
    assert overlay_launch.overlay_enabled(args, **{**ok, "desktop_factory": object()}) is False
    assert overlay_launch.overlay_enabled(SimpleNamespace(no_overlay=True, demo=False), **ok) is False
    assert overlay_launch.overlay_enabled(SimpleNamespace(no_overlay=False, demo=True), **ok) is False
    assert overlay_launch.overlay_enabled(args, **{**ok, "env": {"HUSH_OVERLAY": "0"}}) is False
    assert overlay_launch.overlay_enabled(args, **{**ok, "env": {"HUSH_OVERLAY": "external"}}) is True


def test_attach_connects_status_stop_answers_and_cursor(tmp_path: Path) -> None:
    run = str(tmp_path)
    kill = MagicMock()
    notifier = Notifier(input_fn=lambda: "", prompt_timeout_seconds=1.0)
    desktop = DesktopTools(pyautogui=MagicMock(), pyperclip=False, gw=MagicMock(), webbrowser=MagicMock())
    browser = SimpleNamespace(cursor_hook=None)
    ctx = SimpleNamespace(run_dir=run, status=None, browser=browser)
    handle = overlay_launch.attach(
        ctx, notifier=notifier, desktop=desktop, kill=kill, max_steps=7, idea="idea", spawn=False
    )
    try:
        assert ctx.status is not None and read_state(run)["max_steps"] == 7  # type: ignore[index]
        assert desktop.glide is True and desktop.cursor_hook is not None and browser.cursor_hook is not None
        desktop.cursor_hook(11, 22, "click", 0.3)
        assert read_state(run)["cursor"]["x"] == 11  # type: ignore[index]
        notifier.on_question("Go? (yes/no)", True)  # type: ignore[misc]
        assert read_state(run)["question"]["yes_no"] is True  # type: ignore[index]
        control_files.push_answer(run, "no")
        assert notifier._poll_answer_sources() == "no"
        control_files.request_stop(run)
        deadline = time.time() + 3
        while not kill.trigger.called and time.time() < deadline:
            time.sleep(0.05)
        assert kill.trigger.called
    finally:
        handle.close(0)
    assert read_state(run)["finished"] is True  # type: ignore[index]


def test_overlay_command_runs_the_module_in_the_agent_folder() -> None:
    cmd = overlay_launch.overlay_command("C:/runs/x", python="py")
    assert cmd == ["py", "-m", "core.overlay_app", "--run-dir", "C:/runs/x"]
    assert os.path.isdir(overlay_launch.AGENT_DIR)


def test_spawn_failure_is_not_fatal(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: Any, **k: Any) -> Any:
        raise OSError("no python")

    monkeypatch.setattr(overlay_launch.subprocess, "Popen", boom)
    assert overlay_launch.spawn_overlay("x") is None


# -- refinements -------------------------------------------------------------------------------------------------


def test_ease_out_cubic_and_adaptive_duration() -> None:
    from core.overlay_sprites import adaptive_duration, ease_out_cubic

    assert ease_out_cubic(0.0) == 0.0
    assert ease_out_cubic(1.0) == 1.0
    assert ease_out_cubic(-1.0) == 0.0
    assert ease_out_cubic(2.0) == 1.0
    # Deceleration: first half covers more ground than second half.
    assert ease_out_cubic(0.5) > 0.5
    assert ease_out_cubic(0.25) < ease_out_cubic(0.5) < ease_out_cubic(0.75)

    short = adaptive_duration(40.0)
    medium = adaptive_duration(600.0)
    far = adaptive_duration(5000.0)
    assert short == pytest.approx(0.18)
    assert short < medium < far
    assert far == pytest.approx(0.65)


def test_cursor_animator_uses_adaptive_duration_when_omitted() -> None:
    anim = CursorAnimator(0.0, 0.0)
    anim.set_mode("happy", None, True)
    anim.set_target(0.0, 0.0, "move", seq=0)
    anim.step(0.016)
    anim.set_target(800.0, 0.0, "move", seq=1)
    assert 0.18 <= anim._move_duration <= 0.65
    # Ease-out: after half the duration, more than half the distance is covered.
    steps = max(1, int(round((anim._move_duration * 0.5) / 0.016)))
    for _ in range(steps):
        anim.step(0.016)
    assert anim.x > 400.0
    for _ in range(steps + 10):
        anim.step(0.016)
    assert anim.x == pytest.approx(800.0)
    assert anim.vx == 0.0 and anim.vy == 0.0


def test_compact_window_footprint() -> None:
    from core.overlay_glass import BASE_WIDTH

    assert BASE_WIDTH <= 380
    expanded = bar_size(BarModel(mode="running", status="Working on the build plan."))
    collapsed = bar_size(BarModel(mode="running", status="Working", collapsed=True))
    assert expanded[0] == BASE_WIDTH
    assert collapsed[0] < expanded[0] and collapsed[1] <= 46


def test_publisher_redacts_idea_status_and_question(tmp_path: Path) -> None:
    token = "Bearer fake-test-token-value"
    pub = StatusPublisher(str(tmp_path), idea=f"build app using {token}")
    pub.update(status=f"Sending {token} now")
    pub.set_question(f"Use {token}? (yes/no)", yes_no=True)
    raw = (tmp_path / overlay_state.STATE_FILE).read_text(encoding="utf-8")
    assert token not in raw
    state = read_state(str(tmp_path))
    assert state is not None
    assert "[REDACTED]" in state["idea"]
    assert "[REDACTED]" in state["status"]
    assert "[REDACTED]" in state["question"]["text"]

    pub.update(question={"text": f"Check {token}", "yes_no": False})
    state2 = read_state(str(tmp_path))
    assert state2 is not None and token not in state2["question"]["text"]
    assert "[REDACTED]" in state2["question"]["text"]


def test_human_tone_status_descriptions() -> None:
    assert describe_action("antigravity_send_artifact") == "Working on the build plan."
    assert describe_action("run_cmd") == "Checking the project."
    assert describe_action("graph_build") == "Mapping out the code."


def test_default_spawner_uses_double_dash_and_closes_log_fd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import constants, overlay_logic

    monkeypatch.setattr(constants, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(overlay_launch, "AGENT_DIR", str(tmp_path))
    captured: dict[str, Any] = {}

    def fake_popen(cmd: list[str], **kwargs: Any) -> Any:
        captured["cmd"] = cmd
        captured["stdout"] = kwargs["stdout"]
        captured["stderr"] = kwargs["stderr"]
        assert not kwargs["stdout"].closed
        return SimpleNamespace(pid=999, poll=lambda: None)

    monkeypatch.setattr(overlay_logic.subprocess, "Popen", fake_popen)
    overlay_logic.default_spawner("--flag-like-idea")
    assert captured["cmd"][-2:] == ["--", "--flag-like-idea"]
    assert captured["stdout"] is captured["stderr"]
    assert captured["stdout"].closed

