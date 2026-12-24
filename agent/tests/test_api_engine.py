"""The API engine: confined file tools and a full run through the real CLI with a scripted model."""

import json
import os
import sys
from unittest.mock import MagicMock

import pytest
from google.genai import types

from core import api_engine as ae
from core.constants import EXIT_ERROR, EXIT_OK


@pytest.fixture()
def ctx(tmp_path):
    c = MagicMock()
    c.project_dir = str(tmp_path / "project")
    c.notifier.ask_human.return_value = "use blue"
    return c


def test_paths_that_escape_or_name_secrets_are_refused(tmp_path):
    root = str(tmp_path)
    for bad in [
        "../x",
        "a/../../x",
        "/etc/passwd",
        "C:/Windows/x",
        "~/x",
        ".env",
        "sub/.env.local",
        ".ssh/id_rsa",
        "x\x00y",
    ]:
        assert ae.resolve_in_project(root, bad) is None, bad
    assert ae.resolve_in_project(root, "src/app.js") == os.path.realpath(os.path.join(root, "src", "app.js"))
    assert ae.resolve_in_project(root, ".") == os.path.realpath(root)
    assert ae.resolve_in_project(root, "a\\b.txt").endswith(os.path.join("a", "b.txt"))  # Windows separators work


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlink_pointing_outside_is_refused(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "project").mkdir()
    os.symlink(outside, tmp_path / "project" / "link")
    assert ae.resolve_in_project(str(tmp_path / "project"), "link/secret.txt") is None


def test_file_tools_roundtrip_and_limits(ctx):
    reg = ae.build_api_registry(ctx)
    assert reg["write_file"]("src/app.js", "console.log(1)") == "Wrote src/app.js (14 chars)"
    assert reg["read_file"]("src/app.js") == "console.log(1)"
    assert "app.js" in reg["list_files"]("src") and "src/" in reg["list_files"](".")
    assert reg["list_files"]("nope").startswith("Not a folder")
    assert reg["read_file"]("missing.txt").startswith("File not found")
    assert reg["write_file"]("../evil.txt", "x").startswith("BLOCKED")
    assert reg["write_file"](".env", "KEY=1").startswith("BLOCKED")
    assert reg["write_file"](".", "x").startswith("BLOCKED")
    assert reg["read_file"]("/etc/passwd").startswith("BLOCKED")
    assert "too large" in reg["write_file"]("big.txt", "x" * (ae.MAX_WRITE_CHARS + 1))
    reg["write_file"]("long.txt", "y" * (ae.MAX_READ_CHARS + 50))
    assert "shortened" in reg["read_file"]("long.txt")
    assert not [f for f in os.listdir(ctx.project_dir) if f.endswith(".hush-tmp")]  # atomic writes leave nothing behind


def test_project_file_count_is_capped(ctx, monkeypatch):
    monkeypatch.setattr(ae, "MAX_PROJECT_FILES", 3)
    reg = ae.build_api_registry(ctx)
    for i in range(3):
        assert reg["write_file"](f"f{i}.txt", "x").startswith("Wrote")
    assert "already has 3 files" in reg["write_file"]("f9.txt", "x")
    assert reg["write_file"]("f0.txt", "overwrite is still fine").startswith("Wrote")


def test_run_cmd_is_the_shell_free_confined_tool(ctx):
    reg = ae.build_api_registry(ctx)
    assert reg["run_cmd"]("curl http://evil.example").startswith("BLOCKED")
    assert reg["run_cmd"]("echo hello").strip() == "hello"


def test_tool_declarations():
    names = [d.name for d in ae.build_api_tools().function_declarations]
    assert names == list(ae.API_TOOL_NAMES) and "screenshot" not in names and "click" not in names


def call(name, **args):
    return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)])


class Scripted:
    def __init__(self, turns):
        self.turns, self.calls = list(turns), 0

    def generate(self, contents):
        self.calls += 1
        return self.turns.pop(0)


