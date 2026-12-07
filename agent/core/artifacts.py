"""Artifact management and run resumption for Hush agent."""
import hashlib
import os
import re
from typing import Any, Optional

ARTIFACT_NAME_PATTERN: re.Pattern[str] = re.compile(
    r"^(research_prompt|research_report|claude_bootstrap|build_prompt_[1-9]|build_report_[1-9])$"
)
MAX_ARTIFACT_CHARS: int = 200_000


def is_valid_artifact_name(name: str) -> bool:
    """Return True if name matches allowed artifact pattern strictly."""
    if not isinstance(name, str):
        return False
    return bool(ARTIFACT_NAME_PATTERN.match(name))


def save_artifact(run_dir: str, name: str, text: str) -> str:
    """Save artifact text to disk, enforcing validation and character limit."""
    if not is_valid_artifact_name(name):
        return (
            f"ERROR: Invalid artifact name '{name}'. "
            "Allowed: research_prompt, research_report, claude_bootstrap, build_prompt_1..9, build_report_1..9."
        )

    text = text[:MAX_ARTIFACT_CHARS]
    artifacts_dir = os.path.join(run_dir, "artifacts")
    os.makedirs(artifacts_dir, exist_ok=True)

    path = os.path.join(artifacts_dir, f"{name}.txt")
    tmp_path = os.path.join(artifacts_dir, f"{name}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp_path, path)

    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"Saved {name} ({len(text)} chars, sha {sha})"


def load_artifact(run_dir: str, name: str) -> Optional[str]:
    """Load and return artifact content if it exists, otherwise None."""
    if not is_valid_artifact_name(name):
        return None

    path = os.path.join(run_dir, "artifacts", f"{name}.txt")
    if not os.path.isfile(path):
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def list_artifacts(run_dir: str) -> list[str]:
    """Return sorted list of valid artifact names found without .txt extension."""
    artifacts_dir = os.path.join(run_dir, "artifacts")
    if not os.path.isdir(artifacts_dir):
        return []

    try:
        entries = os.listdir(artifacts_dir)
    except OSError:
        return []

    found: list[str] = []
    for entry in entries:
        if entry.endswith(".txt"):
            stem = entry[:-4]
            if is_valid_artifact_name(stem):
                path = os.path.join(artifacts_dir, entry)
                if os.path.isfile(path):
                    found.append(stem)

    found.sort()
    return found


def build_resume_message(
    idea: str,
    artifacts: list[str],
    state: Any,
    browser: bool = False,
) -> str:
    """Generate prompt text resuming an interrupted run."""
    build_nums = [
        int(m.group(1))
        for name in artifacts
        if (m := re.match(r"^build_prompt_([1-9])$", name))
    ]
    report_nums = [
        int(m.group(1))
        for name in artifacts
        if (m := re.match(r"^build_report_([1-9])$", name))
    ]

    highest_build = max(build_nums) if build_nums else 0
    highest_report = max(report_nums) if report_nums else 0
    highest_round = max(highest_build, highest_report)

    if highest_round > 0:
        if highest_report >= highest_build and highest_report > 0:
            if highest_report < 9:
                next_stage = (
                    f"build prompt {highest_report + 1} for Antigravity "
                    f"(reviewing build_report_{highest_report})"
                )
            else:
                next_stage = "final verification and completion"
        elif highest_build < 9:
            if browser:
                next_stage = (
                    f"Antigravity build & snapshot build_report_{highest_build}, "
                    f"then build prompt {highest_build + 1} for Antigravity"
                )
            else:
                next_stage = f"build prompt {highest_build + 1} for Antigravity"
        else:
            next_stage = "final verification and completion"
    elif "research_report" in artifacts:
        next_stage = "build prompt 1 for Antigravity"
    elif "research_prompt" in artifacts:
        next_stage = "research report"
    elif "claude_bootstrap" in artifacts:
        next_stage = "research prompt (from claude_bootstrap)"
    else:
        next_stage = "research prompt"

    round_num = None
    if state is not None:
        if hasattr(state, "step") and isinstance(state.step, int):
            round_num = state.step
        elif hasattr(state, "round") and isinstance(state.round, int):
            round_num = state.round
        elif isinstance(state, dict) and isinstance(state.get("step"), int):
            round_num = state["step"]
        elif isinstance(state, dict) and isinstance(state.get("round"), int):
            round_num = state["round"]
        elif isinstance(state, int):
            round_num = state

    if round_num is None:
        round_num = highest_round if highest_round > 0 else 1

    existing_str = ", ".join(sorted(artifacts)) if artifacts else "none"

    phase_str = ""
    if state is not None and getattr(state, "phase", None):
        phase_str = f"- Current phase: {getattr(state, 'phase')}\n"

    browser_directive = ""
    if browser:
        browser_directive = (
            "\n- In browser workflow mode, use browser_send_artifact, "
            "antigravity_send_artifact, and snapshot_project for handoffs."
        )

    return (
        f"Resuming interrupted run:\n"
        f"- Original idea: {idea}\n"
        f"- Existing artifacts: {existing_str}\n"
        f"- Current build round: {round_num}\n"
        f"{phase_str}"
        f"- Next expected stage: {next_stage}\n\n"
        f"Directives:\n"
        f"- Finished stages MUST NOT be redone.\n"
        f"- Take a screenshot first to inspect current screen state.\n"
        f"- Use paste_artifact instead of re-typing long text."
        f"{browser_directive}"
    )


SNAPSHOT_SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", "graphify-out", ".venv", "venv", "dist", "build"})


def snapshot_text(project_dir: str, graph_report: str = "", max_files: int = 200) -> str:
    """Describe the project for Claude: file tree (bounded) plus the Graphify report."""
    lines: list[str] = []
    total = 0
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = sorted(d for d in dirs if d not in SNAPSHOT_SKIP_DIRS)
        rel_root = os.path.relpath(root, project_dir)
        for f in sorted(files):
            total += 1
            if len(lines) < max_files:
                path = f if rel_root == "." else os.path.join(rel_root, f).replace("\\", "/")
                try:
                    size = os.path.getsize(os.path.join(root, f))
                except OSError:
                    size = 0
                lines.append(f"- {path} ({size} bytes)")
    header = f"PROJECT STATE: {total} file(s)."
    if total > len(lines):
        lines.append(f"- ... and {total - len(lines)} more")
    tree = "\n".join(lines) if lines else "(no files yet)"
    report = graph_report.strip() or "(no Graphify report available)"
    return f"{header}\n\nFILES:\n{tree}\n\nGRAPH REPORT:\n{report}"
