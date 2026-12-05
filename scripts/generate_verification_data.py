"""Generate verification data and export real replay for Hush.

This script:
1. Parses verification/real_desktop_results.json.
2. Enforces strict physical verification provenance: an item is labeled
   "Verified on a real desktop" ONLY when evidence_kind == "physical_human",
   human_present is True, artifact_path points to an existing file, and its
   computed SHA-256 hex digest matches artifact_sha256 (and status == "PASS").
   Otherwise, the label is "Tests pass; not verified on a real desktop".
3. Exports typed structured data to src/data/verification.ts.
4. Optionally identifies the latest real run with an audit.jsonl in agent/runs/
   and invokes agent.export_replay to export public/replay_real.json when present.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
from typing import Any

# Ensure project root and agent directory are on sys.path
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENT_DIR = os.path.join(REPO_ROOT, "agent")
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)

from export_replay import export_replay  # type: ignore


VERIFICATION_JSON_PATH = os.path.join(REPO_ROOT, "verification", "real_desktop_results.json")
OUTPUT_TS_PATH = os.path.join(REPO_ROOT, "src", "data", "verification.ts")
RUNS_DIR = os.path.join(AGENT_DIR, "runs")
PUBLIC_REPLAY_REAL_PATH = os.path.join(REPO_ROOT, "public", "replay_real.json")

VERIFIED_LABEL = "Verified on a real desktop"
UNVERIFIED_LABEL = "Tests pass; not verified on a real desktop"
VALID_EVIDENCE_KINDS = frozenset(
    {
        "physical_human",
        "injected_input",
        "in_memory_unit",
        "http_probe",
        "tool_automated",
    }
)


def format_timestamp(ts_str: str) -> tuple[str, str]:
    """Parse ISO timestamp to return (YYYY-MM-DD, Month DD, YYYY)."""
    try:
        dt = datetime.datetime.fromisoformat(ts_str)
        iso_date = dt.strftime("%Y-%m-%d")
        human_date = dt.strftime("%B %d, %Y")
        return iso_date, human_date
    except Exception:
        fallback = ts_str.split("T")[0] if "T" in ts_str else ts_str[:10]
        return fallback, fallback


def compute_file_sha256(file_path: str) -> str:
    """Compute lowercase SHA-256 hex digest for a file on disk."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_physically_verified(entry: dict[str, Any], repo_root: str | None = None) -> bool:
    """Return True only when strict physical human verification proof is valid."""
    if entry.get("status", "PASS") != "PASS":
        return False
    if entry.get("evidence_kind") != "physical_human":
        return False
    if entry.get("human_present") is not True:
        return False

    artifact_path = entry.get("artifact_path")
    artifact_sha256 = entry.get("artifact_sha256")
    if not isinstance(artifact_path, str) or not artifact_path.strip():
        return False
    if not isinstance(artifact_sha256, str) or not artifact_sha256.strip():
        return False

    base_dir = repo_root if repo_root is not None else REPO_ROOT
    resolved_path = (
        artifact_path
        if os.path.isabs(artifact_path)
        else os.path.join(base_dir, artifact_path)
    )
    if not os.path.isfile(resolved_path):
        return False

    actual_sha256 = compute_file_sha256(resolved_path)
    return actual_sha256 == artifact_sha256.lower()


