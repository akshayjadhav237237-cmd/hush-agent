"""Single source of truth for supported Chromium browsers, discovery, profiles, and read-only login import."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.request import pathname2url

SUPPORTED_BROWSERS: tuple[str, ...] = ("chrome", "brave", "edge", "chromium")
AUTO_ORDER: tuple[str, ...] = ("brave", "chrome", "edge", "chromium")
VALID_BROWSER_SETTINGS: tuple[str, ...] = ("auto", *SUPPORTED_BROWSERS)

BROWSER_DISPLAY_NAMES: dict[str, str] = {
    "chrome": "Google Chrome",
    "brave": "Brave",
    "edge": "Microsoft Edge",
    "chromium": "Chromium",
}

BROWSER_PROFILE_FOLDER_NAMES: dict[str, str] = {
    "chrome": "chrome-profile",
    "brave": "brave-profile",
    "edge": "edge-profile",
    "chromium": "chromium-profile",
}

_LOGIN_FILES: tuple[str, ...] = (
    "Cookies",
    "Preferences",
    "Secure Preferences",
)

_LOGIN_DIRS: tuple[str, ...] = (
    "Network",
    "Local Storage",
    "IndexedDB",
    "Session Storage",
)

_SKIP_DIR_NAMES: frozenset[str] = frozenset(
    {
        "Cache",
        "Code Cache",
        "GPUCache",
        "CacheStorage",
        "Service Worker",
        "Crashpad",
        "ShaderCache",
        "GrShaderCache",
        "DawnCache",
        "GraphiteDawnCache",
    }
)

_SKIP_FILE_NAMES: frozenset[str] = frozenset(
    {
        "Login Data",
        "Login Data-journal",
        "Login Data For Account",
        "Web Data",
        "Web Data-journal",
        "History",
        "History-journal",
        "Bookmarks",
        "LOCK",
        "lockfile",
    }
)

_HOST_QUERY_SQL = "SELECT DISTINCT host_key FROM cookies"


class BrowserError(RuntimeError):
    """Base error for browser selection or profile operations."""


class UnsupportedBrowserError(BrowserError, ValueError):
    """Raised when a browser name is not supported."""


class BrowserNotFoundError(BrowserError, FileNotFoundError):
    """Raised when the selected browser executable cannot be found."""


@dataclass(frozen=True)
class BrowserInfo:
    name: str
    display_name: str
    exe_path: str | None
    profile_dir: str
    user_data_dir: str
    auto_selected: bool = False
    selection_source: str = "default"


@dataclass
class ProfileImportResult:
    ok: bool
    browser: str
    display_name: str
    source_user_data_dir: str
    dest_profile_dir: str
    source_profile: str | None = None
    copied_files: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    error: str | None = None


def supported_browsers_text() -> str:
    return ", ".join((*SUPPORTED_BROWSERS, "auto"))


def _local_app_data() -> str:
    env_val = os.getenv("LOCALAPPDATA", "").strip()
    if env_val:
        return os.path.abspath(env_val)
    if sys.platform == "win32":
        return os.path.abspath(os.path.expanduser(r"~\AppData\Local"))
    return os.path.abspath(os.path.expanduser("~/.config"))


def hush_data_root() -> str:
    """Base Hush browser-profile directory (%LOCALAPPDATA%\\Hush on Windows)."""
    if sys.platform == "win32" or os.getenv("LOCALAPPDATA", "").strip():
        return os.path.join(_local_app_data(), "Hush")
    return os.path.join(_local_app_data(), "hush")


def normalize_browser_name(raw: str | None, *, default: str = "chrome") -> str:
    cleaned = (raw or "").strip().lower()
    if not cleaned:
        return default
    if cleaned not in VALID_BROWSER_SETTINGS:
        raise UnsupportedBrowserError(
            f"Unsupported browser '{raw}'. Supported browsers: {supported_browsers_text()}."
        )
    return cleaned


def get_hush_profile_dir(browser_name: str) -> str:
    """Return Hush's isolated user-data-dir copy for the given browser."""
    name = normalize_browser_name(browser_name)
    if name == "auto":
        name = "chrome"
    folder = BROWSER_PROFILE_FOLDER_NAMES[name]
    return os.path.join(hush_data_root(), folder)


