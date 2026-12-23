"""Safe offline post-build verification gate for generated project directories."""

from __future__ import annotations

import json
import os
import py_compile
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.audit import redact

Runner = Callable[[list[str], str, float], tuple[int, str, str]]

SKIP_DIRS: frozenset[str] = frozenset({".git", "node_modules", ".venv", "venv", "__pycache__"})
MIN_README_CHARS = 40
REDACT_LIMIT = 400


def _default_runner(cmd: list[str], cwd: str, timeout: float) -> tuple[int, str, str]:
    """Run a command without a shell and convert OS/timeout errors into exit tuples."""
    try:
        completed = subprocess.run(
            cmd,
            cwd=cwd,
            shell=False,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return completed.returncode, completed.stdout or "", completed.stderr or ""
    except subprocess.TimeoutExpired:
        return -1, "", f"Command timed out after {timeout}s"
    except FileNotFoundError as exc:
        target = cmd[0] if cmd else ""
        return 127, "", f"Command not found: {target} ({exc})"
    except OSError as exc:
        return -1, "", f"OS error running command: {exc}"


def _elapsed_ms(start: float) -> int:
    return max(0, int((time.monotonic() - start) * 1000))


def _collect_files(root: Path) -> list[Path]:
    """Walk project directory while skipping VCS, cache, and dependency folders."""
    files: list[Path] = []
    for current, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            files.append(Path(current) / name)
    return files


def _check_readme(root: Path) -> dict[str, Any]:
    start = time.monotonic()
    readme_path = root / "README.md"
    if not readme_path.is_file():
        return {
            "name": "readme",
            "status": "warn",
            "detail": "README.md is missing.",
            "duration_ms": _elapsed_ms(start),
        }
    try:
        content = readme_path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError as exc:
        return {
            "name": "readme",
            "status": "warn",
            "detail": redact(f"Could not read README.md: {exc}", limit=REDACT_LIMIT),
            "duration_ms": _elapsed_ms(start),
        }
    if len(content) < MIN_README_CHARS:
        return {
            "name": "readme",
            "status": "warn",
            "detail": f"README.md is too short ({len(content)} chars; need >= {MIN_README_CHARS}).",
            "duration_ms": _elapsed_ms(start),
        }
    return {
        "name": "readme",
        "status": "pass",
        "detail": f"README.md present ({len(content)} chars).",
        "duration_ms": _elapsed_ms(start),
    }


def _check_python_syntax(root: Path, py_files: list[Path]) -> dict[str, Any]:
    start = time.monotonic()
    if not py_files:
        return {
            "name": "python_syntax",
            "status": "skip",
            "detail": "No Python files found.",
            "duration_ms": _elapsed_ms(start),
        }

    errors: list[str] = []
    with tempfile.TemporaryDirectory(prefix="hush_verify_pyc_") as tmpdir:
        for idx, py_file in enumerate(py_files):
            rel = py_file.relative_to(root).as_posix()
            cfile = os.path.join(tmpdir, f"mod_{idx}.pyc")
            try:
                py_compile.compile(str(py_file), cfile=cfile, doraise=True)
            except (py_compile.PyCompileError, SyntaxError, ValueError, OSError) as exc:
                errors.append(f"{rel}: {exc}")

    if errors:
        detail = redact("; ".join(errors), limit=REDACT_LIMIT)
        return {
            "name": "python_syntax",
            "status": "fail",
            "detail": detail,
            "duration_ms": _elapsed_ms(start),
        }
    return {
        "name": "python_syntax",
        "status": "pass",
        "detail": f"Compiled {len(py_files)} Python file(s) with no syntax errors.",
        "duration_ms": _elapsed_ms(start),
    }


def _is_python_test_file(path: Path) -> bool:
    name = path.name
    return name.startswith("test_") and name.endswith(".py") or name.endswith("_test.py")


def _excerpt_output(stdout: str, stderr: str) -> str:
    parts = [p.strip() for p in (stdout, stderr) if p and p.strip()]
    if not parts:
        return "No output captured."
    return redact("\n".join(parts), limit=REDACT_LIMIT)


def _check_python_tests(
    root: Path,
    py_files: list[Path],
    *,
    run_tests: bool,
    timeout_s: float,
    runner: Runner,
) -> dict[str, Any]:
    start = time.monotonic()
    if not run_tests:
        return {
            "name": "python_tests",
            "status": "skip",
            "detail": "Tests disabled (run_tests=False).",
            "duration_ms": _elapsed_ms(start),
        }
    test_files = [p for p in py_files if _is_python_test_file(p)]
    if not test_files:
        return {
            "name": "python_tests",
            "status": "skip",
            "detail": "No pytest test files found.",
            "duration_ms": _elapsed_ms(start),
        }

    cmd = [sys.executable, "-m", "pytest", "-q"]
    try:
        rc, stdout, stderr = runner(cmd, str(root), timeout_s)
    except subprocess.TimeoutExpired:
        return {
            "name": "python_tests",
            "status": "fail",
            "detail": f"Command timed out after {timeout_s}s",
            "duration_ms": _elapsed_ms(start),
        }
    except (FileNotFoundError, OSError) as exc:
        return {
            "name": "python_tests",
            "status": "fail",
            "detail": redact(f"Failed to run pytest: {exc}", limit=REDACT_LIMIT),
            "duration_ms": _elapsed_ms(start),
        }

    excerpt = _excerpt_output(stdout, stderr)
    if rc == 0:
        return {
            "name": "python_tests",
            "status": "pass",
            "detail": f"pytest passed ({len(test_files)} test file(s)). {excerpt}",
            "duration_ms": _elapsed_ms(start),
        }
    return {
        "name": "python_tests",
        "status": "fail",
        "detail": f"pytest exited with code {rc}: {excerpt}",
        "duration_ms": _elapsed_ms(start),
    }


def _check_node_project(root: Path) -> dict[str, Any]:
    start = time.monotonic()
    pkg_path = root / "package.json"
    if not pkg_path.is_file():
        return {
            "name": "node_check",
            "status": "skip",
            "detail": "No package.json found.",
            "duration_ms": _elapsed_ms(start),
        }

    try:
        raw = pkg_path.read_text(encoding="utf-8", errors="replace")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "name": "node_check",
            "status": "fail",
            "detail": redact(f"Invalid package.json: {exc}", limit=REDACT_LIMIT),
            "duration_ms": _elapsed_ms(start),
        }

    if not isinstance(data, dict):
        return {
            "name": "node_check",
            "status": "fail",
            "detail": "Invalid package.json: root must be a JSON object.",
            "duration_ms": _elapsed_ms(start),
        }

    scripts = data.get("scripts")
    test_script = scripts.get("test") if isinstance(scripts, dict) else None
    if isinstance(test_script, str) and test_script.strip():
        if "no test specified" in test_script.lower():
            return {
                "name": "node_check",
                "status": "warn",
                "detail": "package.json is valid JSON but only has the default placeholder test script.",
                "duration_ms": _elapsed_ms(start),
            }
        return {
            "name": "node_check",
            "status": "pass",
            "detail": redact(f"package.json valid with test script: {test_script.strip()}", limit=REDACT_LIMIT),
            "duration_ms": _elapsed_ms(start),
        }

    return {
        "name": "node_check",
        "status": "warn",
        "detail": "package.json is valid JSON but has no test script configured.",
        "duration_ms": _elapsed_ms(start),
    }


