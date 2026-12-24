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

EXCLUDED_DIRS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "runs",
    "workspace",
    "htmlcov",
    ".idea",
    ".vscode",
    ".ipynb_checkpoints",
}
EXCLUDED_NAMES = {
    "settings.json",
    "pipeline.json",
    ".deps-installed",
    ".env",
    ".env.local",
    ".DS_Store",
    "Thumbs.db",
    "credentials.json",
    "secrets.json",
    "token.json",
    "cookies.json",
    "cookies.txt",
}  # per-user files and secrets are never shipped
EXCLUDED_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".log",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".crt",
    ".orig",
    ".rej",
    ".swp",
    ".tmp",
    ".bak",
    ".sqlite",
    ".sqlite3",
    ".db",
)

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


def _keep(path: Path, root: Path = ROOT) -> bool:
    try:
        rel_parts = path.relative_to(root).parts
    except ValueError:
        rel_parts = path.parts
    if any(part in EXCLUDED_DIRS or part.endswith("-profile") for part in rel_parts):
        return False
    name = path.name
    if name in EXCLUDED_NAMES:
        return False
    if name.startswith(".env") and name != ".env.example":
        return False
    if name.lower().endswith(EXCLUDED_SUFFIXES):
        return False
    return True


def collect_files(root: Path = ROOT, *, stats: dict[str, int] | None = None) -> list[tuple[Path, str]]:
    """Return (source path, path inside the bundle) pairs in a stable order."""
    pairs: list[tuple[Path, str]] = []
    skipped = 0

    def add(src: Path, arc: str) -> None:
        nonlocal skipped
        if not src.is_file():
            return
        if _keep(src, root):
            pairs.append((src, arc))
        else:
            skipped += 1

    for name in TOP_FILES:
        add(root / name, name)
    for name in AGENT_FILES:
        add(root / "agent" / name, f"agent/{name}")
    for folder in AGENT_DIRS:
        base = root / "agent" / folder
        for src in sorted(base.rglob("*")) if base.is_dir() else []:
            add(src, f"agent/{src.relative_to(root / 'agent').as_posix()}")
    for name in DOC_FILES:
        add(root / "docs" / name, f"docs/{name}")
    dist = root / "dist"
    for src in sorted(dist.rglob("*")) if dist.is_dir() else []:
        add(src, src.relative_to(root).as_posix())
    if stats is not None:
        stats["skipped"] = skipped
    return sorted(pairs, key=lambda p: p[1])


def _format_mb(num_bytes: int) -> str:
    return f"{num_bytes / 1_048_576:.2f} MB"


def build(root: Path, out: Path | None, stage: Path | None, dry_run: bool = False) -> int:
    version = read_version(root)
    stats: dict[str, int] = {}
    files = collect_files(root, stats=stats)
    if not any(arc == "dist/app.html" for _, arc in files):
        print("dist/app.html is missing. Run `npm run build` first.", file=sys.stderr)
        return 1
    readme = README_FIRST.format(version=version).replace("\n", "\r\n")
    readme_bytes = readme.encode("utf-8")
    raw_bytes = len(readme_bytes) + sum(src.stat().st_size for src, _ in files)
    total_files = len(files) + 1
    skipped = stats.get("skipped", 0)

    if dry_run:
        print(
            f"Dry run: hush-{version} | {total_files} files | "
            f"{_format_mb(raw_bytes)} uncompressed | {skipped} excluded"
        )
        return 0

    if stage is not None:
        if stage.exists():
            shutil.rmtree(stage)
        for src, arc in files:
            target = stage / arc
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, target)
        (stage / "READ-ME-FIRST.txt").write_bytes(readme_bytes)
        print(
            f"Staged hush-{version} in {stage}: {total_files} files "
            f"({_format_mb(raw_bytes)}, {skipped} excluded)"
        )

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:

            def put(arc: str, data: bytes) -> None:
                info = zipfile.ZipInfo(f"hush-{version}/{arc}", FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, data)

            put("READ-ME-FIRST.txt", readme_bytes)
            for src, arc in files:
                put(arc, src.read_bytes())
        zip_bytes = out.stat().st_size
        print(
            f"Wrote {out}: hush-{version} | {total_files} files | "
            f"{_format_mb(zip_bytes)} zip ({_format_mb(raw_bytes)} uncompressed, {skipped} excluded)"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the portable Windows bundle for Hush.")
    parser.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this repository)")
    parser.add_argument("--out", type=Path, help="write a zip file here")
    parser.add_argument("--stage", type=Path, help="also copy the files into this folder")
    parser.add_argument("--dry-run", action="store_true", help="list counts and size without writing files")
    args = parser.parse_args(argv)
    if not args.dry_run and args.out is None and args.stage is None:
        parser.error("give --out, --stage, and/or --dry-run")
    return build(args.root.resolve(), args.out, args.stage, dry_run=args.dry_run)


if __name__ == "__main__":
    sys.exit(main())