def get_user_data_dir(browser_name: str, *, platform: str | None = None) -> str:
    """Return the browser's everyday User Data directory on the host OS."""
    name = normalize_browser_name(browser_name)
    if name == "auto":
        name = "brave"
    plat = platform or sys.platform
    if plat == "win32" or os.getenv("LOCALAPPDATA", "").strip():
        local = _local_app_data()
        win_map = {
            "brave": os.path.join(local, "BraveSoftware", "Brave-Browser", "User Data"),
            "chrome": os.path.join(local, "Google", "Chrome", "User Data"),
            "edge": os.path.join(local, "Microsoft", "Edge", "User Data"),
            "chromium": os.path.join(local, "Chromium", "User Data"),
        }
        return win_map[name]
    if plat == "darwin":
        app_sup = os.path.expanduser("~/Library/Application Support")
        mac_map = {
            "brave": os.path.join(app_sup, "BraveSoftware", "Brave-Browser"),
            "chrome": os.path.join(app_sup, "Google", "Chrome"),
            "edge": os.path.join(app_sup, "Microsoft Edge"),
            "chromium": os.path.join(app_sup, "Chromium"),
        }
        return mac_map[name]
    cfg = os.path.expanduser("~/.config")
    linux_map = {
        "brave": os.path.join(cfg, "BraveSoftware", "Brave-Browser"),
        "chrome": os.path.join(cfg, "google-chrome"),
        "edge": os.path.join(cfg, "microsoft-edge"),
        "chromium": os.path.join(cfg, "chromium"),
    }
    return linux_map[name]


