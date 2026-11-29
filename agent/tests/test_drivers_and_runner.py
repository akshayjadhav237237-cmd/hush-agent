"""Tests for the browser driver, Antigravity driver and run supervisor (no real browser or IDE)."""
import threading
from typing import Any

import pytest

import core.antigravity_driver as agd
import core.browser_driver as bd
import server.runner as runner


# --- browser driver ---------------------------------------------------------
class Loc:
    def __init__(self, page: "Page", key: str):
        self.page, self.key = page, key

    @property
    def first(self) -> "Loc":
        return self

    @property
    def last(self) -> "Loc":
        return self

    def is_visible(self, timeout: int = 0) -> bool:
        return self.key in self.page.visible

    def is_enabled(self, timeout: int = 0) -> bool:
        return True

    def click(self) -> None:
        self.page.log.append(("click", self.key))

    def fill(self, text: str) -> None:
        self.page.log.append(("fill", text))

    def inner_text(self) -> str:
        return self.page.reply


class Keyboard:
    def __init__(self, page: "Page"):
        self.page = page

    def press(self, key: str) -> None:
        self.page.log.append(("press", key))


class Page:
    def __init__(self, visible: set[str], reply: str = "hello"):
        self.visible, self.reply, self.log = visible, reply, []
        self.keyboard = Keyboard(self)

    def locator(self, sel: str) -> Loc:
        return Loc(self, sel)


def make_driver(page: Page, **kw: Any) -> bd.BrowserDriver:
    d = bd.BrowserDriver(**kw)
    d.selectors = {
        "claude": {
            "url": "https://claude.ai",
            "login_indicators": ["LOGIN"],
            "prompt_box": ["BOX"],
            "send_button": ["SEND"],
            "stop_control": ["STOP"],
            "reply_text": ["REPLY"],
        }
    }
    d.get_or_create_page = lambda url: page  # type: ignore[method-assign]
    page.wait_for_load_state = lambda *a, **k: None  # type: ignore[attr-defined]
    page.reload = lambda: None  # type: ignore[attr-defined]
    return d


def test_send_prompt_fills_box_and_clicks_send():
    page = Page({"BOX", "SEND", "REPLY"}, reply="old")
    d = make_driver(page)
    assert "submitted" in d.send_prompt("claude", "do it")
    assert ("fill", "do it") in page.log and ("click", "SEND") in page.log
    assert d._baseline["claude"] == "old"


def test_send_prompt_presses_enter_when_no_send_button():
    page = Page({"BOX"})
    make_driver(page).send_prompt("claude", "go")
    assert ("press", "Enter") in page.log


def test_send_prompt_fails_clearly_without_prompt_box():
    with pytest.raises(RuntimeError, match="prompt input"):
        make_driver(Page(set())).send_prompt("claude", "x")


def test_login_wall_asks_the_human():
    asked: list[str] = []
    page = Page({"LOGIN", "BOX"})
    d = make_driver(page, ask_human=lambda m: asked.append(m) or "ok")
    d.navigate_app("claude")
    assert asked and "log in to Claude" in asked[0]


def test_unknown_app_rejected():
    with pytest.raises(ValueError, match="Unknown browser app"):
        make_driver(Page(set())).navigate_app("bard")


def test_get_reply_saves_redacted_artifact(tmp_path):
    page = Page({"REPLY"}, reply="Use key AIza" + "A" * 35 + " now")
    d = make_driver(page)
    summary, _ = d.get_reply("claude", str(tmp_path), "research_prompt")
    saved = (tmp_path / "artifacts" / "research_prompt.txt").read_text()
    assert "[REDACTED]" in saved and "AIza" not in saved and "Retrieved" in summary


def test_get_reply_errors_when_nothing_to_read(tmp_path):
    with pytest.raises(RuntimeError, match="No reply text"):
        make_driver(Page(set())).get_reply("claude", str(tmp_path), "research_prompt")


def test_wait_done_aborts_on_kill():
    class Kill:
        def is_set(self) -> bool:
            return True

    d = make_driver(Page({"REPLY"}), kill=Kill())
    assert d.wait_done("claude", timeout_seconds=5) is False


def test_find_chrome_returns_none_when_absent(monkeypatch):
    monkeypatch.setattr(bd.shutil, "which", lambda n: None)
    monkeypatch.setattr(bd.os.path, "exists", lambda p: False)
    assert bd.find_chrome_binary() is None


# --- antigravity driver -----------------------------------------------------
class Desk:
    def __init__(self):
        self.calls = []

    def focus_window(self, t):
        self.calls.append(("focus", t))

    def press_keys(self, k):
        self.calls.append(("keys", k))

    def click(self, x, y):
        self.calls.append(("click", x, y))

    def click_physical(self, x, y):
        self.calls.append(("click_physical", x, y))

    def paste_any(self, text, press_enter=False):
        self.calls.append(("paste", text, press_enter))
        return "pasted"


