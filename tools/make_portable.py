#!/usr/bin/env python3
"""Build the portable Windows bundle: a zip you can unpack anywhere and start with Start-Hush.bat.

It holds the agent code, the built dashboard (``dist/``), the start script and the main docs. It does not hold tests, run
history, settings, API keys or anything else from your machine. Python 3.10+ must be installed on the target computer;
Node.js is not needed because the dashboard is already built.

    npm run build
    python tools/make_portable.py --out release/hush-portable.zip
    python tools/make_portable.py --stage build/stage      # also leave an unzipped folder (used by packaging/hush.iss)

The zip is reproducible: file order and timestamps are fixed, so the same input gives the same bytes.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXED_TIME = (2020, 1, 1, 0, 0, 0)

AGENT_FILES = ("orchestrator.py", "requirements.txt", "requirements-api.txt", "README.md", "compare_runs.py", "export_replay.py")
AGENT_DIRS = ("core", "server", "config")
TOP_FILES = ("Start-Hush.bat", "README.md", "LICENSE", "CHANGELOG.md", "SECURITY.md")
DOC_FILES = ("REAL_RUN.md", "TROUBLESHOOTING.md", "SECURITY.md", "THREAT_MODEL.md")

EXCLUDED_DIRS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
EXCLUDED_NAMES = {"settings.json", "pipeline.json", ".deps-installed"}  # per-user files are never shipped
EXCLUDED_SUFFIXES = (".pyc", ".pyo", ".log")

README_FIRST = """HUSH - portable Windows bundle
==============================

1. Install Python 3.10 or newer from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
2. Double-click Start-Hush.bat. The first start installs Hush's Python packages (a few minutes), then opens the dashboard.
3. Open the Setup tab and follow the checks.

Nothing was installed system-wide by unpacking this folder, and nothing leaves your computer except the requests you make to
the model providers with your own keys. Delete the folder to remove Hush.

Version: {version}
Docs:    https://akshayjadhav237237-cmd.github.io/hush-agent/docs/
"""


def read_version(root: Path = ROOT) -> str:
    text = (root / "agent" / "core" / "version.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.MULTILINE)
    if not match:
        raise SystemExit("Could not read __version__ from agent/core/version.py")
    return match.group(1)


def _keep(path: Path) -> bool:
    return (
        not any(part in EXCLUDED_DIRS for part in path.parts)
        and path.name not in EXCLUDED_NAMES
        and not path.name.endswith(EXCLUDED_SUFFIXES)
    )


def collect_files(root: Path = ROOT) -> list[tuple[Path, str]]:
    """Return (source path, path inside the bundle) pairs in a stable order."""
    pairs: list[tuple[Path, str]] = []

    def add(src: Path, arc: str) -> None:
        if src.is_file() and _keep(src):
            pairs.append((src, arc))

    for name in TOP_FILES:
        add(root / name, name)
    for name in AGENT_FILES:
        add(root / "agent" / name, f"agent/{name}")
    for folder in AGENT_DIRS:
        base = root / "agent" / folder
        for src in sorted(base.rglob("*")):
            add(src, f"agent/{src.relative_to(root / 'agent').as_posix()}")
    for name in DOC_FILES:
        add(root / "docs" / name, f"docs/{name}")
    dist = root / "dist"
    for src in sorted(dist.rglob("*")) if dist.is_dir() else []:
        add(src, src.relative_to(root).as_posix())
    return sorted(pairs, key=lambda p: p[1])


def build(root: Path, out: Path | None, stage: Path | None) -> int:
    version = read_version(root)
    files = collect_files(root)
    if not any(arc == "dist/app.html" for _, arc in files):
        print("dist/app.html is missing. Run `npm run build` first.", file=sys.stderr)
        return 1
    readme = README_FIRST.format(version=version).replace("\n", "\r\n")

    if stage is not None:
        if stage.exists():
            shutil.rmtree(stage)
        for src, arc in files:
            target = stage / arc
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        (stage / "READ-ME-FIRST.txt").write_bytes(readme.encode("utf-8"))
        print(f"Staged {len(files) + 1} files in {stage}")

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:

            def put(arc: str, data: bytes) -> None:
                info = zipfile.ZipInfo(f"hush-{version}/{arc}", FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, data)

            put("READ-ME-FIRST.txt", readme.encode("utf-8"))
            for src, arc in files:
                put(arc, src.read_bytes())
        print(f"Wrote {out} ({out.stat().st_size / 1_048_576:.1f} MB, {len(files) + 1} files)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the portable Windows bundle for Hush.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this repository)")
    parser.add_argument("--out", type=Path, help="write a zip file here")
    parser.add_argument("--stage", type=Path, help="also copy the files into this folder")
    args = parser.parse_args(argv)
    if args.out is None and args.stage is None:
        parser.error("give --out and/or --stage")
    return build(args.root.resolve(), args.out, args.stage)


if __name__ == "__main__":
    sys.exit(main())
