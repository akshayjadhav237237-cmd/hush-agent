"""Tests for core.run_tags."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.run_tags import (
    MAX_NOTE_LEN,
    MAX_TAG_LEN,
    MAX_TAGS,
    filter_runs,
    get_run_meta,
    set_run_meta,
)


def _fake_secret() -> str:
    """Build a synthetic token at runtime matching core.audit.SECRET_PATTERNS."""
    return "sk-" + "test-" + ("ab12cd34" * 3)


def test_default_meta_for_new_run_dir(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-001"
    run_dir.mkdir()

    meta = get_run_meta(run_dir)
    assert meta == {"pinned": False, "tags": [], "note": ""}


def test_set_run_meta_missing_dir_raises_value_error(tmp_path: Path) -> None:
    missing_dir = tmp_path / "does-not-exist"
    with pytest.raises(ValueError, match="does not exist"):
        set_run_meta(missing_dir, pinned=True)


def test_set_run_meta_pinned_tags_and_note(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-002"
    run_dir.mkdir()

    secret = _fake_secret()
    raw_tags = [
        "  Smoke-Test! ",
        "smoke-test",
        "Alpha_1",
        "$$$",
        "a" * (MAX_TAG_LEN + 10),
        secret,
        *[f"tag-{i}" for i in range(MAX_TAGS + 5)],
    ]
    long_note = f"token={secret} " + ("x" * (MAX_NOTE_LEN + 50))

    updated = set_run_meta(run_dir, pinned=True, tags=raw_tags, note=long_note)

    assert updated["pinned"] is True
    assert len(updated["tags"]) == MAX_TAGS
    assert updated["tags"][0] == "smoke-test"
    assert updated["tags"][1] == "alpha_1"
    assert updated["tags"][2] == "a" * MAX_TAG_LEN
    assert updated["tags"][3] == "redacted"
    assert secret not in " ".join(updated["tags"])

    assert len(updated["note"]) == MAX_NOTE_LEN
    assert "[REDACTED]" in updated["note"]
    assert secret not in updated["note"]

    persisted = json.loads((run_dir / "meta.json").read_text(encoding="utf-8"))
    assert persisted == updated
    assert secret not in (run_dir / "meta.json").read_text(encoding="utf-8")


def test_partial_update_preserves_previous_fields(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-003"
    run_dir.mkdir()

    set_run_meta(run_dir, pinned=True, tags=["prod", "v1"], note="initial note")
    after_note = set_run_meta(run_dir, note="updated note")
    assert after_note == {"pinned": True, "tags": ["prod", "v1"], "note": "updated note"}

    after_pin = set_run_meta(run_dir, pinned=False)
    assert after_pin == {"pinned": False, "tags": ["prod", "v1"], "note": "updated note"}

    after_tags = set_run_meta(run_dir, tags=["v2"])
    assert after_tags == {"pinned": False, "tags": ["v2"], "note": "updated note"}


def test_corrupt_meta_json_handled_cleanly(tmp_path: Path) -> None:
    run_dir = tmp_path / "run-004"
    run_dir.mkdir()
    meta_path = run_dir / "meta.json"

    meta_path.write_text("{not valid json", encoding="utf-8")
    assert get_run_meta(run_dir) == {"pinned": False, "tags": [], "note": ""}

    meta_path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    assert get_run_meta(run_dir) == {"pinned": False, "tags": [], "note": ""}

    updated = set_run_meta(run_dir, pinned=True)
    assert updated == {"pinned": True, "tags": [], "note": ""}


def test_filter_runs_query_tag_pinned_and_sorting() -> None:
    runs = [
        {"run_id": "r1", "idea": "Build invoice app", "note": "slow start", "tags": ["ui", "v1"], "pinned": False},
        {"run_id": "r2", "idea": "Fix login bug", "note": "auth fix", "tags": ["bug", "v2"], "pinned": True},
        {"run_id": "r3", "idea": "Dashboard charts", "note": "needs INVOICE data", "tags": ["ui"], "pinned": True},
        {"run_id": "r4", "idea": "CLI export", "note": "done", "tags": ["cli"], "pinned": False},
    ]

    # Default preserves relative order within pinned and unpinned groups, pinned first.
    ordered = filter_runs(runs)
    assert [r["run_id"] for r in ordered] == ["r2", "r3", "r1", "r4"]

    # Query matches idea, run_id, or note case-insensitively.
    by_idea_note = filter_runs(runs, query="INVOICE")
    assert [r["run_id"] for r in by_idea_note] == ["r3", "r1"]

    by_id = filter_runs(runs, query="R4")
    assert [r["run_id"] for r in by_id] == ["r4"]

    # Exact tag match (case-insensitive).
    by_tag = filter_runs(runs, tag="UI")
    assert [r["run_id"] for r in by_tag] == ["r3", "r1"]

    # Pinned only.
    pinned = filter_runs(runs, pinned_only=True)
    assert [r["run_id"] for r in pinned] == ["r2", "r3"]

    # Combined filters.
    combined = filter_runs(runs, query="invoice", tag="ui", pinned_only=True)
    assert [r["run_id"] for r in combined] == ["r3"]
