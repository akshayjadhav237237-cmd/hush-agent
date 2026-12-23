"""Tests for core.project_export."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest

from core.project_export import (
    MAX_PREVIEW_CHARS,
    SKIP_DIRS,
    build_project_zip,
    list_project_files,
    read_project_file,
    resolve_safe_file,
)


def _make_fake_api_key() -> str:
    """Build a synthetic secret token at runtime without embedding literal keys."""
    return "sk" + "-proj-" + ("AbCd1234" * 3)


def _try_symlink(target: Path, link_path: Path) -> bool:
    """Create a symlink if permitted by the OS, returning False otherwise."""
    try:
        os.symlink(target, link_path)
        return True
    except (OSError, NotImplementedError):
        return False


def test_list_project_files_filters_and_orders(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "z.txt").write_text("last", encoding="utf-8")
    (proj / "a.py").write_text("print(1)", encoding="utf-8")
    (proj / "src").mkdir()
    (proj / "src" / "main.ts").write_text("export const x = 1;\n", encoding="utf-8", newline="\n")

    # Sensitive files that must be skipped and counted.
    (proj / ".env").write_text("A=1", encoding="utf-8")
    (proj / ".env.local").write_text("B=2", encoding="utf-8")
    (proj / "credentials.json").write_text("{}", encoding="utf-8")
    (proj / "secrets.yaml").write_text("k: v", encoding="utf-8")
    (proj / "id_rsa").write_text("private", encoding="utf-8")
    (proj / "cert.pem").write_text("pem", encoding="utf-8")
    (proj / "priv.key").write_text("key", encoding="utf-8")
    (proj / "bundle.pfx").write_text("pfx", encoding="utf-8")
    ssh_dir = proj / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "config").write_text("Host *", encoding="utf-8")

    # SKIP_DIRS that must be skipped.
    for dname in SKIP_DIRS:
        d = proj / dname
        d.mkdir()
        (d / "ignored.txt").write_text("ignore", encoding="utf-8")

    outside = tmp_path / "outside.txt"
    outside.write_text("secret outside", encoding="utf-8")
    symlink_created = _try_symlink(outside, proj / "escape_link.txt")

    res = list_project_files(proj)
    paths = [f["path"] for f in res["files"]]
    assert paths == ["a.py", "src/main.ts", "z.txt"]
    assert res["total_bytes"] == len("print(1)") + len("export const x = 1;\n") + len("last")
    assert res["truncated"] is False
    # 8 sensitive files + 1 sensitive dir (.ssh)
    assert res["skipped_sensitive"] == 9
    if symlink_created:
        assert "escape_link.txt" not in paths


def test_list_project_files_truncation(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    for i in range(5):
        (proj / f"f{i}.txt").write_text(f"content-{i}", encoding="utf-8")

    res = list_project_files(proj, max_files=3)
    assert [f["path"] for f in res["files"]] == ["f0.txt", "f1.txt", "f2.txt"]
    assert res["truncated"] is True


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "   ",
        "../outside.txt",
        "src/../../outside.txt",
        "/etc/passwd",
        "\\windows\\system32\\config",
        "a\x00b.txt",
        "C:secret.txt",
        "file.txt:ads",
        "CON.txt",
        "NUL",
        "com1.log",
        "LPT9.txt ",
        ".env",
        ".env.production",
        "credentials.json",
        "secrets.json",
        "id_rsa",
        "id_rsa.pub",
        "server.pem",
        "server.key",
        "store.pfx",
        ".ssh/id_ed25519",
    ],
)
def test_resolve_safe_file_and_read_block_invalid_paths(tmp_path: Path, bad_path: str) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    with pytest.raises(ValueError):
        resolve_safe_file(proj, bad_path)
    with pytest.raises(ValueError):
        read_project_file(proj, bad_path)


def test_resolve_safe_file_blocks_symlink_escape(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("nope", encoding="utf-8")
    link = proj / "link.txt"
    if not _try_symlink(outside, link):
        pytest.skip("OS does not permit creating symlinks in this environment")

    with pytest.raises(ValueError):
        resolve_safe_file(proj, "link.txt")


def test_read_project_file_rejects_binary_and_oversized(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "bin.dat").write_bytes(b"hello\x00world")
    with pytest.raises(ValueError, match="Binary"):
        read_project_file(proj, "bin.dat")

    (proj / "big.txt").write_text("a" * 2048, encoding="utf-8")
    with pytest.raises(ValueError, match="maximum allowed size"):
        read_project_file(proj, "big.txt", max_bytes=1024)

    (proj / "sub").mkdir()
    with pytest.raises(ValueError, match="Not a regular file"):
        read_project_file(proj, "sub")


def test_read_project_file_redacts_secret_and_detects_language(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    fake_secret = _make_fake_api_key()
    (proj / "app.py").write_text(f"API_KEY = '{fake_secret}'\nprint('ok')\n", encoding="utf-8")

    res = read_project_file(proj, "app.py")
    assert res["path"] == "app.py"
    assert res["language"] == "python"
    assert res["truncated"] is False
    assert fake_secret not in res["content"]
    assert "[REDACTED]" in res["content"]
    assert "print('ok')" in res["content"]


def test_read_project_file_truncates_preview(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "long.txt").write_text("x" * (MAX_PREVIEW_CHARS + 500), encoding="utf-8")

    res = read_project_file(proj, "long.txt")
    assert res["truncated"] is True
    assert len(res["content"]) == MAX_PREVIEW_CHARS


def test_build_project_zip_filters_and_enforces_limits(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "README.md").write_text("# Hello\n", encoding="utf-8")
    (proj / "src").mkdir()
    (proj / "src" / "a.py").write_text("a = 1\n", encoding="utf-8")
    (proj / "src" / "b.py").write_text("b = " + "2" * 200 + "\n", encoding="utf-8")
    (proj / ".env").write_text("SECRET=1", encoding="utf-8")
    nm = proj / "node_modules"
    nm.mkdir()
    (nm / "pkg.js").write_text("module.exports = {};", encoding="utf-8")

    outside = tmp_path / "outside.txt"
    outside.write_text("outside", encoding="utf-8")
    _try_symlink(outside, proj / "escape.txt")

    zip_bytes, meta = build_project_zip(proj)
    assert meta["file_count"] == 3
    assert meta["skipped_sensitive"] == 1
    assert meta["truncated"] is False
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        names = sorted(zf.namelist())
    assert names == ["README.md", "src/a.py", "src/b.py"]

    # Enforce max_files.
    _, meta_files = build_project_zip(proj, max_files=2)
    assert meta_files["file_count"] == 2
    assert meta_files["truncated"] is True

    # Enforce max_bytes (only small files fit).
    small_zip, meta_bytes = build_project_zip(proj, max_bytes=30)
    assert meta_bytes["truncated"] is True
    assert meta_bytes["total_bytes"] <= 30
    with zipfile.ZipFile(io.BytesIO(small_zip), "r") as zf:
        assert "src/b.py" not in zf.namelist()
