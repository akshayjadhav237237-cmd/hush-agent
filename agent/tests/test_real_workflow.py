"""Tests for the browser-driven real workflow wiring."""

import os

from core import artifacts, pipeline
from core.dpi import make_dpi_aware
from core.selftest import FAIL, PASS, Result, check_api_key, run_selftest
from core.tool_registry import build_registry
from core.tool_schema import BROWSER_TOOL_NAMES, TOOL_NAMES


class FakeNotifier:
    def __init__(self):
        self.asked = []

    def ask_human(self, msg):
        self.asked.append(msg)
        return "Human replied: ok"

    def push(self, msg):
        pass


class FakeBrowser:
    def __init__(self, run_dir, reply="Build prompt text"):
        self.run_dir, self.reply, self.sent = run_dir, reply, []

    def send_prompt(self, app, prompt):
        self.sent.append((app, prompt))
        return "sent"

    def wait_done(self, app, timeout_seconds=None):
        return True

    def get_reply(self, app, run_dir, name):
        artifacts.save_artifact(run_dir, name, self.reply)
        return "got", ""

    def select_mode(self, app, mode):
        return "ok"


class FakeAG:
    def __init__(self):
        self.calls = []

    def open_workspace(self, folder):
        self.calls.append(("open", folder))
        return "opened"

    def submit_prompt(self, text):
        self.calls.append(("submit", text))
        return "submitted"

    def wait_completion(self, folder, stable_seconds=10, timeout_seconds=600):
        self.calls.append(("wait", stable_seconds, timeout_seconds))
        return True


class FakeDesktop:
    def funcs(self):
        return {}


def make_ctx(tmp_path, browser=None, ag=None):
    from core.types import RunContext

    run_dir = tmp_path / "run"
    proj = tmp_path / "proj"
    run_dir.mkdir()
    proj.mkdir()
    ctx = RunContext(
        run_id="r",
        run_dir=str(run_dir),
        project_dir=str(proj),
        mode="real",
        audit=None,
        kill=None,
        breaker=None,
        notifier=FakeNotifier(),
        switcher=None,
        state=None,
        max_steps=5,
    )
    ctx.browser, ctx.antigravity = browser, ag
    return ctx


def test_new_artifact_names():
    for n in ["claude_bootstrap", "build_report_1", "build_report_9"]:
        assert artifacts.is_valid_artifact_name(n)
    for n in ["build_report_0", "build_report_10", "claude_bootstrap_x"]:
        assert not artifacts.is_valid_artifact_name(n)


def test_workflow_tools_in_schema_only_when_enabled():
    assert "antigravity_send_artifact" not in TOOL_NAMES()
    names = TOOL_NAMES(browser_enabled=True)
    assert set(BROWSER_TOOL_NAMES) <= set(names)
    assert "snapshot_project" in names


def test_registry_has_workflow_tools(tmp_path):
    ctx = make_ctx(tmp_path, FakeBrowser(None), FakeAG())
    reg = build_registry(ctx, FakeDesktop())
    for name in [
        "browser_send_artifact",
        "browser_get_reply",
        "antigravity_open_workspace",
        "antigravity_send_artifact",
        "antigravity_wait_done",
        "snapshot_project",
    ]:
        assert name in reg


def test_registry_without_drivers_has_no_workflow_tools(tmp_path):
    reg = build_registry(make_ctx(tmp_path), FakeDesktop())
    assert "browser_send_artifact" not in reg and "antigravity_open_workspace" not in reg


def test_send_artifact_prepends_preface(tmp_path):
    b = FakeBrowser(None)
    ctx = make_ctx(tmp_path, b, FakeAG())
    artifacts.save_artifact(ctx.run_dir, "research_report", "REPORT BODY")
    reg = build_registry(ctx, FakeDesktop())
    reg["browser_send_artifact"]("claude", "research_report", "Write build prompt 1.")
    assert b.sent == [("claude", "Write build prompt 1.\n\nREPORT BODY")]
    assert reg["browser_send_artifact"]("claude", "build_prompt_1") == "No such artifact"


def test_needs_human_reply_escalates(tmp_path):
    ctx = make_ctx(tmp_path, FakeBrowser(None, reply="NEEDS_HUMAN: which database?"), FakeAG())
    reg = build_registry(ctx, FakeDesktop())
    out = reg["browser_get_reply"]("claude", "build_prompt_1")
    assert "NEEDS_HUMAN" in out and ctx.notifier.asked and "which database" in ctx.notifier.asked[0]


