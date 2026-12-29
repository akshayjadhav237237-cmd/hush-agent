"""Offline drift guard ensuring agent/README.md and docs/ARCHITECTURE_MAP.md match the code."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "scripts" / "check_docs_sync.py"


def _load_checker() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_docs_sync", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_repo_docs_are_in_sync() -> None:
    checker = _load_checker()
    assert checker.find_drift(REPO_ROOT) == []


def test_find_drift_reports_missing_module_exit_and_flag(tmp_path: Path) -> None:
    checker = _load_checker()
    (tmp_path / "agent" / "core").mkdir(parents=True)
    (tmp_path / "agent" / "server").mkdir(parents=True)
    (tmp_path / "docs").mkdir(parents=True)

    (tmp_path / "agent" / "core" / "alpha.py").write_text("", encoding="utf-8")
    (tmp_path / "agent" / "server" / "srv.py").write_text("", encoding="utf-8")
    (tmp_path / "agent" / "core" / "constants.py").write_text(
        "EXIT_OK: int = 0\nEXIT_NEW = 99\n", encoding="utf-8"
    )
    (tmp_path / "agent" / "core" / "cli.py").write_text(
        "def p(parser):\n    parser.add_argument('--brand-new')\n", encoding="utf-8"
    )
    (tmp_path / "agent" / "README.md").write_text("alpha.py constants.py cli.py EXIT_OK\n", encoding="utf-8")
    (tmp_path / "docs" / "ARCHITECTURE_MAP.md").write_text(
        "alpha.py constants.py cli.py EXIT_OK\n", encoding="utf-8"
    )

    issues = checker.find_drift(tmp_path)
    assert "agent/README.md missing module: server/srv.py" in issues
    assert "docs/ARCHITECTURE_MAP.md missing module: server/srv.py" in issues
    assert "agent/README.md missing exit constant: EXIT_NEW" in issues
    assert "docs/ARCHITECTURE_MAP.md missing exit constant: EXIT_NEW" in issues
    assert "agent/README.md missing CLI flag: --brand-new" in issues
