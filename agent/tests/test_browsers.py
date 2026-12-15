"""Tests for core.browsers: browser resolution, profile import/forget, and diagnostics exclusion."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest


def _make_fake_cookies_db(db_path: Path, hosts: list[str]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db_path))
    try:
        con.execute("CREATE TABLE cookies (host_key TEXT NOT NULL, name TEXT NOT NULL, value TEXT, encrypted_value BLOB)")
        for idx, host in enumerate(hosts):
            con.execute(
                "INSERT INTO cookies (host_key, name, value, encrypted_value) VALUES (?, ?, ?, ?)",
                (host, f"c{idx}", "SECRET_COOKIE_VAL", b"SECRET_BLOB"),
            )
        con.commit()
    finally:
        con.close()


def test_resolver_precedence_auto_order_paths_and_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import browsers

    brave_exe = tmp_path / "brave.exe"
    chrome_exe = tmp_path / "chrome.exe"
    edge_exe = tmp_path / "msedge.exe"
    for p in (brave_exe, chrome_exe, edge_exe):
        p.write_text("exe", encoding="utf-8")

    # 1. Explicit browser beats env beats default ("chrome")
    monkeypatch.setenv("HUSH_BROWSER", "edge")
    monkeypatch.setenv("HUSH_BROWSER_PATH", str(edge_exe))
    res_flag = browsers.resolve_browser("chrome", exe_path=str(chrome_exe), platform="win32")
    assert res_flag.name == "chrome"
    assert res_flag.display_name == "Google Chrome"
    assert res_flag.exe_path == str(chrome_exe)

    # 2. HUSH_BROWSER_PATH directory / missing path fails fast cleanly
    bad_dir = tmp_path / "not_a_file"
    bad_dir.mkdir()
    monkeypatch.setenv("HUSH_BROWSER_PATH", str(bad_dir))
    with pytest.raises(browsers.BrowserNotFoundError, match="regular file"):
        browsers.resolve_browser("brave", platform="win32")
    monkeypatch.delenv("HUSH_BROWSER_PATH", raising=False)

    # 3. Unknown browser fails fast with supported list
    with pytest.raises(browsers.UnsupportedBrowserError, match="brave"):
        browsers.resolve_browser("firefox", platform="win32")
    with pytest.raises(browsers.UnsupportedBrowserError, match="chromium"):
        browsers.resolve_browser("safari", platform="win32")

    # 4. Auto order picks brave before chrome before edge before chromium
    orig_find = browsers.find_browser_binary
    def fake_find(name: str, **_kw: Any) -> str | None:
        return {"brave": str(brave_exe), "chrome": str(chrome_exe), "edge": str(edge_exe)}.get(name)

    monkeypatch.setattr(browsers, "find_browser_binary", fake_find)
    auto_res = browsers.resolve_browser("auto", platform="win32")
    assert auto_res.name == "brave"
    assert auto_res.display_name == "Brave"
    assert auto_res.auto_selected is True

    # If brave is absent, auto picks chrome next
    monkeypatch.setattr(browsers, "find_browser_binary", lambda n, **_kw: {"chrome": str(chrome_exe)}.get(n))
    auto_chrome = browsers.resolve_browser("auto", platform="win32")
    assert auto_chrome.name == "chrome"

    # 5. Legacy HUSH_CHROME_PATH and CHROME_PATH keep working for chrome
    monkeypatch.setattr(browsers, "find_browser_binary", orig_find)
    monkeypatch.delenv("HUSH_BROWSER", raising=False)
    monkeypatch.setattr(browsers, "_candidate_paths", lambda *_a, **_kw: [])
    monkeypatch.setattr(browsers.shutil, "which", lambda _cmd: None)
    monkeypatch.setenv("CHROME_PATH", str(chrome_exe))
    assert browsers.resolve_browser("chrome", platform="win32").exe_path == str(chrome_exe)
    monkeypatch.setenv("HUSH_CHROME_PATH", str(edge_exe))
    assert browsers.resolve_browser("chrome", platform="win32").exe_path == str(edge_exe)


def test_per_browser_profile_dir_and_accounts_use_resolver(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import accounts, browsers

    local_app = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    assert browsers.get_hush_profile_dir("chrome").endswith(os.path.join("Hush", "chrome-profile"))
    assert browsers.get_hush_profile_dir("brave").endswith(os.path.join("Hush", "brave-profile"))
    assert browsers.get_hush_profile_dir("edge").endswith(os.path.join("Hush", "edge-profile"))

    fake_brave = tmp_path / "brave.exe"
    fake_brave.write_text("exe", encoding="utf-8")
    monkeypatch.setenv("HUSH_BROWSER", "brave")
    monkeypatch.setenv("HUSH_BROWSER_PATH", str(fake_brave))
    assert accounts.find_chrome() == str(fake_brave)


def test_import_browser_profile_selects_mru_host_only_skips_caches_and_preserves_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import browsers

    src_root = tmp_path / "BraveUserData"
    dst_root = tmp_path / "Hush" / "brave-profile"
    local_app = tmp_path

    # Profile 1: only google.com (missing claude)
    p1 = src_root / "Profile 1"
    _make_fake_cookies_db(p1 / "Network" / "Cookies", [".google.com", "gemini.google.com"])

    # Profile 2: has both claude + gemini, active_time 100 (older)
    p2 = src_root / "Profile 2"
    _make_fake_cookies_db(p2 / "Network" / "Cookies", [".claude.ai", ".google.com"])
    (p2 / "Preferences").write_text(json.dumps({"browser": {}}), encoding="utf-8")

    # Default: has both claude.ai + gemini.google.com, active_time 500 (newest!)
    p_def = src_root / "Default"
    _make_fake_cookies_db(p_def / "Network" / "Cookies", [".claude.ai", "gemini.google.com"])
    (p_def / "Preferences").write_text(json.dumps({"browser": {}}), encoding="utf-8")
    (p_def / "Secure Preferences").write_text("{}", encoding="utf-8")
    (p_def / "Local Storage" / "leveldb").mkdir(parents=True)
    (p_def / "Local Storage" / "leveldb" / "000001.ldb").write_text("ls", encoding="utf-8")
    (p_def / "IndexedDB").mkdir()
    (p_def / "IndexedDB" / "idb.dat").write_text("idb", encoding="utf-8")
    (p_def / "Session Storage").mkdir()
    (p_def / "Session Storage" / "ss.dat").write_text("ss", encoding="utf-8")
    # Files/caches that MUST NOT be copied
    (p_def / "Login Data").write_text("PASSWORDS_DO_NOT_COPY", encoding="utf-8")
    (p_def / "Web Data").write_text("WEBDATA_DO_NOT_COPY", encoding="utf-8")
    (p_def / "Cache" / "Cache_Data").mkdir(parents=True)
    (p_def / "Cache" / "Cache_Data" / "f_001").write_text("cache", encoding="utf-8")
    (p_def / "Code Cache" / "js").mkdir(parents=True)
    (p_def / "Code Cache" / "js" / "idx").write_text("cc", encoding="utf-8")
    (p_def / "GPUCache").mkdir()
    (p_def / "GPUCache" / "data_0").write_text("gpu", encoding="utf-8")
    (p_def / "Service Worker" / "CacheStorage").mkdir(parents=True)
    (p_def / "Service Worker" / "CacheStorage" / "sw").write_text("sw", encoding="utf-8")
    (src_root / "Crashpad").mkdir()
    (src_root / "Crashpad" / "dump.dmp").write_text("dmp", encoding="utf-8")

    local_state = {
        "os_crypt": {"encrypted_key": "FAKE_ENC_KEY_PLACEHOLDER"},
        "profile": {
            "last_active_profiles": ["Profile 2", "Default"],
            "info_cache": {
                "Profile 1": {"name": "OnlyGoogle", "active_time": 999.0},
                "Profile 2": {"name": "OldWork", "active_time": 100.0},
                "Default": {"name": "MainWork", "active_time": 500.0},
            },
        },
    }
    (src_root / "Local State").write_text(json.dumps(local_state), encoding="utf-8")
    src_pref_before = (p_def / "Preferences").read_text(encoding="utf-8")

    # Spy on SQL queries executed against sqlite3 to guarantee only host_key is read
    executed_sql: list[str] = []
    real_connect = sqlite3.connect

    class SpyConn:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def execute(self, sql: str, *args: Any, **kwargs: Any) -> sqlite3.Cursor:
            executed_sql.append(sql)
            return self._inner.execute(sql, *args, **kwargs)

        def __getattr__(self, item: str) -> Any:
            return getattr(self._inner, item)

    monkeypatch.setattr(browsers.sqlite3, "connect", lambda *a, **kw: SpyConn(real_connect(*a, **kw)))
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))

    report = browsers.import_browser_profile(
        "brave",
        source_user_data_dir=str(src_root),
        dest_profile_dir=str(dst_root),
    )

    assert report.ok is True
    assert report.source_profile == "Default"
    assert executed_sql
    for sql in executed_sql:
        low = sql.lower()
        assert "host_key" in low
        assert "select *" not in low
        assert "encrypted_value" not in low
        assert " value" not in low

    # Copied login-relevant artifacts
    assert (dst_root / "Local State").is_file()
    copied_def = dst_root / "Default"
    assert (copied_def / "Network" / "Cookies").is_file()
    assert (copied_def / "Local Storage" / "leveldb" / "000001.ldb").is_file()
    assert (copied_def / "IndexedDB" / "idb.dat").is_file()
    assert (copied_def / "Session Storage" / "ss.dat").is_file()
    assert (copied_def / "Secure Preferences").is_file()
    # Copied Preferences has welcome suppression while source Preferences is untouched
    prefs_dst = json.loads((copied_def / "Preferences").read_text(encoding="utf-8"))
    assert prefs_dst["browser"]["has_seen_welcome_page"] is True
    assert (p_def / "Preferences").read_text(encoding="utf-8") == src_pref_before

    # Skipped caches and sensitive non-needed stores
    for skipped_rel in (
        "Login Data",
        "Web Data",
        "Cache",
        "Code Cache",
        "GPUCache",
        os.path.join("Service Worker", "CacheStorage"),
    ):
        assert not (copied_def / skipped_rel).exists()
    assert not (dst_root / "Crashpad").exists()


def test_forget_browser_profile_deletes_only_hush_copy_and_refuses_outside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import browsers

    local_app = tmp_path / "LocalAppData"
    hush_dir = local_app / "Hush"
    brave_prof = hush_dir / "brave-profile"
    (brave_prof / "Default").mkdir(parents=True)
    (brave_prof / "Default" / "Preferences").write_text("{}", encoding="utf-8")
    outside_dir = tmp_path / "DoNotDelete"
    outside_dir.mkdir()
    (outside_dir / "keep.txt").write_text("important", encoding="utf-8")

    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    assert browsers.forget_browser_profile("brave") is True
    assert not brave_prof.exists()

    # Refuses paths outside %LOCALAPPDATA%\Hush or non *-profile directories
    with pytest.raises(ValueError, match="inside"):
        browsers.forget_browser_profile("brave", profile_dir=str(outside_dir))
    assert (outside_dir / "keep.txt").is_file()

    non_profile = hush_dir / "something-else"
    non_profile.mkdir(parents=True)
    with pytest.raises(ValueError, match="profile"):
        browsers.forget_browser_profile("brave", profile_dir=str(non_profile))
    assert non_profile.is_dir()


def test_browser_driver_uses_selected_browser_wording_and_server_rejects_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import browser_driver as bd
    from core import browsers
    from server.runner import SettingsError, clean_settings, validate_settings

    # Server validation accepts allowed browsers and rejects unknown browser names
    for b in ("auto", "chrome", "brave", "edge", "chromium"):
        assert clean_settings({"browser": b})["browser"] == b
    with pytest.raises(SettingsError, match="browser"):
        validate_settings({"browser": "firefox"})

    # Missing Brave exe raises clear FileNotFoundError naming Brave
    monkeypatch.setattr(browsers, "find_browser_binary", lambda *_a, **_kw: None)
    drv = bd.BrowserDriver(browser="brave", profile_dir=str(tmp_path / "bp"))
    with pytest.raises(FileNotFoundError, match="Brave"):
        drv.ensure_browser()


def test_diagnostics_archive_never_includes_profile_dirs(tmp_path: Path) -> None:
    if sys.platform != "win32" or shutil.which("powershell") is None:
        pytest.skip("PowerShell diagnostics archive test runs on Windows hosts")

    repo_root = Path(__file__).resolve().parents[2]
    script = repo_root / "scripts" / "collect-diagnostics.ps1"
    assert script.is_file()

    fake_root = tmp_path / "fake_repo"
    fake_agent = fake_root / "agent"
    (fake_agent / "brave-profile" / "Default" / "Network").mkdir(parents=True)
    (fake_agent / "brave-profile" / "Default" / "Network" / "Cookies").write_text("COOKIE_BYTES", encoding="utf-8")
    (fake_agent / "brave-profile" / "Local State").write_text("STATE_BYTES", encoding="utf-8")
    (fake_agent / "runs" / "20261215-120000").mkdir(parents=True)
    (fake_agent / "runs" / "20261215-120000" / "REPORT.md").write_text("# Report\n", encoding="utf-8")
    (fake_root / "verification" / "chrome-profile").mkdir(parents=True)
    (fake_root / "verification" / "chrome-profile" / "selftest_leak.json").write_text("bad", encoding="utf-8")

    out_zip = tmp_path / "diag.zip"
    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script),
            "-AgentDir",
            str(fake_agent),
            "-OutZip",
            str(out_zip),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stderr + res.stdout
    with zipfile.ZipFile(out_zip) as zf:
        names = zf.namelist()
    assert not any("profile" in n.lower() or "cookies" in n.lower() or "local state" in n.lower() for n in names)


def test_import_records_locked_skipped_files_without_failing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import browsers

    src_root = tmp_path / "EdgeUserData"
    dst_root = tmp_path / "Hush" / "edge-profile"
    p_def = src_root / "Default"
    _make_fake_cookies_db(p_def / "Network" / "Cookies", [".claude.ai", "gemini.google.com"])
    (p_def / "Preferences").write_text("{}", encoding="utf-8")
    (p_def / "Secure Preferences").write_text("{}", encoding="utf-8")

    real_copy = browsers._copy_file_shared

    def flaky_copy(src: str, dst: str) -> tuple[bool, str | None]:
        if os.path.basename(src) == "Secure Preferences":
            return False, "locked by browser"
        return real_copy(src, dst)

    monkeypatch.setattr(browsers, "_copy_file_shared", flaky_copy)
    monkeypatch.setattr(browsers.time, "sleep", lambda _s: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    res = browsers.import_browser_profile("edge", source_user_data_dir=str(src_root), dest_profile_dir=str(dst_root))
    assert res.ok is True
    assert any("Secure Preferences" in entry and "locked" in entry for entry in res.skipped_files)


def test_cli_and_server_browser_options_and_selftest_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from core import browsers, cli, selftest

    # 1. Unknown --browser fails fast with exit 1 and supported list (no traceback)
    rc_bad = cli.main(["--browser", "firefox", "--plan-only", "idea"], test_mode=True)
    assert rc_bad == 1
    out_bad = capsys.readouterr().out
    assert "chrome" in out_bad and "brave" in out_bad

    # 2. selftest has both "browser" (main) and "chrome" (alias)
    assert "browser" in cli.SELFTEST_STAGES and "chrome" in cli.SELFTEST_STAGES
    assert "browser" in selftest.RUNNERS and "chrome" in selftest.RUNNERS

    # 3. --import-profile & --forget-browser-profile CLI wiring
    local_app = tmp_path / "LocalAppData"
    monkeypatch.setenv("LOCALAPPDATA", str(local_app))
    monkeypatch.setattr(
        browsers,
        "import_browser_profile",
        lambda b, **_kw: browsers.ProfileImportResult(
            ok=True,
            browser=str(b or "brave"),
            display_name="Brave",
            source_user_data_dir="src",
            dest_profile_dir=str(local_app / "Hush" / "brave-profile"),
            source_profile="Default",
            copied_files=["Local State"],
        ),
    )
    assert cli.main(["--browser", "brave", "--import-profile"], test_mode=True) == 0
    assert cli.main(["--browser", "brave", "--forget-browser-profile"], test_mode=True) == 0

    # 4. Server endpoints reject unknown browser and allow profile import
    fastapi = pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    from fastapi.testclient import TestClient

    from server import app as srv_app
    from server import runner as srv_runner

    monkeypatch.setenv("HUSH_RATE_LIMIT", "off")
    monkeypatch.setattr(srv_runner, "SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(srv_app, "security", srv_app.Security.from_env(os.environ))
    client = TestClient(srv_app.app, base_url="http://127.0.0.1:8765")

    bad_resp = client.put("/api/settings", json={"browser": "safari"})
    assert bad_resp.status_code == 422

    ok_resp = client.put("/api/settings", json={"browser": "brave", "import_profile": True})
    assert ok_resp.status_code == 200
    assert ok_resp.json()["settings"]["browser"] == "brave"
    assert ok_resp.json()["settings"]["import_profile"] is True

    imp_resp = client.post("/api/actions/import-profile", json={"browser": "brave"})
    assert imp_resp.status_code == 200
    assert imp_resp.json()["ok"] is True
    assert imp_resp.json()["source_profile"] == "Default"
    assert fastapi is not None
