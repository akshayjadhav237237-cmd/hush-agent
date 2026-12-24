"""Focused tests for project template presets and CLI/API engine wiring."""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest

from core import api_engine, cli
from core.constants import EXIT_ERROR
from core.project_templates import (
    PROJECT_TEMPLATES,
    TEMPLATE_IDS,
    TemplateError,
    format_template_context,
    format_template_list,
    get_template,
    inject_template_prompt,
    list_templates,
)
from core.prompts import SYSTEM_PLAYBOOK, build_first_message, requires_human_escalation

EXPECTED_IDS = ("web-app", "cli-tool", "api-service", "pwa", "landing-page")
BANNED_WORDS = (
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


def test_five_required_presets_and_fields() -> None:
    assert TEMPLATE_IDS == EXPECTED_IDS
    templates = list_templates()
    assert [t.id for t in templates] == list(EXPECTED_IDS)

    for tpl in templates:
        assert tpl.id
        assert tpl.name
        assert tpl.description
        assert tpl.stack
        assert tpl.folder_layout
        assert tpl.build_prompts
        assert tpl.done_criteria
        data = tpl.to_dict()
        assert data["id"] == tpl.id
        assert set(data.keys()) == {
            "id",
            "name",
            "description",
            "stack",
            "folder_layout",
            "build_prompts",
            "done_criteria",
        }


def test_template_copy_is_clean_and_safe() -> None:
    for tpl in PROJECT_TEMPLATES.values():
        context = format_template_context(tpl)
        assert not requires_human_escalation(context), f"Template {tpl.id} tripped escalation trigger"
        low = context.lower()
        for word in BANNED_WORDS:
            assert word not in low, f"Template {tpl.id} contains banned word: {word}"


def test_get_template_and_unknown_error() -> None:
    tpl = get_template("  CLI-Tool ")
    assert tpl.id == "cli-tool"

    for bad in ("unknown-preset", ""):
        with pytest.raises(TemplateError) as exc_info:
            get_template(bad)
        msg = str(exc_info.value)
        for tid in EXPECTED_IDS:
            assert tid in msg


def test_format_template_list_includes_all_presets() -> None:
    output = format_template_list()
    for tpl in PROJECT_TEMPLATES.values():
        assert tpl.id in output
        assert tpl.name in output


def test_inject_template_prompt_preserves_safety_rules() -> None:
    base = build_first_message("a habit tracker", demo=True)
    assert inject_template_prompt(base, None) == base

    tpl = get_template("web-app")
    injected = inject_template_prompt(base, tpl)
    assert SYSTEM_PLAYBOOK in injected
    assert "MANDATORY ESCALATION" in injected
    assert f"PROJECT TEMPLATE: {tpl.name} ({tpl.id})" in injected
    assert "Preferred stack:" in injected
    assert "Suggested folder layout:" in injected
    assert "Build steps:" in injected
    assert "Done criteria:" in injected
    assert injected.index("PROJECT TEMPLATE:") < injected.index("\nStart now.")
    for item in tpl.stack:
        assert item in injected
    for path in tpl.folder_layout:
        assert path in injected
    for criterion in tpl.done_criteria:
        assert criterion in injected


def test_cli_list_templates(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--list-templates"], test_mode=True)
    assert code == 0
    out = capsys.readouterr().out
    for tid in EXPECTED_IDS:
        assert tid in out


def test_cli_list_templates_conflicts(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--list-templates", "--demo"], test_mode=True)
    assert code == EXIT_ERROR
    assert "cannot be combined" in capsys.readouterr().out


def test_cli_unknown_template_fails_with_choices(capsys: pytest.CaptureFixture[str]) -> None:
    code = cli.main(["--demo", "--template", "not-real", "build a thing"], test_mode=True)
    assert code == EXIT_ERROR
    out = capsys.readouterr().out
    assert "Unknown template 'not-real'" in out
    for tid in EXPECTED_IDS:
        assert tid in out


def test_cli_demo_injects_template_and_logs_audit(tmp_path) -> None:
    captured: dict[str, str] = {}

    def fake_run_loop(ctx, _desktop, _registry, _model, first_message, start_step=0):
        captured["first_message"] = first_message
        captured["run_dir"] = ctx.run_dir
        return 0

    with (
        patch.object(cli, "RUNS_DIR", str(tmp_path / "runs")),
        patch("core.tool_schema.build_tools", return_value=[]),
        patch("core.loop.run_loop", side_effect=fake_run_loop),
        patch("core.model_client.ModelClient", return_value=object()),
        patch("core.killswitch.KillSwitch.start", return_value=True),
        patch("core.killswitch.KillSwitch.stop"),
        patch("core.run_report.write_report", return_value=None),
        patch("core.replay.build_replay", return_value=None),
    ):
        code = cli.main(
            ["--demo", "--template", "cli-tool", "csv summary utility"],
            model_factory=lambda **_kw: object(),
            test_mode=True,
        )

    assert code == 0
    msg = captured["first_message"]
    assert "PROJECT TEMPLATE: CLI Tool (cli-tool)" in msg
    assert "MANDATORY ESCALATION" in msg
    assert "argparse for subcommands and flags" in msg

    audit_path = os.path.join(captured["run_dir"], "audit.jsonl")
    with open(audit_path, encoding="utf-8") as f:
        events = [json.loads(line) for line in f if line.strip()]
    start_events = [e for e in events if e.get("event") == "run_start"]
    assert start_events
    assert start_events[0]["fields"]["template"] == "cli-tool"


def test_api_engine_injects_template_and_rejects_unknown(tmp_path, capsys: pytest.CaptureFixture[str]) -> None:
    bad_args = cli.parse_args(["--engine", "api", "--template", "nope", "build an api"])
    with patch("core.constants.RUNS_DIR", str(tmp_path / "runs")):
        bad_code = api_engine.run_api_engine(bad_args, "gemma", "gemma-4", model_factory=lambda **_kw: object())
    assert bad_code == EXIT_ERROR
    assert "Unknown template 'nope'" in capsys.readouterr().out

    captured: dict[str, str] = {}

    def fake_run_loop(ctx, _desktop, _registry, _model, first_message, start_step=0):
        captured["first_message"] = first_message
        return 0

    good_args = cli.parse_args(["--engine", "api", "--template", "api-service", "todo json api"])
    with (
        patch("core.constants.RUNS_DIR", str(tmp_path / "runs")),
        patch("core.api_engine.build_api_tools", return_value=[]),
        patch("core.loop.run_loop", side_effect=fake_run_loop),
        patch("core.killswitch.KillSwitch.start", return_value=True),
        patch("core.killswitch.KillSwitch.stop"),
        patch("core.run_report.write_report", return_value=None),
    ):
        good_code = api_engine.run_api_engine(good_args, "gemma", "gemma-4", model_factory=lambda **_kw: object())

    assert good_code == 0
    msg = captured["first_message"]
    assert api_engine.API_PLAYBOOK in msg
    assert "PROJECT TEMPLATE: API Service (api-service)" in msg
    assert "GET /health returns HTTP 200" in msg
    assert msg.index("PROJECT TEMPLATE:") < msg.index("\nStart now.")
