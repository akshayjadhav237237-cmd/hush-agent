"""Regression tests for the bugs the independent verification run found (see docs/VERIFICATION_REPORT.md)."""

import json
from typing import Any
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

import core.cli as cli  # noqa: E402
import server.app as app_module  # noqa: E402
import server.runner as runner  # noqa: E402
from core import loop as loop_module  # noqa: E402
from core.api_engine import API_PLAYBOOK  # noqa: E402
from core.audit import redact  # noqa: E402
from core.checkpoint import RunState, save_checkpoint  # noqa: E402
from core.command_safety import ALLOWED_COMMANDS, check_command  # noqa: E402
from core.constants import EXIT_ERROR, EXIT_FAILSAFE  # noqa: E402
from core.model_client import ModelClient  # noqa: E402
from core.run_report import build_report  # noqa: E402

RUN_ID = "20261214-101500"
# Built at run time so no key-shaped string sits in the source file.
FAKE_SLACK = "xox" + "b-" + "1234567890-abcdefghij"
FAKE_AWS = "AK" + "IA" + "A" * 16
FAKE_NPM = "npm" + "_" + "a" * 36
FAKE_VERCEL = "vcp" + "_" + "b" * 24
SECRET = "ZZ" + "secret" + "value" + "123456"


class FailSafeException(Exception):  # noqa: N818 - the name is what core.killswitch.is_failsafe looks for
    """Stands in for pyautogui's exception of the same name."""


# -- the loop turns a mouse-corner fail-safe into exit code 2, wherever it fires -----------------------------------------


def test_run_loop_turns_a_failsafe_from_anywhere_into_exit_2(monkeypatch):
    def explode(*_args: Any, **_kwargs: Any) -> int:
        raise FailSafeException("PyAutoGUI fail-safe triggered")

    monkeypatch.setattr(loop_module, "_run_loop", explode)
    ctx = MagicMock()
    assert loop_module.run_loop(ctx, MagicMock(), {}, MagicMock(), "idea") == EXIT_FAILSAFE
    ctx.audit.log.assert_any_call("failsafe_abort")


def test_run_loop_still_raises_other_errors(monkeypatch):
    def explode(*_args: Any, **_kwargs: Any) -> int:
        raise RuntimeError("something else")

    monkeypatch.setattr(loop_module, "_run_loop", explode)
    with pytest.raises(RuntimeError):
        loop_module.run_loop(MagicMock(), MagicMock(), {}, MagicMock(), "idea")


# -- the model fallback is used, and it sticks ----------------------------------------------------------------------------


def _answer(text: str = "ok") -> Any:
    part = MagicMock()
    part.text = text
    content = MagicMock()
    content.parts = [part]
    candidate = MagicMock()
    candidate.finish_reason = "STOP"
    candidate.content = content
    resp = MagicMock()
    resp.candidates = [candidate]
    return resp


def test_the_fallback_model_answers_and_is_then_tried_first():
    asked: list[str] = []

    def generate_content(*, model: str, contents: Any, config: Any) -> Any:
        asked.append(model)
        if model == "primary":
            raise RuntimeError("503 UNAVAILABLE")
        return _answer("from the fallback")

    fake = MagicMock()
    fake.models.generate_content.side_effect = generate_content
    client = ModelClient("primary", [], client=fake, fallback_model="secondary", sleep=lambda _s: None, rand=lambda: 0.0)

    client.generate(["hello"])
    assert asked[-1] == "secondary"
    assert "primary" in asked  # it was tried (and retried) first

    asked.clear()
    client.generate(["hello again"])
    assert asked == ["secondary"]  # the next step does not pay for another round of retries on the model that is down


# -- the API engine tells the model which commands exist -------------------------------------------------------------------


def test_the_api_playbook_names_every_allowed_command_and_the_traps():
    for name in ALLOWED_COMMANDS:
        assert name in API_PLAYBOOK
    assert "python3" in API_PLAYBOOK  # it says to use `python`, never `python3`
    assert "pip install" in API_PLAYBOOK