def test_submit_prompt_focuses_pastes_and_uses_raw_pixels(monkeypatch):
    monkeypatch.setattr(agd.time, "sleep", lambda s: None)
    desk = Desk()
    ag = agd.AntigravityDriver(desk)
    ag.calibration = {"agent_input": {"x": 10, "y": 20, "hotkey": "ctrl+l"}}
    assert ag.submit_prompt("build it") == "pasted"
    assert ("click_physical", 10, 20) in desk.calls and ("click", 10, 20) not in desk.calls
    assert ("paste", "build it", True) in desk.calls


def test_open_workspace_requires_executable(monkeypatch, tmp_path):
    monkeypatch.setattr(agd, "find_antigravity_exe", lambda: None)
    with pytest.raises(FileNotFoundError):
        agd.AntigravityDriver(Desk()).open_workspace(str(tmp_path / "p"))


def test_wait_completion_returns_when_files_stop_changing(monkeypatch, tmp_path):
    monkeypatch.setattr(agd.time, "sleep", lambda s: None)
    (tmp_path / "a.txt").write_text("x")
    assert agd.AntigravityDriver(Desk()).wait_completion(str(tmp_path), stable_seconds=3, timeout_seconds=30)


def test_wait_completion_asks_human_on_timeout(monkeypatch, tmp_path):
    clock = iter(range(0, 10000, 400))
    monkeypatch.setattr(agd.time, "time", lambda: next(clock))
    monkeypatch.setattr(agd.time, "sleep", lambda s: None)
    n = {"i": 0}

    def changing(_folder):
        n["i"] += 1
        return float(n["i"])

    ag = agd.AntigravityDriver(Desk(), ask_human=lambda m: "yes")
    monkeypatch.setattr(ag, "_latest_mtime", changing)
    assert ag.wait_completion(str(tmp_path), stable_seconds=5, timeout_seconds=600) is True


# --- run supervisor ---------------------------------------------------------
class FakeProc:
    pid = 4242

    def __init__(self, *a, **k):
        self.args = a[0]
        self.stdin = None
        self.stdout = iter(["hello\n"])
        self.returncode = None
        self._done = threading.Event()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self._done.wait(timeout)
        return self.returncode

    def terminate(self):
        self.returncode = -15
        self._done.set()

    def kill(self):
        self.returncode = -9
        self._done.set()


def test_start_builds_safe_argv_without_shell(monkeypatch, tmp_path):
    captured = {}

    def fake_popen(args, **kw):
        captured["args"], captured["kw"] = args, kw
        return FakeProc(args)

    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(runner.subprocess, "Popen", fake_popen)
    m = runner.RunManager()
    m.secrets = {"GEMINI_API_KEY": "secret-value"}
    m.start("a todo app; rm -rf /", {"demo": False, "provider": "gemma", "max_steps": 12})
    args = captured["args"]
    assert isinstance(args, list) and captured["kw"].get("shell") is not True
    assert args[-2:] == ["--", "a todo app; rm -rf /"]  # idea is one argument after "--", never parsed as flags
    assert "--max-steps" in args and "12" in args and "--demo" not in args
    assert captured["kw"]["env"]["GEMINI_API_KEY"] == "secret-value"
    assert "secret-value" not in " ".join(args)  # secrets only travel in the environment


def test_start_rejects_second_run_and_bad_resume(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(runner.subprocess, "Popen", lambda a, **k: FakeProc(a))
    m = runner.RunManager()
    with pytest.raises(runner.RunnerError, match="Invalid run id"):
        m.start("", {"demo": True}, resume="../../etc")
    m.start("x", {"demo": True})
    with pytest.raises(runner.RunnerError, match="already in progress"):
        m.start("y", {"demo": True})
    m.stop()
    assert m.status()["state"] == "stopped"


def test_demo_without_idea_is_allowed_but_real_run_needs_one(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(runner.subprocess, "Popen", lambda a, **k: FakeProc(a))
    with pytest.raises(runner.RunnerError, match="Describe what to build"):
        runner.RunManager().start("", {"demo": False})
    runner.RunManager().start("", {"demo": True})


def test_settings_roundtrip_and_clean(monkeypatch, tmp_path):
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(tmp_path / "s.json"))
    saved = runner.save_settings({"max_steps": 33, "provider": "openai", "model": "bad model!", "evil": 1})
    assert saved["max_steps"] == 33 and saved["provider"] == "openai" and saved["model"] == ""
    assert runner.load_settings() == saved
    assert runner.load_settings.__name__ and "evil" not in saved


def test_selftest_tool_checks(monkeypatch):
    import core.selftest as st

    monkeypatch.setattr(st.shutil, "which", lambda n: None)
    import core.antigravity_driver as a
    import core.browser_driver as b

    monkeypatch.setattr(a, "find_antigravity_exe", lambda: None)
    monkeypatch.setattr(b, "find_chrome_binary", lambda: "C:/chrome.exe")
    results = {r.name: r for r in st.check_tools()}
    assert results["chrome installed"].status == st.PASS
    assert results["antigravity installed"].status == st.FAIL and "Install Antigravity" in results["antigravity installed"].hint
    assert results["graphify installed"].status == st.FAIL