@pytest.fixture()
def runs_dir(tmp_path, monkeypatch):
    import core.constants as constants
    from core.killswitch import KillSwitch

    monkeypatch.setattr(constants, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setattr(KillSwitch, "start", lambda self: True)
    return tmp_path / "runs"


def run_main(argv, turns):
    from core.cli import main

    model = Scripted(turns)
    code = main(argv, model_factory=lambda **kw: model)
    return code, model


def test_full_api_run_builds_files_and_writes_a_report(runs_dir):
    code, model = run_main(
        ["--engine", "api", "a", "todo", "app"],
        [
            call("write_file", path="PLAN.md", content="# Plan\n- add tasks"),
            call("write_file", path="index.html", content="<h1>To-do</h1>"),
            call("list_files"),
            call("run_cmd", command="echo checked"),
            call("finish", summary="Built a to-do app."),
        ],
    )
    assert code == EXIT_OK and model.calls == 5
    run = next(runs_dir.iterdir())
    assert (run / "project" / "index.html").read_text() == "<h1>To-do</h1>"
    assert (run / "project" / "PLAN.md").exists()
    report = (run / "REPORT.md").read_text()
    assert "**Outcome:** Finished" in report and "a todo app" in report and "Built a to-do app." in report
    events = [json.loads(line)["event"] for line in (run / "audit.jsonl").read_text().splitlines()]
    assert events[0] == "run_start" and events.count("tool_call") == 5 and "finish" in events


def test_model_can_ask_the_human_and_use_the_answer(runs_dir, monkeypatch):
    from core.notify import Notifier

    monkeypatch.setattr(Notifier, "ask_human", lambda self, m: "Human replied: use blue")
    code, _ = run_main(
        ["--engine", "api", "an app"],
        [
            call("notify_human", message="Which colour?"),
            call("write_file", path="index.html", content="<h1 style='color:blue'>Hi</h1>"),
            call("finish", summary="Used blue."),
        ],
    )
    assert code == EXIT_OK


def test_resume_continues_in_the_same_project(runs_dir):
    first, _ = run_main(
        ["--engine", "api", "an app"],
        [call("write_file", path="a.txt", content="one"), call("finish", summary="first pass")],
    )
    assert first == EXIT_OK
    code, _ = run_main(
        ["--engine", "api", "--resume", "latest"],
        [call("read_file", path="a.txt"), call("finish", summary="resumed")],
    )
    assert code == EXIT_OK and len(list(runs_dir.iterdir())) == 1
    run = next(runs_dir.iterdir())
    assert (run / "project" / "a.txt").read_text() == "one"
    events = [json.loads(line)["event"] for line in (run / "audit.jsonl").read_text().splitlines()]
    assert "resumed" in events


def test_errors_are_clear_not_crashes(runs_dir, monkeypatch, capsys):
    from core.cli import main

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert main(["--engine", "api", "an app"]) == EXIT_ERROR
    assert "GEMINI_API_KEY is required" in capsys.readouterr().out
    assert main(["--engine", "api"], model_factory=lambda **kw: Scripted([])) == EXIT_ERROR  # no idea given
    assert main(["--engine", "api", "--resume", "latest"], model_factory=lambda **kw: Scripted([])) == EXIT_ERROR


def test_api_mode_only_requires_a_key(monkeypatch):
    from core.readiness import collect, summarize

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    desktop = summarize(collect({}, engine="desktop"))
    api = summarize(collect({}, engine="api"))
    assert api["total"] == 1 and api["missing"] == ["Gemini API key"]
    assert desktop["total"] > api["total"]
    assert summarize(collect({"GEMINI_API_KEY": "k"}, engine="api"))["ready"] is True


def _probe_script(tmp_path):
    script = tmp_path / "argv_probe.py"
    script.write_text("import json, os, sys\nopen(os.environ['PROBE_OUT'], 'w').write(json.dumps(sys.argv[1:]))\n")
    return str(script)


def _launch(tmp_path, monkeypatch, settings, idea="a todo app"):
    import server.runner as runner

    out = tmp_path / "argv.json"
    monkeypatch.setenv("PROBE_OUT", str(out))
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    mgr = runner.RunManager(entry_script=_probe_script(tmp_path))
    mgr.start(idea, settings)
    mgr._proc.wait(timeout=15)
    for _ in range(50):
        if out.exists():
            break
        import time

        time.sleep(0.1)
    return json.loads(out.read_text())


def test_dashboard_launches_the_api_engine_without_desktop_flags(tmp_path, monkeypatch):
    argv = _launch(
        tmp_path,
        monkeypatch,
        {"engine": "api", "demo": True, "background": True, "use_pipeline": True, "plan_only": True, "max_steps": 40},
    )
    assert argv[:2] == ["--engine", "api"]
    for flag in ("--demo", "--background", "--pipeline", "--plan-only"):
        assert flag not in argv
    assert argv[-2:] == ["--", "a todo app"] and "--max-steps" in argv


def test_desktop_engine_flags_are_unchanged(tmp_path, monkeypatch):
    argv = _launch(
        tmp_path, monkeypatch, {"engine": "desktop", "demo": False, "background": True, "use_pipeline": True}
    )
    assert "--engine" not in argv and "--background" in argv and "--pipeline" in argv


def test_engine_setting_is_whitelisted_and_changes_readiness(tmp_path, monkeypatch):
    import server.runner as runner
    from core import readiness

    assert runner.clean_settings({"engine": "api"})["engine"] == "api"
    assert runner.clean_settings({"engine": "rm -rf /"})["engine"] == "desktop"
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    desktop = readiness.summarize(readiness.collect({}, profile_dir=str(tmp_path), engine="desktop"))
    api = readiness.summarize(readiness.collect({"GEMINI_API_KEY": "k"}, profile_dir=str(tmp_path), engine="api"))
    assert "Signed in to Claude and Gemini" in desktop["missing"]
    assert api["ready"] is True and api["missing"] == []  # only a key is needed in API mode


def test_api_runs_show_their_own_project_folder(tmp_path, monkeypatch):
    from core import project_view

    monkeypatch.delenv("PROJECT_DIR", raising=False)
    assert project_view.project_dir_for(str(tmp_path / "run"), "api") == str(tmp_path / "run" / "project")


def test_finish_is_refused_for_empty_projects_and_broken_links_but_never_forever(tmp_path):
    project = tmp_path / "p"
    project.mkdir()
    check = ae.make_finish_validator(str(project), max_rejections=2)
    ok, why = check(None, {})
    assert not ok and "empty" in why
    (project / "index.html").write_text(
        '<link href="style.css" rel="stylesheet"><script src="app.js"></script><script src="https://cdn.example/x.js"></script>'
        '<a href="#top">top</a><img src="data:image/png;base64,AAAA">'
    )
    ok, why = check(None, {})
    assert not ok and "style.css" in why and "app.js" in why and "cdn.example" not in why and "#top" not in why
    ok, _ = check(None, {})  # third try: allowed through, so the agent can never be stuck here
    assert ok


def test_finish_accepted_when_links_resolve(tmp_path):
    project = tmp_path / "p"
    (project / "js").mkdir(parents=True)
    (project / "js" / "app.js").write_text("1")
    (project / "index.html").write_text('<script src="js/app.js"></script><script src="/js/app.js"></script>')
    assert ae.make_finish_validator(str(project))(None, {}) == (True, "")
    assert ae.missing_local_references(str(project)) == []


def test_run_refuses_early_finish_then_accepts_after_fix(runs_dir):
    code, model = run_main(
        ["--engine", "api", "a page"],
        [
            call("write_file", path="index.html", content='<script src="app.js"></script>'),
            call("finish", summary="done too early"),
            call("write_file", path="app.js", content="console.log(1)"),
            call("finish", summary="now it works"),
        ],
    )
    assert code == EXIT_OK and model.calls == 4
    run = next(runs_dir.iterdir())
    events = [json.loads(line) for line in (run / "audit.jsonl").read_text().splitlines()]
    assert any(e["event"] == "finish_rejected" for e in events)


def test_playbook_has_structured_steps_and_no_banned_words():
    text = ae.API_PLAYBOOK
    for section in ("1. PLAN", "2. BUILD", "3. VERIFY", "4. FINISH"):
        assert section in text
    assert "PLAN.md" in text and "README.md" in text
    banned = (
        "seamless",
        "leverage",
        "unlock",
        "empower",
        "supercharge",
        "elevate",
        "revolutionize",
        "cutting-edge",
        "game-changer",
        "effortless",
        "robust",
        "delve",
    )
    low = text.lower()
    assert not any(word in low for word in banned)


def test_round_context_summarizes_files_commands_errors_and_goals(tmp_path):
    project = tmp_path / "p"
    project.mkdir()
    (project / "PLAN.md").write_text("# Plan\n- [x] Create layout\n- [ ] Add tests\n- [ ] Check links\n")
    rc = ae.RoundContext()
    rc.record_write("PLAN.md", "Wrote PLAN.md (50 chars)")
    rc.record_write("index.html", "Wrote index.html (120 chars)")
    rc.record_command("echo ok", "ok")
    rc.record_command("curl http://x", "BLOCKED: not allowed")
    summary = rc.format_summary(str(project))
    assert "[Round summary]" in summary
    assert "Files written (2): PLAN.md, index.html" in summary
    assert "`echo ok` -> ok" in summary
    assert "`curl http://x` -> blocked" in summary
    assert "Recent errors:" in summary
    assert "Add tests" in summary and "Check links" in summary
    assert "Create layout" not in summary
    assert len(summary) <= ae.MAX_CONTEXT_CHARS


def test_context_model_appends_summary_without_mutating_history(tmp_path):
    project = tmp_path / "p"
    project.mkdir()
    rc = ae.RoundContext()
    rc.record_write("index.html", "Wrote index.html (20 chars)")
    seen = []

    class RecordingModel:
        last_usage = {"prompt": 10}

        def generate(self, contents):
            seen.append(list(contents))
            return call("finish", summary="done")

    base = RecordingModel()
    wrapped = ae._ContextModel(base, rc, str(project))
    history = [types.Content(role="user", parts=[types.Part.from_text(text="start")])]
    wrapped.generate(history)
    assert len(history) == 1
    assert len(seen[0]) == 2
    assert "[Round summary]" in seen[0][-1].parts[0].text
    assert wrapped.last_usage == {"prompt": 10}


def test_missing_local_references_checks_css_urls(tmp_path):
    project = tmp_path / "p"
    (project / "css").mkdir(parents=True)
    (project / "css" / "bg.png").write_bytes(b"PNG")
    (project / "css" / "style.css").write_text(
        "body { background: url('bg.png'); }\n"
        ".icon { background: url('missing.svg'); }\n"
        ".ext { background: url('https://cdn.example/a.png'); }\n"
        ".inline { background: url('data:image/png;base64,AA'); }\n"
    )
    missing = ae.missing_local_references(str(project))
    assert missing == ["css/style.css refers to missing.svg"]


def test_find_empty_or_stub_files_catches_empty_and_stubs_without_todo_app_false_positive(tmp_path):
    project = tmp_path / "p"
    project.mkdir()
    (project / "empty.js").write_text("   \n\t ")
    (project / "stub.py").write_text("# TODO: implement later\npass\n")
    (project / "stub.html").write_text("<!-- placeholder -->\n")
    (project / "app.js").write_text("const todos = [{ text: 'TODO item', done: false }];\nconsole.log(todos);\n")
    (project / "README.md").write_text("# Todo App\nManage your TODO items.\n")
    (project / "logo.png").write_bytes(b"")
    problems = ae.find_empty_or_stub_files(str(project))
    assert "empty.js is empty" in problems
    assert "stub.py contains only comments or stub code" in problems
    assert "stub.html contains only comments or stub code" in problems
    assert not any("app.js" in p or "README.md" in p or "logo.png" in p for p in problems)


def test_finish_validator_rejects_stubs_and_caps_retries(tmp_path):
    project = tmp_path / "p"
    project.mkdir()
    (project / "app.js").write_text("// stub only\n")
    no_retry = ae.make_finish_validator(str(project), max_rejections=0)
    assert no_retry(None, {}) == (True, "")
    check = ae.make_finish_validator(str(project), max_rejections=1)
    ok, why = check(None, {})
    assert not ok and "app.js" in why
    assert check(None, {}) == (True, "")


def test_validate_run_id_rejects_traversal_and_separators():
    for bad in ("", " ", ".", "..", "../run", "a/b", "a\\b", "/abs/run", "run\x00x"):
        assert ae.validate_run_id(bad) is None, bad
    assert ae.validate_run_id("20261224-045200") == "20261224-045200"
    assert ae.validate_run_id("  run_01  ") == "run_01"


def test_resume_rejects_traversal_run_id(runs_dir, capsys):
    from core.cli import main

    code = main(["--engine", "api", "--resume", "../outside"], model_factory=lambda **kw: Scripted([]))
    assert code == EXIT_ERROR
    assert "Invalid run ID" in capsys.readouterr().out


def test_resume_recovers_from_corrupt_checkpoint_using_audit_log(runs_dir):
    run_id = "20261224-010203"
    run_dir = runs_dir / run_id
    project_dir = run_dir / "project"
    project_dir.mkdir(parents=True)
    (project_dir / "PLAN.md").write_text("# Plan\n- [ ] Finish app\n")
    (run_dir / "checkpoint.json").write_text("{corrupt json")
    (run_dir / "audit.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"event": "run_start", "fields": {"idea": "recovered app"}}),
                json.dumps({"event": "tool_call", "fields": {"tool": "write_file"}}),
                json.dumps({"event": "checkpoint", "fields": {"step": 3}}),
            ]
        )
        + "\n"
    )
    seen_messages = []

    class InspectModel:
        def generate(self, contents):
            seen_messages.append([p.text for c in contents for p in c.parts if getattr(p, "text", None)])
            return call("finish", summary="finished recovered run")

    from core.cli import main

    code = main(["--engine", "api", "--resume", run_id], model_factory=lambda **kw: InspectModel())
    assert code == EXIT_OK
    joined = "\n".join(seen_messages[0])
    assert "recovered app" in joined
    assert "PLAN.md" in joined
    assert "Finish app" in joined
    repaired = json.loads((run_dir / "checkpoint.json").read_text())
    assert repaired["idea"] == "recovered app" and repaired["step"] == 4
    events = [json.loads(line) for line in (run_dir / "audit.jsonl").read_text().splitlines()]
    assert any(
        e.get("event") == "resumed" and isinstance(e.get("fields"), dict) and e["fields"].get("recovered") is True
        for e in events
    )