def generate_verification_ts(
    input_json_path: str | None = None,
    output_ts_path: str | None = None,
    repo_root: str | None = None,
) -> dict[str, Any]:
    """Parse verification/real_desktop_results.json and write src/data/verification.ts."""
    json_path = input_json_path if input_json_path is not None else VERIFICATION_JSON_PATH
    ts_path = output_ts_path if output_ts_path is not None else OUTPUT_TS_PATH
    base_dir = repo_root if repo_root is not None else REPO_ROOT

    if not os.path.exists(json_path):
        raise FileNotFoundError(f"Verification results not found at: {json_path}")

    with open(json_path, "r", encoding="utf-8") as f:
        raw_results = json.load(f)

    records: dict[str, dict[str, Any]] = {}
    verified_count = 0
    latest_dt: datetime.datetime | None = None
    latest_date_str = ""

    for feature_id, entry in raw_results.items():
        status = entry.get("status", "FAIL")
        ts = entry.get("timestamp", "")
        iso_date, human_date = format_timestamp(ts)

        try:
            cur_dt = datetime.datetime.fromisoformat(ts)
            if latest_dt is None or cur_dt > latest_dt:
                latest_dt = cur_dt
                latest_date_str = iso_date
        except Exception:
            if not latest_date_str:
                latest_date_str = iso_date

        verified = is_physically_verified(entry, repo_root=base_dir)
        if verified:
            verified_count += 1
            status_text = VERIFIED_LABEL
            status_text_long = f"{VERIFIED_LABEL} ({human_date})" if human_date else VERIFIED_LABEL
        else:
            status_text = UNVERIFIED_LABEL
            status_text_long = (
                f"{UNVERIFIED_LABEL} ({human_date})" if human_date else UNVERIFIED_LABEL
            )

        human_present_val = entry.get("human_present") is True
        records[feature_id] = {
            "feature_id": entry.get("feature_id", feature_id),
            "status": status,
            "verified": verified,
            "statusText": status_text,
            "statusTextLong": status_text_long,
            "timestamp": ts,
            "date": iso_date,
            "formattedDate": human_date,
            "evidence_kind": entry.get("evidence_kind"),
            "human_present": human_present_val,
            "artifact_path": entry.get("artifact_path"),
            "artifact_sha256": entry.get("artifact_sha256"),
            "detail": entry.get("detail", ""),
            "evidence_hash": entry.get("evidence_hash"),
            "screenshot_hash": entry.get("screenshot_hash"),
        }

    total_count = len(records)
    all_verified = (verified_count == total_count) and total_count > 0
    graph_stall_verified = bool(records.get("safety-graph-stall", {}).get("verified", False))

    if verified_count == 0:
        summary_text = (
            f"0 of {total_count} safety checks verified on a real desktop "
            "(tests pass; physical hardware verification pending)"
        )
    elif all_verified:
        summary_text = f"{verified_count} of {total_count} safety checks verified on a real desktop"
    else:
        summary_text = (
            f"{verified_count} of {total_count} safety checks verified on a real desktop "
            f"({total_count - verified_count} not verified on a real desktop)"
        )

    feature_id_union = (
        "\n".join(f'  | "{k}"' for k in records.keys()) if records else "  never"
    )

    ts_content = f"""// Generated by scripts/generate_verification_data.py
// Source: verification/real_desktop_results.json
// Do not edit manually. Re-run scripts/generate_verification_data.py to refresh.

export interface VerificationRecord {{
  feature_id: string;
  status: "PASS" | "FAIL" | string;
  verified: boolean;
  statusText: string;
  statusTextLong: string;
  timestamp: string;
  date: string;
  formattedDate: string;
  evidence_kind: string | null;
  human_present: boolean;
  artifact_path: string | null;
  artifact_sha256: string | null;
  detail: string;
  evidence_hash: string | null;
  screenshot_hash: string | null;
}}

export type VerificationFeatureId =
{feature_id_union};

export const VERIFICATION_RESULTS: Record<string, VerificationRecord> = {json.dumps(records, indent=2)};

export const VERIFICATION_ITEMS: VerificationRecord[] = Object.values(VERIFICATION_RESULTS);

export const TOTAL_VERIFIED_COUNT: number = {verified_count};

export const TOTAL_FEATURE_COUNT: number = {total_count};

export const IS_REAL_DESKTOP_VERIFIED: boolean = {str(all_verified).lower()};

export const GRAPH_STALL_VERIFIED: boolean = {str(graph_stall_verified).lower()};

export const LAST_VERIFICATION_DATE: string = {json.dumps(latest_date_str)};

export const verifiedCount: number = TOTAL_VERIFIED_COUNT;

export const totalCount: number = TOTAL_FEATURE_COUNT;

export const summary: string = {json.dumps(summary_text)};

/**
 * Check if a specific feature ID has passed physical real desktop verification.
 */
export function isDesktopVerified(featureId: string): boolean {{
  return VERIFICATION_RESULTS[featureId]?.verified ?? false;
}}

/**
 * Get human-readable verification status text for a feature ID.
 */
export function getVerificationStatus(featureId: string): string {{
  return VERIFICATION_RESULTS[featureId]?.statusText ?? "Not yet verified";
}}

/**
 * Retrieve full typed verification record for a feature ID.
 */
export function getVerificationRecord(featureId: string): VerificationRecord | undefined {{
  return VERIFICATION_RESULTS[featureId];
}}
"""

    os.makedirs(os.path.dirname(ts_path), exist_ok=True)
    with open(ts_path, "w", encoding="utf-8") as f:
        f.write(ts_content)

    print(f"[OK] Generated {ts_path} ({verified_count}/{total_count} verified)")
    return records