# -- git options that run another program are refused ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "command",
    ["git --exec-path=. status", "git --upload-pack=evil status", "git --receive-pack=evil status"],
)
def test_git_options_that_run_a_program_are_blocked(command, tmp_path):
    verdict = check_command(command, str(tmp_path))
    assert verdict is not None and verdict.startswith("BLOCKED")


def test_plain_git_status_is_still_allowed(tmp_path):
    assert check_command("git status", str(tmp_path)) is None


# -- more token shapes are scrubbed, and so is the access token -------------------------------------------------------------


@pytest.mark.parametrize("token", [FAKE_SLACK, FAKE_AWS, FAKE_NPM, FAKE_VERCEL])
def test_more_token_shapes_are_redacted(token):
    cleaned = redact(f"leaked {token} here", limit=-1)
    assert token not in cleaned
    assert "[REDACTED]" in cleaned


def test_the_access_token_is_scrubbed_from_text_shown_in_the_browser(monkeypatch):
    monkeypatch.setenv("HUSH_ACCESS_TOKEN", "correct-horse-battery-staple")
    assert "correct-horse" not in runner.redact_text("the log said correct-horse-battery-staple once")


def test_redact_value_reaches_into_nested_values():
    cleaned = runner.redact_value({"a": [{"b": f"x {SECRET} y"}], "n": 3}, {"GEMINI_API_KEY": SECRET})
    assert SECRET not in json.dumps(cleaned)
    assert cleaned["n"] == 3


def test_the_run_report_redacts_the_idea():
    report = build_report("no-such-run-dir", 0, idea=f"use key {FAKE_NPM} please")
    assert FAKE_NPM not in report


# -- the control server scrubs events, reports and the run list ------------------------------------------------------------


@pytest.fixture()
def server_with_a_run(tmp_path, monkeypatch):
    runs_dir = tmp_path / "runs"
    run_dir = runs_dir / RUN_ID
    run_dir.mkdir(parents=True)
    entry = {"seq": 1, "event": "model_text", "fields": {"text": f"the key is {SECRET}"}}
    (run_dir / "audit.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")
    (run_dir / "REPORT.md").write_text(f"# Report\n\nIdea: {SECRET}\n", encoding="utf-8")
    save_checkpoint(str(run_dir), RunState(run_id=RUN_ID, idea=f"build with {SECRET}"))
    monkeypatch.setattr(runner, "RUNS_DIR", str(runs_dir))
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setitem(app_module.manager.secrets, "GEMINI_API_KEY", SECRET)
    return TestClient(app_module.app, base_url="http://localhost")


def test_events_do_not_carry_a_secret_the_server_holds(server_with_a_run):
    body = server_with_a_run.get(f"/api/runs/{RUN_ID}/events").text
    assert SECRET not in body
    assert "[REDACTED]" in body


def test_the_report_does_not_carry_a_secret_the_server_holds(server_with_a_run):
    response = server_with_a_run.get(f"/api/runs/{RUN_ID}/report")
    assert response.status_code == 200
    assert SECRET not in response.text


def test_the_run_list_does_not_carry_a_secret_the_server_holds(server_with_a_run):
    body = server_with_a_run.get("/api/runs").text
    assert SECRET not in body
    assert RUN_ID in body


# -- a missing API key is reported before anything is written -----------------------------------------------------------------


def test_a_missing_key_leaves_no_empty_run_folder_behind(tmp_path, monkeypatch, capsys):
    runs_dir = tmp_path / "runs"
    monkeypatch.setattr(cli, "RUNS_DIR", str(runs_dir))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert cli.main(["--demo", "--demo-answer", "SQLite", "a small todo app"]) == EXIT_ERROR
    assert "GEMINI_API_KEY environment variable is required" in capsys.readouterr().out
    assert not runs_dir.exists() or not list(runs_dir.iterdir())
