"""Unit tests for core.project_verify offline post-build verification gate."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from core.project_verify import verify_project


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _check_by_name(result: dict, name: str) -> dict:
    for check in result["checks"]:
        if check["name"] == name:
            return check
    raise AssertionError(f"Check {name!r} not found in {result['checks']}")


def test_missing_or_empty_dir_returns_empty(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist"
    res_missing = verify_project(missing)
    assert res_missing["status"] == "empty"
    assert res_missing["passed"] == 0
    assert res_missing["failed"] == 0
    assert res_missing["checks"] == []

    empty = tmp_path / "empty_project"
    empty.mkdir()
    res_empty = verify_project(empty)
    assert res_empty["status"] == "empty"
    assert res_empty["passed"] == 0
    assert res_empty["failed"] == 0
    assert res_empty["checks"] == []


def test_valid_python_project_with_readme_and_passing_tests_is_verified(tmp_path: Path) -> None:
    _write(
        tmp_path / "README.md",
        "# Sample Project\n\nThis is a valid README with enough content to pass verification.\n",
    )
    _write(tmp_path / "app.py", "def add(a: int, b: int) -> int:\n    return a + b\n")
    _write(tmp_path / "tests" / "test_app.py", "from app import add\n\ndef test_add():\n    assert add(1, 2) == 3\n")

    seen_calls: list[tuple[list[str], str, float]] = []

    def fake_runner(cmd: list[str], cwd: str, timeout: float) -> tuple[int, str, str]:
        seen_calls.append((cmd, cwd, timeout))
        return 0, "1 passed in 0.02s\n", ""

    result = verify_project(tmp_path, runner=fake_runner, timeout_s=15.0)

    assert result["status"] == "verified"
    assert result["failed"] == 0
    assert result["passed"] >= 3
    assert len(seen_calls) == 1
    assert seen_calls[0][0][-3:] == ["-m", "pytest", "-q"]
    assert seen_calls[0][1] == str(tmp_path)
    assert seen_calls[0][2] == 15.0
    assert _check_by_name(result, "readme")["status"] == "pass"
    assert _check_by_name(result, "python_syntax")["status"] == "pass"
    assert _check_by_name(result, "python_tests")["status"] == "pass"
    assert _check_by_name(result, "node_check")["status"] == "skip"


def test_python_syntax_error_fails_with_filename(tmp_path: Path) -> None:
    _write(
        tmp_path / "README.md",
        "# Broken Project\n\nA README with sufficient descriptive text for the syntax test.\n",
    )
    _write(tmp_path / "src" / "broken_mod.py", "def oops(:\n    pass\n")

    result = verify_project(tmp_path, run_tests=False)

    assert result["status"] == "failed"
    assert result["failed"] == 1
    syntax_check = _check_by_name(result, "python_syntax")
    assert syntax_check["status"] == "fail"
    assert "broken_mod.py" in syntax_check["detail"]


def test_failing_pytest_redacts_secrets_in_output(tmp_path: Path) -> None:
    _write(
        tmp_path / "README.md",
        "# Secret Test Project\n\nContains enough README content to pass the readme check.\n",
    )
    _write(tmp_path / "test_secret.py", "def test_fail():\n    assert False\n")

    fake_token = "sk-" + "live-" + "1234567890abcdef"

    def fake_runner(cmd: list[str], cwd: str, timeout: float) -> tuple[int, str, str]:
        return 1, f"FAILED with token {fake_token}\n", ""

    result = verify_project(tmp_path, runner=fake_runner)

    assert result["status"] == "failed"
    tests_check = _check_by_name(result, "python_tests")
    assert tests_check["status"] == "fail"
    assert fake_token not in tests_check["detail"]
    assert "[REDACTED]" in tests_check["detail"]


def test_missing_readme_with_valid_python_is_partial(tmp_path: Path) -> None:
    _write(tmp_path / "main.py", "print('hello world')\n")

    result = verify_project(tmp_path, run_tests=False)

    assert result["status"] == "partial"
    assert result["failed"] == 0
    assert _check_by_name(result, "readme")["status"] == "warn"
    assert _check_by_name(result, "python_syntax")["status"] == "pass"


def test_invalid_package_json_fails(tmp_path: Path) -> None:
    _write(
        tmp_path / "README.md",
        "# Bad Node Project\n\nValid README content for testing invalid package.json parsing.\n",
    )
    _write(tmp_path / "package.json", "{not valid json")

    result = verify_project(tmp_path, runner=lambda *_: (_ for _ in ()).throw(AssertionError("runner should not run")))

    assert result["status"] == "failed"
    node_check = _check_by_name(result, "node_check")
    assert node_check["status"] == "fail"
    assert "package.json" in node_check["detail"]


def test_valid_package_json_with_placeholder_test_warns_without_running_npm(tmp_path: Path) -> None:
    _write(
        tmp_path / "README.md",
        "# Node Placeholder Project\n\nEnough README content to pass the readme check cleanly.\n",
    )
    _write(
        tmp_path / "package.json",
        json.dumps(
            {
                "name": "demo-app",
                "version": "1.0.0",
                "scripts": {"test": 'echo "Error: no test specified" && exit 1'},
            }
        ),
    )

    def forbidden_runner(cmd: list[str], cwd: str, timeout: float) -> tuple[int, str, str]:
        raise AssertionError(f"Runner must not be invoked for npm placeholder: {cmd}")

    result = verify_project(tmp_path, runner=forbidden_runner)

    assert result["status"] == "partial"
    assert result["failed"] == 0
    node_check = _check_by_name(result, "node_check")
    assert node_check["status"] in ("warn", "skip")


def test_runner_timeout_fails_cleanly(tmp_path: Path) -> None:
    _write(
        tmp_path / "README.md",
        "# Timeout Project\n\nSufficient README content to verify runner timeout handling.\n",
    )
    _write(tmp_path / "test_slow.py", "def test_slow():\n    assert True\n")

    def timeout_runner(cmd: list[str], cwd: str, timeout: float) -> tuple[int, str, str]:
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=timeout)

    result = verify_project(tmp_path, runner=timeout_runner, timeout_s=2.5)

    assert result["status"] == "failed"
    tests_check = _check_by_name(result, "python_tests")
    assert tests_check["status"] == "fail"
    assert "timed out" in tests_check["detail"].lower()