def find_latest_real_run(runs_dir: str) -> str:
    """Find the latest real run with an audit.jsonl in agent/runs/."""
    if not os.path.exists(runs_dir) or not os.path.isdir(runs_dir):
        raise FileNotFoundError(f"Runs directory not found: {runs_dir}")

    candidates: list[tuple[str, float, str]] = []
    for entry in os.listdir(runs_dir):
        full_dir = os.path.join(runs_dir, entry)
        if not os.path.isdir(full_dir):
            continue
        audit_file = os.path.join(full_dir, "audit.jsonl")
        if not os.path.exists(audit_file):
            continue

        try:
            with open(audit_file, "r", encoding="utf-8") as f:
                first_line = f.readline()
                if not first_line.strip():
                    continue
                data = json.loads(first_line)
                if data.get("mode") == "real":
                    candidates.append((full_dir, os.path.getmtime(full_dir), entry))
        except Exception:
            continue

    if not candidates:
        raise ValueError(f"No real runs with audit.jsonl found in {runs_dir}")

    candidates.sort(key=lambda x: x[1], reverse=True)
    selected_id = candidates[0][2]
    print(f"[OK] Identified latest real run: {selected_id}")
    return selected_id


def export_real_replay() -> dict[str, Any]:
    """Export latest real run as public/replay_real.json and verify it."""
    run_id = find_latest_real_run(RUNS_DIR)
    exported_replay_path = export_replay(RUNS_DIR, run_id)

    if not os.path.exists(exported_replay_path):
        raise FileNotFoundError(f"Replay export failed, missing: {exported_replay_path}")

    # Copy to public/replay_real.json
    os.makedirs(os.path.dirname(PUBLIC_REPLAY_REAL_PATH), exist_ok=True)
    shutil.copyfile(exported_replay_path, PUBLIC_REPLAY_REAL_PATH)

    # Validate public/replay_real.json
    with open(PUBLIC_REPLAY_REAL_PATH, "r", encoding="utf-8") as f:
        replay_data = json.load(f)

    mode = replay_data.get("mode")
    if mode != "real":
        raise ValueError(f"Expected replay mode 'real', got '{mode}' in {PUBLIC_REPLAY_REAL_PATH}")

    events = replay_data.get("events", [])
    print(
        f"[OK] Exported {PUBLIC_REPLAY_REAL_PATH}: mode={mode}, run_id={replay_data.get('run_id')}, events={len(events)}"
    )
    return replay_data


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate Hush verification TypeScript data.")
    parser.add_argument(
        "--export-replay",
        action="store_true",
        help="Also export the latest mode='real' run from agent/runs/ to public/replay_real.json.",
    )
    args = parser.parse_args(argv)

    print("=== Generating Verification Data ===")
    generate_verification_ts()
    if args.export_replay:
        export_real_replay()
    print("=== Done ===")


if __name__ == "__main__":
    main()
