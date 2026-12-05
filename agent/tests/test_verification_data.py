"""Tests for strict physical verification provenance in scripts/generate_verification_data.py."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATOR_PATH = REPO_ROOT / "scripts" / "generate_verification_data.py"
REAL_RESULTS_PATH = REPO_ROOT / "verification" / "real_desktop_results.json"
COMMITTED_TS_PATH = REPO_ROOT / "src" / "data" / "verification.ts"


def _load_generator() -> Any:
    """Import scripts/generate_verification_data.py directly from disk."""
    spec = importlib.util.spec_from_file_location("generate_verification_data", GENERATOR_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen = _load_generator()


def _make_entry(
    *,
    feature_id: str = "sample-check",
    status: str = "PASS",
    evidence_kind: Any = "physical_human",
    human_present: Any = True,
    artifact_path: Any = None,
    artifact_sha256: Any = None,
) -> dict[str, Any]:
    """Construct a verification result fixture entry."""
    return {
        "feature_id": feature_id,
        "status": status,
        "timestamp": "2026-11-18T00:05:04.777967+05:30",
        "evidence_kind": evidence_kind,
        "human_present": human_present,
        "artifact_path": artifact_path,
        "artifact_sha256": artifact_sha256,
        "detail": "Synthetic test fixture",
        "evidence_hash": "sha256:0000",
        "screenshot_hash": None,
    }


def _run_generator_on(
    tmp_path: Path,
    payload: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], str]:
    """Write fixture JSON, run generator to temp TS file, and return (records, ts_text)."""
    json_path = tmp_path / "real_desktop_results.json"
    ts_path = tmp_path / "verification.ts"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    records = gen.generate_verification_ts(
        input_json_path=str(json_path),
        output_ts_path=str(ts_path),
        repo_root=str(tmp_path),
    )
    return records, ts_path.read_text(encoding="utf-8")


def _extract_ts_number(ts_text: str, name: str) -> int:
    match = re.search(rf"export const {name}: number = (\d+);", ts_text)
    assert match is not None, f"Missing {name} export in generated TS"
    return int(match.group(1))


def _extract_ts_bool(ts_text: str, name: str) -> bool:
    match = re.search(rf"export const {name}: boolean = (true|false);", ts_text)
    assert match is not None, f"Missing {name} export in generated TS"
    return match.group(1) == "true"


@pytest.mark.parametrize(
    "evidence_kind",
    ["injected_input", "in_memory_unit", "http_probe", "tool_automated", "simulated", None],
)
def test_non_physical_evidence_kind_not_verified(tmp_path: Path, evidence_kind: Any) -> None:
    artifact = tmp_path / "proof.png"
    data = b"real desktop screenshot bytes"
    artifact.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()

    entry = _make_entry(
        evidence_kind=evidence_kind,
        human_present=True,
        artifact_path=str(artifact),
        artifact_sha256=digest,
    )
    records, ts_text = _run_generator_on(tmp_path, {"sample-check": entry})

    assert records["sample-check"]["verified"] is False
    assert records["sample-check"]["statusText"] == "Tests pass; not verified on a real desktop"
    assert _extract_ts_number(ts_text, "TOTAL_VERIFIED_COUNT") == 0
    assert _extract_ts_bool(ts_text, "IS_REAL_DESKTOP_VERIFIED") is False
    assert "Verified on a real desktop" not in ts_text


@pytest.mark.parametrize("human_present", [False, None, 1, "true", 0])
def test_missing_or_non_true_human_present_not_verified(
    tmp_path: Path, human_present: Any
) -> None:
    artifact = tmp_path / "proof.png"
    data = b"proof payload"
    artifact.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()

    entry = _make_entry(
        evidence_kind="physical_human",
        human_present=human_present,
        artifact_path=str(artifact),
        artifact_sha256=digest,
    )
    records, ts_text = _run_generator_on(tmp_path, {"sample-check": entry})

    assert records["sample-check"]["verified"] is False
    assert records["sample-check"]["statusText"] == "Tests pass; not verified on a real desktop"
    assert _extract_ts_number(ts_text, "TOTAL_VERIFIED_COUNT") == 0
    assert _extract_ts_bool(ts_text, "IS_REAL_DESKTOP_VERIFIED") is False


def test_missing_artifact_file_not_verified(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.png"
    dir_path = tmp_path / "folder"
    dir_path.mkdir()
    dummy_sha = hashlib.sha256(b"anything").hexdigest()

    for bad_path in (None, "", "   ", str(missing), str(dir_path)):
        entry = _make_entry(
            evidence_kind="physical_human",
            human_present=True,
            artifact_path=bad_path,
            artifact_sha256=dummy_sha,
        )
        records, ts_text = _run_generator_on(tmp_path, {"sample-check": entry})
        assert records["sample-check"]["verified"] is False
        assert records["sample-check"]["statusText"] == "Tests pass; not verified on a real desktop"
        assert _extract_ts_number(ts_text, "TOTAL_VERIFIED_COUNT") == 0
        assert _extract_ts_bool(ts_text, "IS_REAL_DESKTOP_VERIFIED") is False


def test_artifact_hash_mismatch_not_verified(tmp_path: Path) -> None:
    artifact = tmp_path / "proof.png"
    artifact.write_bytes(b"actual artifact content")
    actual_sha = hashlib.sha256(b"actual artifact content").hexdigest()
    wrong_sha = hashlib.sha256(b"tampered content").hexdigest()

    for bad_sha in (None, "", wrong_sha, actual_sha[:16], f"sha256:{actual_sha}"):
        entry = _make_entry(
            evidence_kind="physical_human",
            human_present=True,
            artifact_path=str(artifact),
            artifact_sha256=bad_sha,
        )
        records, ts_text = _run_generator_on(tmp_path, {"sample-check": entry})
        assert records["sample-check"]["verified"] is False
        assert records["sample-check"]["statusText"] == "Tests pass; not verified on a real desktop"
        assert _extract_ts_number(ts_text, "TOTAL_VERIFIED_COUNT") == 0
        assert _extract_ts_bool(ts_text, "IS_REAL_DESKTOP_VERIFIED") is False


def test_fail_status_with_valid_physical_artifact_not_verified(tmp_path: Path) -> None:
    artifact = tmp_path / "proof.png"
    data = b"artifact"
    artifact.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()

    entry = _make_entry(
        status="FAIL",
        evidence_kind="physical_human",
        human_present=True,
        artifact_path=str(artifact),
        artifact_sha256=digest,
    )
    records, ts_text = _run_generator_on(tmp_path, {"sample-check": entry})

    assert records["sample-check"]["verified"] is False
    assert records["sample-check"]["statusText"] == "Tests pass; not verified on a real desktop"
    assert _extract_ts_number(ts_text, "TOTAL_VERIFIED_COUNT") == 0


def test_valid_physical_human_artifact_verified_count_1(tmp_path: Path) -> None:
    artifact = tmp_path / "captures" / "hotkey_real.png"
    artifact.parent.mkdir()
    data = b"physical keyboard Ctrl+Alt+K photo/capture proof"
    artifact.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()

    # Relative path resolved against repo_root (tmp_path)
    entry_rel = _make_entry(
        feature_id="physical-rel",
        evidence_kind="physical_human",
        human_present=True,
        artifact_path=os.path.join("captures", "hotkey_real.png"),
        artifact_sha256=digest,
    )
    records, ts_text = _run_generator_on(tmp_path, {"physical-rel": entry_rel})

    assert records["physical-rel"]["verified"] is True
    assert records["physical-rel"]["statusText"] == "Verified on a real desktop"
    assert _extract_ts_number(ts_text, "TOTAL_VERIFIED_COUNT") == 1
    assert _extract_ts_bool(ts_text, "IS_REAL_DESKTOP_VERIFIED") is True

    # Mixed payload: 1 verified + 1 unverified -> count 1, IS_REAL_DESKTOP_VERIFIED false
    entry_abs = _make_entry(
        feature_id="physical-abs",
        evidence_kind="physical_human",
        human_present=True,
        artifact_path=str(artifact),
        artifact_sha256=digest,
    )
    entry_unverified = _make_entry(
        feature_id="injected-check",
        evidence_kind="injected_input",
        human_present=False,
        artifact_path=None,
        artifact_sha256=None,
    )
    mixed_records, mixed_ts = _run_generator_on(
        tmp_path,
        {"physical-abs": entry_abs, "injected-check": entry_unverified},
    )

    assert mixed_records["physical-abs"]["verified"] is True
    assert mixed_records["physical-abs"]["statusText"] == "Verified on a real desktop"
    assert mixed_records["injected-check"]["verified"] is False
    assert mixed_records["injected-check"]["statusText"] == "Tests pass; not verified on a real desktop"
    assert _extract_ts_number(mixed_ts, "TOTAL_VERIFIED_COUNT") == 1
    assert _extract_ts_number(mixed_ts, "TOTAL_FEATURE_COUNT") == 2
    assert _extract_ts_bool(mixed_ts, "IS_REAL_DESKTOP_VERIFIED") is False


def test_repo_verification_files_are_honest_and_zero_verified(tmp_path: Path) -> None:
    raw = json.loads(REAL_RESULTS_PATH.read_text(encoding="utf-8"))
    assert len(raw) == 8

    for feature_id, item in raw.items():
        assert item["evidence_kind"] in gen.VALID_EVIDENCE_KINDS, feature_id
        assert isinstance(item["human_present"], bool), feature_id
        assert "artifact_path" in item
        assert "artifact_sha256" in item
        assert item["evidence_kind"] != "physical_human", feature_id
        assert item["human_present"] is False, feature_id

    out_ts = tmp_path / "repo_verification.ts"
    records = gen.generate_verification_ts(
        input_json_path=str(REAL_RESULTS_PATH),
        output_ts_path=str(out_ts),
        repo_root=str(REPO_ROOT),
    )
    generated_text = out_ts.read_text(encoding="utf-8")

    assert all(not r["verified"] for r in records.values())
    assert all(
        r["statusText"] == "Tests pass; not verified on a real desktop"
        for r in records.values()
    )
    assert _extract_ts_number(generated_text, "TOTAL_VERIFIED_COUNT") == 0
    assert _extract_ts_bool(generated_text, "IS_REAL_DESKTOP_VERIFIED") is False
    assert "Verified on a real desktop" not in generated_text

    committed_text = COMMITTED_TS_PATH.read_text(encoding="utf-8")
    assert _extract_ts_number(committed_text, "TOTAL_VERIFIED_COUNT") == 0
    assert _extract_ts_bool(committed_text, "IS_REAL_DESKTOP_VERIFIED") is False
    assert "Verified on a real desktop" not in committed_text