def test_normal_reply_does_not_escalate(tmp_path):
    ctx = make_ctx(tmp_path, FakeBrowser(None, reply="Create index.html"), FakeAG())
    reg = build_registry(ctx, FakeDesktop())
    assert "Create index.html" in reg["browser_get_reply"]("claude", "build_prompt_1")
    assert not ctx.notifier.asked


def test_antigravity_tools_use_artifacts_and_project_dir(tmp_path):
    ag = FakeAG()
    ctx = make_ctx(tmp_path, FakeBrowser(None), ag)
    artifacts.save_artifact(ctx.run_dir, "build_prompt_1", "make a todo app")
    reg = build_registry(ctx, FakeDesktop())
    reg["antigravity_open_workspace"]()
    reg["antigravity_send_artifact"]("build_prompt_1")
    assert "Timed out" not in reg["antigravity_wait_done"]()
    assert ag.calls[0] == ("open", ctx.project_dir) and ag.calls[1] == ("submit", "make a todo app")
    assert reg["antigravity_send_artifact"]("build_prompt_2") == "No such artifact"


def test_snapshot_project_saves_tree_and_report(tmp_path):
    ctx = make_ctx(tmp_path, FakeBrowser(None), FakeAG())
    (tmp_path / "proj" / "index.html").write_text("<h1>hi</h1>")
    (tmp_path / "proj" / "node_modules").mkdir()
    (tmp_path / "proj" / "node_modules" / "junk.js").write_text("x")
    reg = build_registry(ctx, FakeDesktop())
    assert "Saved build_report_2" in reg["snapshot_project"](2)
    text = artifacts.load_artifact(ctx.run_dir, "build_report_2")
    assert "index.html" in text and "junk.js" not in text and "GRAPH REPORT" in text


def test_playbook_modes():
    real = pipeline.build_playbook(pipeline.default_pipeline(), mode="real")
    demo = pipeline.build_playbook(pipeline.default_pipeline(), mode="demo")
    assert "browser_send_artifact" in real and "antigravity_send_artifact" in real
    assert "browser_send_artifact" not in demo and "paste_artifact" in demo
    assert "MANDATORY ESCALATION" in real and "MANDATORY ESCALATION" in demo


def test_demo_instructions_survive_validation():
    p = pipeline.validate_pipeline(pipeline.default_pipeline())
    assert all("demo_instructions" in s for s in p["stages"])


def test_dpi_noop_off_windows():
    assert "skipped" in make_dpi_aware(platform="linux")


def test_dpi_calls_windows_api():
    calls = []

    class Shcore:
        def SetProcessDpiAwareness(self, v):
            calls.append(v)

    class W:
        shcore, user32 = Shcore(), object()

    class C:
        windll = W()

    assert "per-monitor" in make_dpi_aware(ctypes_module=C(), platform="win32") and calls == [2]


