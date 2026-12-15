"""Regression tests for B3: security hardening gaps from verification report §8."""

from __future__ import annotations

from pathlib import Path

from core.api_engine import resolve_in_project
from core.audit import AuditLog, redact
from core.command_safety import check_command


def test_npm_20_char_token_is_redacted() -> None:
    tok20 = "npm" + "_" + "aB3dE5fG7hJ9kL1mN2pQ"
    assert len(tok20) == 24
    assert tok20 not in redact(f"NPM_TOKEN={tok20}")
    assert "[REDACTED]" in redact(f"NPM_TOKEN={tok20}")


def test_null_byte_in_command_and_path_is_blocked(tmp_path: Path) -> None:
    proj = str(tmp_path)
    res_cmd = check_command("echo ok\x00whoami", proj)
    assert res_cmd is not None and res_cmd.startswith("BLOCKED:")
    res_npm = check_command("npm run test\x00evil", proj)
    assert res_npm is not None and res_npm.startswith("BLOCKED:")
    assert resolve_in_project(proj, "ok.txt\x00evil") is None


def test_quoted_reserved_device_names_with_space_before_dot_blocked(tmp_path: Path) -> None:
    proj = str(tmp_path)
    for bad in ('type "CON .txt"', 'type "COM1 .log"', 'type "nul .md"'):
        res = check_command(bad, proj)
        assert res is not None and res.startswith("BLOCKED:"), f"Expected BLOCKED for {bad!r}, got {res!r}"
    for rel in ("CON .txt", "COM1 .log", "sub/nul .md"):
        assert resolve_in_project(proj, rel) is None, f"Expected None for {rel!r}"


def test_dangerous_npm_pip_git_flags_blocked_while_legit_commands_pass(tmp_path: Path) -> None:
    proj = str(tmp_path)
    blocked = [
        "npm install lodash --script-shell=powershell",
        "npm --script-shell=cmd.exe run build",
        "npm config set script-shell bash",
        "npm config set registry https://evil.example",
        "pip download requests",
        "pip wheel requests",
        "git diff --ext-diff",
    ]
    for cmd in blocked:
        res = check_command(cmd, proj)
        assert res is not None and res.startswith("BLOCKED:"), f"Expected BLOCKED for {cmd!r}, got {res!r}"

    allowed = [
        "npm test",
        "npm run build",
        "python -m pytest",
        "git status",
        "git diff",
        "git add .",
        'git commit -m "ok"',
    ]
    for cmd in allowed:
        res = check_command(cmd, proj)
        assert res is None, f"Expected allowed for {cmd!r}, got {res!r}"


def test_api_engine_resolve_in_project_normalizes_unicode(tmp_path: Path) -> None:
    proj = str(tmp_path)
    for rel in (
        "COM\u00b9",
        "LPT\u00b2",
        "a.txt\uff1astream",
        "\uff0e\uff0e/outside.txt",
        "..\uff0foutside.txt",
        "..\uff3coutside.txt",
        "\uff23\uff2f\uff2e",
        "\u0441redentials",
    ):
        assert resolve_in_project(proj, rel) is None, f"Expected None for {rel!r}"


def test_raw_browser_get_reply_event_masked_when_log_text_false(tmp_path: Path) -> None:
    log = AuditLog(str(tmp_path), run_id="r", mode="real", log_text=False)
    sample_text = "private model reply body"
    sample_secret = "npm" + "_" + "aB3dE5fG7hJ9kL1mN2pQ"
    entry = log.log(
        "browser_get_reply",
        app="claude",
        artifact="research_prompt",
        chars=len(sample_text),
        preview=f"Token={sample_secret} ok",
        text=sample_text,
    )
    assert entry["fields"]["app"] == "claude"
    assert entry["fields"]["artifact"] == "research_prompt"
    assert entry["fields"]["chars"] == len(sample_text)
    # Pre-redacted preview stays a redacted <=200-char string (matching test_browser_driver.py).
    assert "[REDACTED]" in entry["fields"]["preview"]
    assert sample_secret not in entry["fields"]["preview"]
    # Raw reply body field `text` is masked when log_text=False.
    assert isinstance(entry["fields"]["text"], dict)
    assert entry["fields"]["text"]["len"] == len(sample_text)
    assert sample_text not in str(entry)
