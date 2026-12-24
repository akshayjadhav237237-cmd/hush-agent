"""Tests for per-project run memory storage, redaction, injection, and CLI commands."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from core import cli
from core.run_memory import (
    MAX_ENTRIES,
    RunMemory,
    inject_memory_context,
    parse_memory_pair,
    project_slug,
)


def test_project_slug_is_safe_and_prevents_traversal(tmp_path: Path) -> None:
    slug_evil = project_slug("../../etc/passwd")
    assert ".." not in slug_evil
    assert "/" not in slug_evil
    assert "\\" not in slug_evil

    slug_win = project_slug(r"..\..\Windows\System32")
    assert ".." not in slug_win
    assert "\\" not in slug_win

    assert project_slug("") != ""
    assert project_slug("/a/app") != project_slug("/b/app")

    mem = RunMemory("../../outside", root_dir=str(tmp_path))
    assert os.path.commonpath([str(tmp_path.resolve()), str(Path(mem.path).resolve())]) == str(tmp_path.resolve())


def test_crud_persistence_and_atomic_write(tmp_path: Path) -> None:
    mem = RunMemory("demo-app", root_dir=str(tmp_path))
    assert mem.list_entries() == []

    first = mem.add("db", "Use SQLite", kind="decision", source="cli")
    assert first["id"].startswith("m")
    assert first["key"] == "db"
    assert first["value"] == "Use SQLite"

    # Upsert by normalized key keeps ID and updates value.
    updated_upsert = mem.add("DB", "Use Postgres", kind="decision", source="cli")
    assert updated_upsert["id"] == first["id"]
    assert updated_upsert["value"] == "Use Postgres"

    reloaded = RunMemory("demo-app", root_dir=str(tmp_path))
    entries = reloaded.list_entries()
    assert len(entries) == 1
    assert entries[0]["value"] == "Use Postgres"
    assert reloaded.get(first["id"])["key"] == "DB"

    # No temp files left behind after atomic write.
    leftovers = list(tmp_path.glob(".mem-*.tmp"))
    assert leftovers == []

    # Update by ID.
    upd = reloaded.update(first["id"], "Use DuckDB", kind="note")
    assert upd is not None
    assert upd["value"] == "Use DuckDB"
    assert upd["kind"] == "note"
    assert reloaded.update("missing-id", "nope") is None

    # Delete by ID.
    assert reloaded.delete("missing-id") is False
    assert reloaded.delete(first["id"]) is True
    assert reloaded.list_entries() == []

    # Clear removes all entries.
    reloaded.add("a", "one")
    reloaded.add("b", "two")
    assert reloaded.clear() == 2
    assert reloaded.list_entries() == []


def test_secret_redaction_via_audit_redact(tmp_path: Path) -> None:
    mem = RunMemory("secret-app", root_dir=str(tmp_path))
    fake_bearer = "Bearer supersecrettokenvalue12345"
    fake_sk = "sk-live-1234567890abcdef123456"
    fake_gh = "ghp_1234567890abcdefghij1234567890"

    e1 = mem.add("auth_header", f"Use {fake_bearer}")
    assert "[REDACTED]" in e1["value"]
    assert "supersecrettokenvalue12345" not in e1["value"]
    assert e1.get("redacted") is True

    e2 = mem.add("provider_note", f"Fallback uses {fake_sk} and {fake_gh}")
    assert fake_sk not in e2["value"]
    assert fake_gh not in e2["value"]
    assert e2["value"].count("[REDACTED]") == 2

    e3 = mem.add("password", "hunter2-plain-value")
    assert e3["value"] == "[REDACTED]"
    assert "hunter2-plain-value" not in e3["value"]
    assert e3.get("redacted") is True

    raw_on_disk = Path(mem.path).read_text(encoding="utf-8")
    assert "supersecrettokenvalue12345" not in raw_on_disk
    assert fake_sk not in raw_on_disk
    assert fake_gh not in raw_on_disk
    assert "hunter2-plain-value" not in raw_on_disk


def test_corrupt_file_is_ignored(tmp_path: Path) -> None:
    mem = RunMemory("corrupt-app", root_dir=str(tmp_path))
    Path(mem.path).write_text("{broken json", encoding="utf-8")
    assert mem.list_entries() == []

    Path(mem.path).write_text(
        json.dumps({"version": 1, "entries": [{"id": "m1", "key": "k", "value": "v"}, {"bad": True}]}),
        encoding="utf-8",
    )
    loaded = RunMemory("corrupt-app", root_dir=str(tmp_path)).list_entries()
    assert len(loaded) == 1
    assert loaded[0]["id"] == "m1"


def test_entry_cap_enforced(tmp_path: Path) -> None:
    mem = RunMemory("cap-app", root_dir=str(tmp_path))
    for i in range(MAX_ENTRIES + 10):
        mem.add(f"key_{i}", f"value_{i}")
    assert len(mem.list_entries()) == MAX_ENTRIES


def test_format_context_is_bounded_and_ranks_relevant_entries(tmp_path: Path) -> None:
    mem = RunMemory("rank-app", root_dir=str(tmp_path))
    mem.add("ui_theme", "Use dark mode")
    mem.add("database_engine", "Use SQLite in WAL mode")
    mem.add("export_format", "Generate CSV reports")

    summary = mem.format_context("SQLite database migration", max_chars=500, max_entries=2)
    lines = summary.splitlines()
    assert lines[0] == "Project memory (prior decisions and user answers):"
    assert "database_engine" in lines[1]
    assert len(lines) == 3
    assert len(summary) <= 500

    tight = mem.format_context("SQLite", max_chars=80, max_entries=5)
    assert len(tight) <= 80


def test_record_answer_and_inject_memory_context(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mem = RunMemory("inject-app", root_dir=str(tmp_path))
    assert mem.record_answer("Framework?", "  ") is None
    saved = mem.record_answer("Framework?", "FastAPI")
    assert saved is not None
    assert saved["kind"] == "answer"
    assert saved["source"] == "human"

    base_msg = "Build the API."
    injected = inject_memory_context(base_msg, "inject-app", query="FastAPI", root_dir=str(tmp_path))
    assert injected.startswith(base_msg)
    assert "FastAPI" in injected

    monkeypatch.setenv("HUSH_RUN_MEMORY", "0")
    assert inject_memory_context(base_msg, "inject-app", query="FastAPI", root_dir=str(tmp_path)) == base_msg


def test_parse_memory_pair_validation() -> None:
    assert parse_memory_pair("theme = dark") == ("theme", "dark")
    assert parse_memory_pair("url=https://example.com?a=1") == ("url", "https://example.com?a=1")
    with pytest.raises(ValueError):
        parse_memory_pair("no-equals")
    with pytest.raises(ValueError):
        parse_memory_pair("=value")
    with pytest.raises(ValueError):
        parse_memory_pair("key=")


def test_cli_memory_commands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("HUSH_HOME", str(tmp_path))

    # Empty show
    assert cli.main(["--memory", "show", "--memory-project", "proj-a"]) == 0
    assert "No memory entries" in capsys.readouterr().out

    # Add normal entry
    assert cli.main(["--memory", "add", "theme=dark mode", "--memory-project", "proj-a"]) == 0
    out = capsys.readouterr().out
    assert "Saved m" in out
    assert "theme = dark mode" in out

    # Add secret entry — redacted, never echoed
    secret = "sk-live-9876543210abcdef987654"
    assert cli.main(["--memory", "add", f"note=use {secret}", "--memory-project", "proj-a"]) == 0
    out = capsys.readouterr().out
    assert secret not in out
    assert "[REDACTED]" in out
    assert "redacted" in out.lower()

    # Show lists both entries
    assert cli.main(["--memory", "show", "--memory-project", "proj-a"]) == 0
    out = capsys.readouterr().out
    assert "theme = dark mode" in out
    assert "[REDACTED]" in out

    mem = RunMemory("proj-a")
    theme_entry = next(e for e in mem.list_entries() if e["key"] == "theme")
    eid = theme_entry["id"]

    # Update
    assert cli.main(["--memory", "update", eid, "light mode", "--memory-project", "proj-a"]) == 0
    assert "light mode" in capsys.readouterr().out

    # Update missing ID fails
    assert cli.main(["--memory", "update", "m0000000", "x", "--memory-project", "proj-a"]) == cli.EXIT_ERROR
    capsys.readouterr()

    # Delete
    assert cli.main(["--memory", "rm", eid, "--memory-project", "proj-a"]) == 0
    assert f"Deleted {eid}" in capsys.readouterr().out
    assert cli.main(["--memory", "rm", eid, "--memory-project", "proj-a"]) == cli.EXIT_ERROR
    capsys.readouterr()

    # Clear
    assert cli.main(["--memory", "clear", "--memory-project", "proj-a"]) == 0
    assert "Cleared 1 memory entries." in capsys.readouterr().out

    # Unknown subcommand and conflict checks
    assert cli.main(["--memory", "bogus", "--memory-project", "proj-a"]) == cli.EXIT_ERROR
    assert cli.main(["--memory", "show", "--demo"]) == cli.EXIT_ERROR


def test_cli_injects_memory_into_first_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HUSH_HOME", str(tmp_path))
    project_dir = tmp_path / "workspace" / "project"
    project_dir.mkdir(parents=True)
    monkeypatch.setenv("PROJECT_DIR", str(project_dir))
    monkeypatch.setattr(cli, "RUNS_DIR", str(tmp_path / "runs"))

    RunMemory(str(project_dir)).add("stack", "Use FastAPI and SQLite")

    captured: dict[str, str] = {}

    def fake_run_loop(ctx, desktop, registry, model, first_message, start_step=0):
        captured["first_message"] = first_message
        return 0

    from types import SimpleNamespace

    fake_desktop = SimpleNamespace(funcs=lambda: {})

    with (
        patch("core.tool_schema.build_tools", return_value=[]),
        patch("core.loop.run_loop", side_effect=fake_run_loop),
        patch("core.run_report.write_report", return_value=None),
        patch("core.replay.build_replay", return_value=None),
    ):
        rc = cli.main(
            ["--demo", "build a notes API"],
            model_factory=lambda **_: object(),
            desktop_factory=lambda **_: fake_desktop,
            test_mode=True,
        )

    assert rc == 0
    assert "Project memory (prior decisions and user answers):" in captured["first_message"]
    assert "Use FastAPI and SQLite" in captured["first_message"]
