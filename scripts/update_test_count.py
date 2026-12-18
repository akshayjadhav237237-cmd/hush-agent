"""Write the number of agent tests to src/data/testcount.ts, so the landing page never shows a stale count.

Run from the repository root after adding or removing tests:  python scripts/update_test_count.py
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def main() -> int:
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        cwd=ROOT / "agent",
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    match = re.search(r"(\d+) tests? collected", out)
    if not match:
        print("Could not count the tests; is pytest installed in this Python?")
        return 1
    count = int(match.group(1))
    target = ROOT / "src" / "data" / "testcount.ts"
    target.write_text(
        "/**\n"
        " * Number of automated agent tests (pytest --collect-only in agent/).\n"
        " * Written by scripts/update_test_count.py; do not edit by hand.\n"
        " */\n"
        f"export const TEST_COUNT: number = {count};\n",
        encoding="utf-8",
    )
    print(f"TEST_COUNT = {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