def test_selftest_api_key_check(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert check_api_key().status == FAIL
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert check_api_key().status == PASS


def test_selftest_runner_reports_and_saves(tmp_path, monkeypatch, capsys):
    import core.selftest as st

    monkeypatch.setitem(st.RUNNERS, "basic", lambda: [Result("a", PASS, "ok"), Result("b", FAIL, "bad", "fix it")])
    assert run_selftest("basic", out_dir=str(tmp_path)) == 1
    out = capsys.readouterr().out
    assert "[FAIL] b: bad" in out and "fix it" in out
    assert any(f.startswith("selftest_") for f in os.listdir(tmp_path))
    assert run_selftest("nope", out_dir=str(tmp_path)) == 1


class _Loc:
    def __init__(self, owner, kind):
        self.owner, self.kind = owner, kind

    @property
    def first(self):
        return self

    @property
    def last(self):
        return self

    def is_visible(self, timeout=0):
        return True if self.kind == "reply" else False

    def inner_text(self):
        return self.owner.next_text()


class _Page:
    """Shows the OLD reply for the first polls, then the NEW one."""

    def __init__(self):
        self.polls = 0

    def next_text(self):
        self.polls += 1
        return "old answer" if self.polls <= 6 else "new answer"

    def locator(self, sel):
        return _Loc(self, "reply" if sel == "REPLY" else "other")


def test_wait_done_ignores_old_reply(monkeypatch):
    """A reply identical to the pre-send baseline must not count as the new answer."""
    import core.browser_driver as bd

    monkeypatch.setattr(bd.time, "sleep", lambda s: None)
    d = bd.BrowserDriver()
    d.selectors = {"claude": {"reply_text": ["REPLY"], "stop_control": ["STOP"]}}
    page = _Page()
    d.navigate_app = lambda app: page
    d._baseline["claude"] = "old answer"
    assert d.wait_done("claude", timeout_seconds=30, stable_seconds=2) is True
    assert page.polls > 6  # it kept waiting through the old text before accepting the new one


def test_full_real_workflow_through_the_loop(tmp_path):
    """Scripted model drives Claude -> Gemini -> Claude -> Antigravity -> graph -> Claude -> finish."""
    from google.genai import types

    from core.checkpoint import RunState
    from core.constants import EXIT_OK
    from core.loop import run_loop
    from core.loopbreaker import LoopBreaker

    class Kill:
        def is_set(self):
            return False

    replies = {
        "research_prompt": "Research prompt text",
        "research_report": "Long research report",
        "build_prompt_1": "Build a todo app in index.html",
        "build_prompt_2": "DONE",
    }

    class Browser(FakeBrowser):
        def get_reply(self, app, run_dir, name):
            artifacts.save_artifact(run_dir, name, replies[name])
            return f"got {name}", ""

    ag = FakeAG()
    browser = Browser(None)
    ctx = make_ctx(tmp_path, browser, ag)
    ctx.kill, ctx.breaker, ctx.max_steps = Kill(), LoopBreaker(), 40
    ctx.state = RunState(run_id="r", idea="todo app")
    artifacts.save_artifact(ctx.run_dir, "claude_bootstrap", "BOOTSTRAP")
    (tmp_path / "proj" / "index.html").write_text("<h1>todo</h1>")

    script = [
        ("browser_send_artifact", {"app": "claude", "artifact_name": "claude_bootstrap"}),
        ("browser_wait_done", {"app": "claude"}),
        ("browser_get_reply", {"app": "claude", "artifact_name": "research_prompt"}),
        ("browser_select_mode", {"app": "gemini", "mode": "Deep Research"}),
        ("browser_send_artifact", {"app": "gemini", "artifact_name": "research_prompt"}),
        ("browser_wait_done", {"app": "gemini", "timeout_seconds": 1800}),
        ("browser_get_reply", {"app": "gemini", "artifact_name": "research_report"}),
        (
            "browser_send_artifact",
            {"app": "claude", "artifact_name": "research_report", "preface": "Write build prompt 1."},
        ),
        ("browser_get_reply", {"app": "claude", "artifact_name": "build_prompt_1"}),
        ("antigravity_open_workspace", {}),
        ("antigravity_send_artifact", {"artifact_name": "build_prompt_1"}),
        ("antigravity_wait_done", {}),
        ("snapshot_project", {"round": 1}),
        ("browser_send_artifact", {"app": "claude", "artifact_name": "build_report_1", "preface": "Round 1 done."}),
        ("browser_get_reply", {"app": "claude", "artifact_name": "build_prompt_2"}),
        ("finish", {"summary": "Todo app built."}),
    ]

    class Model:
        def __init__(self):
            self.turns = list(script)

        def generate(self, contents):
            name, args = self.turns.pop(0)
            return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)])

    reg = build_registry(ctx, FakeDesktop())
    code = run_loop(ctx, FakeDesktop(), reg, Model(), "start", start_step=0)
    assert code == EXIT_OK
    # Claude got the bootstrap, then the research report with the preface, then the project snapshot.
    sent = [p for a, p in browser.sent]
    assert sent[0] == "BOOTSTRAP"
    assert sent[2].startswith("Write build prompt 1.") and "Long research report" in sent[2]
    assert "PROJECT STATE" in sent[3] and "index.html" in sent[3]
    # Antigravity received Claude's build prompt, in the project folder.
    assert ag.calls[0] == ("open", ctx.project_dir) and ag.calls[1] == ("submit", "Build a todo app in index.html")
    assert artifacts.load_artifact(ctx.run_dir, "build_prompt_2") == "DONE"
