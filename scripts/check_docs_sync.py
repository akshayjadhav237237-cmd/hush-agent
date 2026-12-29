"""Check that agent/README.md and docs/ARCHITECTURE_MAP.md stay in sync with the code.

Verifies (stdlib only, offline):
1. Every module in agent/core/*.py and agent/server/*.py (except __init__.py) is mentioned
   in both agent/README.md and docs/ARCHITECTURE_MAP.md.
2. Every EXIT_* constant defined in agent/core/constants.py is mentioned in both docs.
3. Every --flag registered with add_argument() in agent/core/cli.py is mentioned in agent/README.md.

Usage:
    python scripts/check_docs_sync.py
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _extract_exit_constants(constants_path: Path) -> list[str]:
    tree = ast.parse(constants_path.read_text(encoding="utf-8"), filename=str(constants_path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id.startswith("EXIT_"):
                names.append(node.target.id)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.startswith("EXIT_"):
                    names.append(target.id)
    return sorted(set(names))


def _extract_cli_flags(cli_path: Path) -> list[str]:
    tree = ast.parse(cli_path.read_text(encoding="utf-8"), filename=str(cli_path))
    flags: set[str] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_argument"
        ):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and arg.value.startswith("--"):
                    flags.add(arg.value)
    return sorted(flags)


def find_drift(root: Path = REPO_ROOT) -> list[str]:
    """Return a list of human-readable drift messages (empty when docs match code)."""
    agent_dir = root / "agent"
    readme_text = (agent_dir / "README.md").read_text(encoding="utf-8")
    arch_text = (root / "docs" / "ARCHITECTURE_MAP.md").read_text(encoding="utf-8")

    issues: list[str] = []
    for subdir in ("core", "server"):
        for mod in sorted((agent_dir / subdir).glob("*.py")):
            if mod.name == "__init__.py":
                continue
            if mod.name not in readme_text:
                issues.append(f"agent/README.md missing module: {subdir}/{mod.name}")
            if mod.name not in arch_text:
                issues.append(f"docs/ARCHITECTURE_MAP.md missing module: {subdir}/{mod.name}")

    for const in _extract_exit_constants(agent_dir / "core" / "constants.py"):
        if const not in readme_text:
            issues.append(f"agent/README.md missing exit constant: {const}")
        if const not in arch_text:
            issues.append(f"docs/ARCHITECTURE_MAP.md missing exit constant: {const}")

    for flag in _extract_cli_flags(agent_dir / "core" / "cli.py"):
        if flag not in readme_text:
            issues.append(f"agent/README.md missing CLI flag: {flag}")

    return issues


def main() -> int:
    issues = find_drift()
    if not issues:
        print("Docs sync OK: agent/README.md and docs/ARCHITECTURE_MAP.md match code.")
        return 0
    print(f"Docs sync found {len(issues)} drift item(s):")
    for item in issues:
        print(f"  - {item}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