def _candidate_paths(browser_name: str, *, platform: str | None = None) -> list[str]:
    plat = platform or sys.platform
    if plat == "win32":
        pf = os.getenv("ProgramFiles", r"C:\Program Files")
        pf86 = os.getenv("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local = os.getenv("LOCALAPPDATA", "").strip() or os.path.expanduser(r"~\AppData\Local")
        win_cands = {
            "brave": [
                r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
                os.path.join(pf, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                os.path.join(pf86, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
                os.path.join(local, "BraveSoftware", "Brave-Browser", "Application", "brave.exe"),
            ],
            "chrome": [
                r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                os.path.join(pf, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(pf86, "Google", "Chrome", "Application", "chrome.exe"),
                os.path.join(local, "Google", "Chrome", "Application", "chrome.exe"),
            ],
            "edge": [
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                os.path.join(pf86, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(pf, "Microsoft", "Edge", "Application", "msedge.exe"),
                os.path.join(local, "Microsoft", "Edge", "Application", "msedge.exe"),
            ],
            "chromium": [
                os.path.join(pf, "Chromium", "Application", "chrome.exe"),
                os.path.join(pf86, "Chromium", "Application", "chrome.exe"),
                os.path.join(local, "Chromium", "Application", "chrome.exe"),
            ],
        }
        return list(dict.fromkeys(win_cands[browser_name]))
    if plat == "darwin":
        mac_cands = {
            "brave": ["/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"],
            "chrome": ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"],
            "edge": ["/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"],
            "chromium": ["/Applications/Chromium.app/Contents/MacOS/Chromium"],
        }
        return mac_cands[browser_name]
    return []


def _which_commands(browser_name: str) -> tuple[str, ...]:
    return {
        "brave": ("brave", "brave-browser"),
        "chrome": ("chrome", "google-chrome", "google-chrome-stable"),
        "edge": ("msedge", "microsoft-edge", "microsoft-edge-stable"),
        "chromium": ("chromium", "chromium-browser"),
    }[browser_name]


def _is_valid_exe_file(path: str | None) -> str | None:
    if not path or "\x00" in path:
        return None
    cleaned = os.path.expandvars(os.path.expanduser(path.strip()))
    if not cleaned or "\x00" in cleaned:
        return None
    resolved = os.path.realpath(cleaned)
    if os.path.exists(resolved) and os.path.isfile(resolved):
        return resolved
    return None


def find_browser_binary(
    browser_name: str,
    *,
    explicit_path: str | None = None,
    platform: str | None = None,
) -> str | None:
    """Locate executable path for a specific canonical browser name."""
    if explicit_path and explicit_path.strip():
        return _is_valid_exe_file(explicit_path)

    if browser_name == "chrome":
        for legacy_var in ("HUSH_CHROME_PATH", "CHROME_PATH"):
            legacy_val = os.getenv(legacy_var, "").strip()
            if legacy_val:
                hit = _is_valid_exe_file(legacy_val)
                if hit:
                    return hit

    for cand in _candidate_paths(browser_name, platform=platform):
        hit = _is_valid_exe_file(cand)
        if hit:
            return hit

    for cmd in _which_commands(browser_name):
        which_hit = shutil.which(cmd)
        valid = _is_valid_exe_file(which_hit)
        if valid:
            return valid
    return None


def resolve_browser(
    browser: str | None = None,
    *,
    exe_path: str | None = None,
    platform: str | None = None,
    require_exe: bool = False,
) -> BrowserInfo:
    """Resolve browser choice, executable, dedicated Hush profile, and source User Data dir.

    Precedence: explicit ``browser`` arg -> ``HUSH_BROWSER`` env -> default ``"chrome"``.
    Executable override: ``exe_path`` arg -> ``HUSH_BROWSER_PATH`` env -> (legacy chrome vars) -> auto-discovery.
    """
    if browser is not None and browser.strip():
        requested = normalize_browser_name(browser)
        source = "flag"
    elif os.getenv("HUSH_BROWSER", "").strip():
        requested = normalize_browser_name(os.getenv("HUSH_BROWSER"))
        source = "env"
    else:
        requested = "chrome"
        source = "default"

    override_raw = (exe_path or "").strip() or os.getenv("HUSH_BROWSER_PATH", "").strip()
    if override_raw:
        valid_override = _is_valid_exe_file(override_raw)
        if not valid_override:
            target_label = BROWSER_DISPLAY_NAMES.get(requested, requested)
            raise BrowserNotFoundError(
                f"Configured executable for {target_label} does not exist or is not a regular file: {override_raw}"
            )
        chosen = "chrome" if requested == "auto" else requested
        return BrowserInfo(
            name=chosen,
            display_name=BROWSER_DISPLAY_NAMES[chosen],
            exe_path=valid_override,
            profile_dir=get_hush_profile_dir(chosen),
            user_data_dir=get_user_data_dir(chosen, platform=platform),
            auto_selected=(requested == "auto"),
            selection_source="path_override",
        )

    if requested == "auto":
        for cand in AUTO_ORDER:
            found = find_browser_binary(cand, platform=platform)
            if found:
                return BrowserInfo(
                    name=cand,
                    display_name=BROWSER_DISPLAY_NAMES[cand],
                    exe_path=found,
                    profile_dir=get_hush_profile_dir(cand),
                    user_data_dir=get_user_data_dir(cand, platform=platform),
                    auto_selected=True,
                    selection_source=source,
                )
        if require_exe:
            raise BrowserNotFoundError(
                f"No supported browser executable found on system. Searched order: {', '.join(AUTO_ORDER)}."
            )
        return BrowserInfo(
            name="chrome",
            display_name=BROWSER_DISPLAY_NAMES["chrome"],
            exe_path=None,
            profile_dir=get_hush_profile_dir("chrome"),
            user_data_dir=get_user_data_dir("chrome", platform=platform),
            auto_selected=True,
            selection_source=source,
        )

    found_exe = find_browser_binary(requested, platform=platform)
    if require_exe and not found_exe:
        raise BrowserNotFoundError(
            f"{BROWSER_DISPLAY_NAMES[requested]} executable not found on system "
            f"(supported browsers: {supported_browsers_text()})."
        )
    return BrowserInfo(
        name=requested,
        display_name=BROWSER_DISPLAY_NAMES[requested],
        exe_path=found_exe,
        profile_dir=get_hush_profile_dir(requested),
        user_data_dir=get_user_data_dir(requested, platform=platform),
        auto_selected=False,
        selection_source=source,
    )


def _copy_file_shared(src: str, dst: str) -> tuple[bool, str | None]:
    """Copy a file without disturbing a running browser, using Win32 shared-read fallback on lock."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        shutil.copy2(src, dst)
        return True, None
    except OSError as exc:
        last_err = f"{type(exc).__name__}: {exc}"
        if sys.platform != "win32":
            return False, last_err

    # Fallback: open with FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE on Windows.
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        generic_read = 0x80000000
        share_all = 0x01 | 0x02 | 0x04
        open_existing = 3
        flag_backup = 0x02000000

        handle = kernel32.CreateFileW(src, generic_read, share_all, None, open_existing, flag_backup, None)
        invalid_handle = wintypes.HANDLE(-1).value
        if handle == invalid_handle or not handle:
            err_code = ctypes.get_last_error()
            return False, f"Win32 CreateFileW error {err_code}"

        try:
            buf = ctypes.create_string_buffer(65536)
            bytes_read = wintypes.DWORD(0)
            with open(dst, "wb") as out_f:
                while kernel32.ReadFile(handle, buf, 65536, ctypes.byref(bytes_read), None):
                    if bytes_read.value == 0:
                        break
                    out_f.write(buf.raw[: bytes_read.value])
            try:
                shutil.copystat(src, dst)
            except OSError:
                pass
            return True, None
        finally:
            kernel32.CloseHandle(handle)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _host_matches(host: str, target_domain: str) -> bool:
    h = host.strip().lower().lstrip(".")
    t = target_domain.strip().lower()
    return h == t or h.endswith("." + t)


def _read_cookie_hosts(db_path: str) -> set[str]:
    """Query ONLY host_key from Cookies DB opened read-only; never reads cookie values."""
    if not os.path.isfile(db_path):
        return set()

    def _query_ro(path: str) -> set[str]:
        uri = f"file:{pathname2url(os.path.abspath(path))}?mode=ro&immutable=1"
        con = sqlite3.connect(uri, uri=True, timeout=2.0)
        try:
            rows = con.execute(_HOST_QUERY_SQL).fetchall()
            return {str(row[0]).strip().lower() for row in rows if row and row[0]}
        finally:
            con.close()

    try:
        return _query_ro(db_path)
    except Exception:
        # Browser lock workaround: read-shared copy of DB into an isolated temp directory, then read-only query.
        with tempfile.TemporaryDirectory(prefix="hush_host_scan_") as tmp_dir:
            tmp_db = os.path.join(tmp_dir, "Cookies")
            ok, _ = _copy_file_shared(db_path, tmp_db)
            if not ok:
                return set()
            try:
                return _query_ro(tmp_db)
            except Exception:
                return set()


def _profile_cookies_path(profile_folder: str) -> str | None:
    for rel in (os.path.join("Network", "Cookies"), "Cookies"):
        cand = os.path.join(profile_folder, rel)
        if os.path.isfile(cand):
            return cand
    return None


def _select_source_profile(user_data_dir: str) -> tuple[str | None, list[str]]:
    """Choose the most recently used profile folder containing host_key entries for Claude and Google/Gemini."""
    local_state_path = os.path.join(user_data_dir, "Local State")
    info_cache: dict[str, dict[str, Any]] = {}
    last_active: list[str] = []
    if os.path.isfile(local_state_path):
        try:
            with open(local_state_path, encoding="utf-8") as f:
                raw = json.load(f)
            prof_block = raw.get("profile", {}) if isinstance(raw, dict) else {}
            if isinstance(prof_block.get("info_cache"), dict):
                info_cache = prof_block["info_cache"]
            if isinstance(prof_block.get("last_active_profiles"), list):
                last_active = [str(x) for x in prof_block["last_active_profiles"]]
        except Exception:
            pass

    candidates: list[str] = []
    seen: set[str] = set()
    for name in [*last_active, *info_cache.keys(), "Default"]:
        if name and name not in seen and os.path.isdir(os.path.join(user_data_dir, name)):
            candidates.append(name)
            seen.add(name)
    try:
        for entry in sorted(os.listdir(user_data_dir)):
            if entry not in seen and (entry == "Default" or entry.startswith("Profile ")):
                if os.path.isdir(os.path.join(user_data_dir, entry)):
                    candidates.append(entry)
                    seen.add(entry)
    except OSError:
        pass

    qualifying: list[tuple[float, str]] = []
    for folder in candidates:
        prof_path = os.path.join(user_data_dir, folder)
        cookies_db = _profile_cookies_path(prof_path)
        if not cookies_db:
            continue
        hosts = _read_cookie_hosts(cookies_db)
        has_claude = any(_host_matches(h, "claude.ai") for h in hosts)
        has_google = any(
            _host_matches(h, dom) for h in hosts for dom in ("gemini.google.com", "google.com")
        )
        if not (has_claude and has_google):
            continue
        meta = info_cache.get(folder, {}) if isinstance(info_cache.get(folder), dict) else {}
        active_ts = float(meta.get("active_time", 0.0) or 0.0)
        if active_ts <= 0.0:
            try:
                active_ts = os.path.getmtime(cookies_db)
            except OSError:
                active_ts = 0.0
        qualifying.append((active_ts, folder))

    if not qualifying:
        return None, candidates
    qualifying.sort(key=lambda item: item[0], reverse=True)
    return qualifying[0][1], candidates


def _mute_first_run_in_copied_prefs(prefs_path: str) -> None:
    """Adjust ONLY the copied Preferences file so Brave/Chrome does not pop welcome/restore prompts."""
    if not os.path.isfile(prefs_path):
        return
    try:
        with open(prefs_path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return
        browser_cfg = data.setdefault("browser", {})
        if isinstance(browser_cfg, dict):
            browser_cfg["has_seen_welcome_page"] = True
        profile_cfg = data.setdefault("profile", {})
        if isinstance(profile_cfg, dict):
            profile_cfg["exit_type"] = "Normal"
            profile_cfg["exited_cleanly"] = True
        with open(prefs_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception:
        pass


def import_browser_profile(
    browser: str | None = None,
    *,
    exe_path: str | None = None,
    source_user_data_dir: str | None = None,
    dest_profile_dir: str | None = None,
    log: Callable[[str], None] | None = None,
) -> ProfileImportResult:
    """Copy login-relevant files from owner's everyday browser profile into Hush's isolated copy.

    Never closes, restarts, or writes to the owner's browser directory. Stays 100% local.
    """
    info = resolve_browser(browser, exe_path=exe_path, require_exe=False)
    src_user_data = os.path.abspath(source_user_data_dir or info.user_data_dir)
    dst_profile = os.path.abspath(dest_profile_dir or info.profile_dir)

    if not os.path.isdir(src_user_data):
        return ProfileImportResult(
            ok=False,
            browser=info.name,
            display_name=info.display_name,
            source_user_data_dir=src_user_data,
            dest_profile_dir=dst_profile,
            error=f"{info.display_name} User Data directory not found at {src_user_data}.",
        )

    selected, candidates = _select_source_profile(src_user_data)
    if selected is None:
        return ProfileImportResult(
            ok=False,
            browser=info.name,
            display_name=info.display_name,
            source_user_data_dir=src_user_data,
            dest_profile_dir=dst_profile,
            error=(
                f"No {info.display_name} profile had cookies for both claude.ai and google.com/gemini "
                f"(checked {len(candidates)} profile folder(s))."
            ),
        )

    if log:
        log(f"Importing login state for {info.display_name} from profile folder '{selected}' -> {dst_profile}")

    os.makedirs(dst_profile, exist_ok=True)
    dst_default = os.path.join(dst_profile, "Default")
    os.makedirs(dst_default, exist_ok=True)
    src_profile_dir = os.path.join(src_user_data, selected)

    copied: list[str] = []
    skipped: list[str] = []

    def _do_copy(src_file: str, dst_file: str, rel_label: str) -> None:
        ok, err = _copy_file_shared(src_file, dst_file)
        if not ok:
            # Brief single retry if browser is mid-write
            time.sleep(0.15)
            ok, err = _copy_file_shared(src_file, dst_file)
        if ok:
            copied.append(rel_label)
        else:
            skipped.append(f"{rel_label} ({err})")

    local_state_src = os.path.join(src_user_data, "Local State")
    if os.path.isfile(local_state_src):
        _do_copy(local_state_src, os.path.join(dst_profile, "Local State"), "Local State")

    for fname in _LOGIN_FILES:
        src_f = os.path.join(src_profile_dir, fname)
        if os.path.isfile(src_f):
            _do_copy(src_f, os.path.join(dst_default, fname), os.path.join("Default", fname))

    for dname in _LOGIN_DIRS:
        src_d = os.path.join(src_profile_dir, dname)
        if not os.path.isdir(src_d):
            continue
        for root, dirs, files in os.walk(src_d):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIR_NAMES]
            rel_root = os.path.relpath(root, src_profile_dir)
            for fname in files:
                if fname in _SKIP_FILE_NAMES:
                    continue
                src_f = os.path.join(root, fname)
                rel_path = os.path.join("Default", rel_root, fname)
                _do_copy(src_f, os.path.join(dst_default, rel_root, fname), rel_path)

    _mute_first_run_in_copied_prefs(os.path.join(dst_default, "Preferences"))

    from core.readiness import record_login

    record_login(dst_profile, source="import", browser=info.name, source_profile=selected)

    return ProfileImportResult(
        ok=len(copied) > 0,
        browser=info.name,
        display_name=info.display_name,
        source_user_data_dir=src_user_data,
        dest_profile_dir=dst_profile,
        source_profile=selected,
        copied_files=copied,
        skipped_files=skipped,
    )


def forget_browser_profile(browser: str | None = None, *, profile_dir: str | None = None) -> bool:
    """Safely delete ONLY Hush's own isolated profile copy inside %LOCALAPPDATA%\\Hush."""
    base_real = os.path.realpath(hush_data_root())
    target_raw = profile_dir or get_hush_profile_dir(resolve_browser(browser, require_exe=False).name)
    target_real = os.path.realpath(target_raw)

    try:
        common = os.path.commonpath([base_real, target_real])
    except ValueError as exc:
        raise ValueError(f"Refusing to delete profile outside {base_real}: {target_real}") from exc

    if common != base_real or target_real == base_real:
        raise ValueError(f"Refusing to delete path not strictly inside {base_real}: {target_real}")

    folder_name = os.path.basename(target_real)
    if not folder_name.endswith("-profile"):
        raise ValueError(f"Refusing to delete non '*-profile' folder: {target_real}")

    if not os.path.exists(target_real):
        return False
    shutil.rmtree(target_real)
    return True