def verify_project(
    project_dir: str | Path,
    *,
    run_tests: bool = True,
    timeout_s: float = 30.0,
    runner: Runner | None = None,
) -> dict[str, Any]:
    """Run offline verification checks against a generated project directory."""
    root = Path(project_dir)
    if not root.is_dir():
        return {
            "status": "empty",
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "checks": [],
            "summary": "Project directory does not exist.",
        }

    files = _collect_files(root)
    if not files:
        return {
            "status": "empty",
            "passed": 0,
            "failed": 0,
            "skipped": 0,
            "checks": [],
            "summary": "Project directory is empty.",
        }

    active_runner = runner if runner is not None else _default_runner
    py_files = [p for p in files if p.suffix == ".py"]

    checks: list[dict[str, Any]] = [
        _check_readme(root),
        _check_python_syntax(root, py_files),
        _check_python_tests(
            root,
            py_files,
            run_tests=run_tests,
            timeout_s=timeout_s,
            runner=active_runner,
        ),
        _check_node_project(root),
    ]

    passed = sum(1 for c in checks if c["status"] == "pass")
    failed = sum(1 for c in checks if c["status"] == "fail")
    skipped = sum(1 for c in checks if c["status"] == "skip")
    warned = sum(1 for c in checks if c["status"] == "warn")

    if failed > 0:
        status = "failed"
    elif warned > 0:
        status = "partial"
    elif passed > 0:
        status = "verified"
    else:
        status = "empty"

    summary = f"{status}: {passed} passed, {failed} failed, {warned} warned, {skipped} skipped."
    return {
        "status": status,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "checks": checks,
        "summary": summary,
    }
