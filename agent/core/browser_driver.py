"""Browser automation driver for Claude and Gemini via Chrome CDP and Playwright."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from typing import Any, Literal
from urllib.parse import urlparse

from core.artifacts import save_artifact
from core.audit import redact
from core.browsers import (
    BrowserError,
    get_hush_profile_dir,
    import_browser_profile,
    resolve_browser,
)
from core.killswitch import (
    check_failsafe,
    interruptible_sleep,
    is_failsafe,
    is_killed,
    resolve_live_pyautogui,
)
from core.notify import raise_if_denied_or_aborted
from core.process_tracker import ProcessTracker

DEFAULT_PROFILE_DIR = get_hush_profile_dir("chrome")
DEFAULT_PORT = 9222
SELECTORS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "selectors.json")


def load_selectors() -> dict[str, Any]:
    """Load selector definitions from config/selectors.json."""
    if os.path.exists(SELECTORS_PATH):
        try:
            with open(SELECTORS_PATH, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def find_chrome_binary(browser: str | None = None, exe_path: str | None = None) -> str | None:
    """Locate configured Chromium browser executable via core.browsers."""
    try:
        return resolve_browser(browser, exe_path=exe_path, require_exe=False).exe_path
    except BrowserError:
        return None


MAX_STALL_RELOADS = 4

# How the DOM agent is told what to look for, per target name used in this driver.
FIND_DESCRIPTIONS: dict[str, str] = {
    "prompt input": "the main message box where the user types a prompt",
    "send button": "the button that sends the typed message",
    "deep research confirm button": "the 'Start research' button that starts the research plan",
    "Deep Research option": "the 'Deep Research' entry in the open menu",
    "composer menu button": "the '+' (add / upload / tools) button next to the message box that opens a menu",
    "more tools item": "the 'More tools' entry in the open menu",
}
EDITABLE_TARGETS = frozenset({"prompt input"})
DEEP_RESEARCH_MIN_WAIT_SECONDS = 2400


def deep_research_wait_seconds() -> float:
    """How long Deep Research may run before Hush falls back to the normal chat (HUSH_DEEP_RESEARCH_MAX_MINUTES)."""
    try:
        minutes = float(os.getenv("HUSH_DEEP_RESEARCH_MAX_MINUTES", "").strip() or DEEP_RESEARCH_MIN_WAIT_SECONDS / 60)
    except ValueError:
        minutes = DEEP_RESEARCH_MIN_WAIT_SECONDS / 60
    return max(60.0, minutes * 60.0)


class BrowserDriver:
    """Manages dedicated Chromium browser process and Playwright CDP automation."""

    def __init__(
        self,
        profile_dir: str | None = None,
        port: int = DEFAULT_PORT,
        ask_human: Callable[[str], str] | None = None,
        audit: Any | None = None,
        kill: Any | None = None,
        sleep: Callable[[float], None] | None = None,
        clock: Callable[[], float] | None = None,
        process_tracker: ProcessTracker | None = None,
        pyautogui: Any | None = None,
        enforce_escalation: bool = True,
        background: bool = False,
        frame_dir: str | None = None,
        browser: str | None = None,
        browser_path: str | None = None,
        import_profile: bool | None = None,
        helper: Any | None = None,
        fresh_session: bool | None = None,
        quick_research: bool | None = None,
        memory: Any | None = None,
    ) -> None:
        self.helper = helper
        # Called with (x, y, kind) in physical screen pixels before a click, so the overlay's cursor can go there.
        self.cursor_hook: Callable[..., None] | None = None
        # Blocks while the person has paused the agent to take over (called before each click).
        self.pause_gate: Callable[[], Any] | None = None
        # Selectors the DOM agent found on this machine (core.selector_memory); tried before asking the model.
        self.memory = memory
        # Quick test mode: skip Deep Research (which can take 20+ minutes) and use the normal Gemini chat.
        self.quick_research = (
            quick_research
            if quick_research is not None
            else os.getenv("HUSH_QUICK_RESEARCH", "").strip().lower() in ("1", "true", "on", "yes")
        )
        # A new run starts in a brand-new browser window and closes the tabs left from earlier runs.
        self.fresh_session = (
            fresh_session
            if fresh_session is not None
            else os.getenv("HUSH_FRESH_WINDOW", "").strip().lower() not in ("0", "false", "off", "no")
        )
        self._session_started = False
        self.background = background
        self.frame_dir = frame_dir
        self._last_frame_at = 0.0
        self._browser_arg = browser
        self.browser_path = browser_path
        self.import_profile = import_profile
        self._explicit_profile_dir = profile_dir is not None
        info = resolve_browser(browser, exe_path=browser_path, require_exe=False)
        self.browser_name = info.name
        self.browser_display_name = info.display_name
        self.user_data_dir = info.user_data_dir
        self.profile_dir = profile_dir if profile_dir is not None else info.profile_dir
        self.port = port
        self.ask_human = ask_human
        self.audit = audit
        self.kill = kill
        self.enforce_escalation = enforce_escalation
        self._sleep = sleep
        self._clock = clock
        self._pyautogui_disabled = pyautogui is False
        self._pyautogui_injected = pyautogui is not None and pyautogui is not False
        self._pyautogui_mod = None if pyautogui is False else pyautogui
        self._proc: subprocess.Popen[Any] | None = None
        self._playwright: Any | None = None
        self._browser: Any | None = None
        self.selectors = load_selectors()
        self._baseline: dict[str, str] = {}
        self._baseline_count: dict[str, int | None] = {}
        self._active_mode: dict[str, str] = {}
        self._awaiting_reply: dict[str, bool] = {}
        self._completed_wait: dict[str, bool] = {}
        self._last_matched_selector: str | None = None
        self._app_pages: dict[str, Any] = {}
        self.last_wait_note: str | None = None
        if process_tracker is not None:
            self._tracker = process_tracker
            if kill is not None:
                self._tracker.attach_killswitch(kill)
        else:
            self._tracker = ProcessTracker(
                kill=kill,
                audit=audit,
                sleep=lambda dt: self._sleep_fn()(dt),
                clock=lambda: self._clock_fn()(),
            )

    def _sleep_fn(self) -> Callable[[float], None]:
        return self._sleep if self._sleep is not None else time.sleep

    def _clock_fn(self) -> Callable[[], float]:
        return self._clock if self._clock is not None else time.time

    def _pyautogui(self) -> Any | None:
        return resolve_live_pyautogui(
            self._pyautogui_mod,
            injected=self._pyautogui_injected,
            disabled=self._pyautogui_disabled,
        )

    def _sleep_chunked(
        self,
        seconds: float,
        *,
        kill: Any | None = None,
        chunk_seconds: float = 0.5,
    ) -> tuple[float, bool]:
        active_kill = kill if kill is not None else self.kill
        return interruptible_sleep(
            seconds,
            kill=active_kill,
            sleep=self._sleep_fn(),
            clock=self._clock_fn(),
            chunk_seconds=chunk_seconds,
            pyautogui=self._pyautogui(),
        )

    def __enter__(self) -> BrowserDriver:
        self._tracker.__enter__()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> Literal[False]:
        if exc_val is not None:
            reason = "failsafe" if is_failsafe(exc_val) else "exception"
        elif is_killed(self.kill):
            reason = "kill_switch"
        else:
            reason = "normal_exit"
        self.close(reason=reason)
        return False

    def ensure_browser(self) -> Any:
        """Launch dedicated Chrome instance bound to 127.0.0.1 and connect over CDP."""
        if self._browser is not None or self._proc is not None:
            proc_exited = self._proc is not None and self._proc.poll() is not None
            is_conn_fn = getattr(self._browser, "is_connected", None) if self._browser is not None else None
            browser_disconnected = self._browser is None or (callable(is_conn_fn) and not is_conn_fn())
            if proc_exited or browser_disconnected:
                self.close(reason="stale_reconnect")
            else:
                return self._browser

        if is_killed(self.kill):
            if self.audit:
                self.audit.log("browser_launch_aborted_kill")
            raise RuntimeError("Browser launch aborted by kill switch.")

        if self._browser_arg is None and not self.browser_path:
            browser_exe = find_chrome_binary()
        else:
            info = resolve_browser(self._browser_arg, exe_path=self.browser_path, require_exe=False)
            self.browser_name = info.name
            self.browser_display_name = info.display_name
            self.user_data_dir = info.user_data_dir
            if not self._explicit_profile_dir:
                self.profile_dir = info.profile_dir
            browser_exe = info.exe_path

        if not browser_exe:
            raise FileNotFoundError(f"{self.browser_display_name} executable not found on system.")

        from core.readiness import login_marker_path

        want_import = (
            self.import_profile is True
            or (self.import_profile is None and os.getenv("HUSH_IMPORT_PROFILE", "").strip() == "1")
        )
        if want_import and not os.path.exists(login_marker_path(self.profile_dir)) and os.path.isdir(self.user_data_dir):
            imp = import_browser_profile(
                self.browser_name,
                exe_path=self.browser_path,
                source_user_data_dir=self.user_data_dir,
                dest_profile_dir=self.profile_dir,
            )
            if self.audit:
                self.audit.log(
                    "browser_profile_import",
                    browser=self.browser_name,
                    ok=imp.ok,
                    source_profile=imp.source_profile,
                    copied=len(imp.copied_files),
                    skipped=len(imp.skipped_files),
                )

        os.makedirs(self.profile_dir, exist_ok=True)

        # Launch dedicated browser bound strictly to 127.0.0.1
        cmd = [
            browser_exe,
            f"--user-data-dir={self.profile_dir}",
            f"--remote-debugging-port={self.port}",
            "--remote-debugging-address=127.0.0.1",
            "--no-first-run",
            "--no-default-browser-check",
            "--hide-crash-restore-bubble",
            # Skip update checks, sync and other background network work: faster, quieter startup.
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            "--disable-dev-shm-usage",
        ]
        if self.background:
            # Headless windowless mode: keeps working while you use the computer.
            cmd += ["--headless=new", "--window-size=1280,900", "--mute-audio", "--disable-gpu"]
        # Sandbox stays ON for normal use. Disabled only when root or HUSH_CHROME_NO_SANDBOX=1 (CI runners).
        if (sys.platform != "win32" and os.geteuid() == 0) or os.getenv("HUSH_CHROME_NO_SANDBOX") == "1":
            cmd.append("--no-sandbox")
        cmd.append("about:blank")
        popen_kwargs: dict[str, Any] = {}
        own_pgroup = False
        if sys.platform == "win32":
            new_group_flag = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if new_group_flag:
                popen_kwargs["creationflags"] = new_group_flag
                own_pgroup = True
        else:
            popen_kwargs["start_new_session"] = True
            own_pgroup = True

        try:
            self._proc = subprocess.Popen(cmd, **popen_kwargs)
            self._tracker.track(self._proc, label=self.browser_name, own_pgroup=own_pgroup)

            _, aborted = self._sleep_chunked(1.5, chunk_seconds=0.25)
            if aborted or is_killed(self.kill):
                raise RuntimeError("Browser startup aborted by kill switch.")

            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            self._browser = self._connect_cdp()
            return self._browser
        except BaseException as exc:
            reason = "failsafe" if is_failsafe(exc) else ("kill_switch" if is_killed(self.kill) else "startup_error")
            self.close(reason=reason)
            raise

    def _connect_cdp(self, attempts: int | None = None, delay: float = 0.5) -> Any:
        """Connect to browser over CDP, waiting for it to start listening (slow starts are normal)."""
        pw = self._playwright
        if pw is None:
            raise RuntimeError("Playwright is not started.")
        if attempts is None:
            try:
                budget = float(os.getenv("HUSH_CHROME_START_TIMEOUT", "30"))
            except ValueError:
                budget = 30.0
            attempts = max(1, int(budget / delay))
        last_exc: Exception | None = None
        for _ in range(attempts):
            if self._proc is not None and self._proc.poll() is not None:
                raise RuntimeError(
                    f"{self.browser_display_name} exited during startup (code {self._proc.returncode})."
                )
            try:
                return pw.chromium.connect_over_cdp(f"http://127.0.0.1:{self.port}")
            except Exception as exc:
                last_exc = exc
                _, aborted = self._sleep_chunked(delay, chunk_seconds=0.25)
                if aborted or is_killed(self.kill):
                    raise RuntimeError("Browser startup aborted by kill switch.") from exc
        raise RuntimeError(
            f"{self.browser_display_name} did not accept a debugging connection after {attempts * delay:.0f}s: {last_exc}"
        )

    def close(self, reason: str = "close") -> None:
        """Close browser CDP connection and terminate ONLY tracked dedicated process tree."""
        failsafe_exc: BaseException | None = None

        if self._browser is not None:
            try:
                self._browser.close()
            except BaseException as exc:
                if is_failsafe(exc) and failsafe_exc is None:
                    failsafe_exc = exc
            finally:
                self._browser = None

        if self._playwright is not None:
            try:
                self._playwright.stop()
            except BaseException as exc:
                if is_failsafe(exc) and failsafe_exc is None:
                    failsafe_exc = exc
            finally:
                self._playwright = None

        proc = self._proc
        self._proc = None
        try:
            tracked_pids = self._tracker.tracked_pids
            proc_pid = getattr(proc, "pid", None) if proc is not None else None
            proc_was_tracked = isinstance(proc_pid, int) and not isinstance(proc_pid, bool) and proc_pid in tracked_pids
            self._tracker.close(reason=reason)
            if proc is not None and not proc_was_tracked:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        finally:
            if failsafe_exc is not None:
                raise failsafe_exc

    @staticmethod
    def _url_matches_target(page_url: Any, target_url: str) -> bool:
        """Return True if page_url matches target_url's origin and optional path prefix."""
        if not isinstance(page_url, str) or not page_url:
            return False
        target = urlparse(target_url)
        parsed = urlparse(page_url)
        if not target.scheme or not target.netloc:
            return page_url == target_url
        if parsed.scheme.lower() != target.scheme.lower():
            return False
        if parsed.netloc.lower() != target.netloc.lower():
            return False
        target_path = target.path.rstrip("/")
        if not target_path:
            return True
        return parsed.path == target_path or parsed.path.startswith(target_path + "/")

    def open_url(self, url: str, kill: Any | None = None) -> str:
        """Open a link in the dedicated Hush browser (never in the person's own browser), reusing its tabs."""
        for name, cfg in self.selectors.items():
            if isinstance(cfg, dict) and self._url_matches_target(url, str(cfg.get("url", ""))):
                self.navigate_app(name, kill=kill if kill is not None else self.kill)
                return f"Opened {name.title()} in the Hush browser (reusing its tab)."
        page = self.get_or_create_page(url)
        if getattr(page, "url", None) != url:
            page.goto(url)
        return f"Opened {url} in the Hush browser."

    @staticmethod
    def _is_blank_tab(page_url: Any) -> bool:
        """True for an empty or new-tab page that holds nothing worth keeping."""
        low = page_url.strip().lower() if isinstance(page_url, str) else ""
        return low in ("", "about:blank") or "newtab" in low or "new-tab" in low or low.startswith("chrome-search://")

    @staticmethod
    def _page_closed(page: Any) -> bool:
        check = getattr(page, "is_closed", None)
        try:
            return callable(check) and check() is True
        except Exception:
            return True

    def get_or_create_page(self, url: str) -> Any:
        """Find the tab for this site, reusing the one used before, or an empty tab, before opening a new one.

        A second tab used to appear when the first one was busy or redirected, and the agent then looked at the
        empty one and decided nothing was open. Now the remembered tab wins, an empty tab is reused rather than
        adding another, and any stray empty tabs are closed.
        """
        browser = self.ensure_browser()
        context = browser.contexts[0]
        self._start_fresh_session(context)
        pages = [p for p in context.pages if not self._page_closed(p)]

        remembered = self._app_pages.get(url)
        chosen: Any | None = None
        if remembered is not None and any(p is remembered for p in pages):
            if self._url_matches_target(getattr(remembered, "url", None), url):
                chosen = remembered
        if chosen is None:
            chosen = next((p for p in pages if self._url_matches_target(getattr(p, "url", None), url)), None)
        if chosen is not None:
            chosen.bring_to_front()
        else:
            blank = next((p for p in pages if self._is_blank_tab(getattr(p, "url", None))), None)
            if blank is not None:
                chosen = blank
                chosen.bring_to_front()
            else:
                chosen = context.new_page()
            chosen.goto(url)

        self._app_pages[url] = chosen
        self._close_unused_tabs(context, keep=chosen)
        return chosen

    def _start_fresh_session(self, context: Any) -> None:
        """Open a new browser window for this run, then close the tabs from earlier runs.

        Only the dedicated Hush browser is touched. If the new window cannot be opened, nothing is closed, so the
        browser is never left without a tab.
        """
        if self._session_started:
            return
        self._session_started = True
        if not self.fresh_session:
            return
        old = [p for p in context.pages if not self._page_closed(p)]
        fresh: Any | None = None
        try:
            if old:
                before = list(old)
                cdp = context.new_cdp_session(old[0])
                cdp.send("Target.createTarget", {"url": "about:blank", "newWindow": True})
                for _ in range(20):
                    fresh = next(
                        (p for p in context.pages if not self._page_closed(p) and all(p is not b for b in before)),
                        None,
                    )
                    if fresh is not None:
                        break
                    # Playwright's sync API only sees the new tab while one of its own calls is running, so wait
                    # with the page's wait_for_timeout (a plain sleep would never notice the new window).
                    pump = getattr(old[0], "wait_for_timeout", None)
                    if callable(pump):
                        pump(200)
                    else:
                        self._sleep_fn()(0.2)
            else:
                fresh = context.new_page()
        except Exception as exc:
            if is_failsafe(exc):
                raise
            fresh = None
        if self.audit:
            self.audit.log("browser_fresh_session", opened=fresh is not None, closed_old=len(old) if fresh else 0)
        if fresh is None:
            return
        print("  [browser] Opened a fresh window for this run; closing tabs left over from earlier runs.")
        for p in old:
            closer = getattr(p, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception as exc:
                    if is_failsafe(exc):
                        raise
        try:
            fresh.bring_to_front()
        except Exception as exc:
            if is_failsafe(exc):
                raise

    def _close_unused_tabs(self, context: Any, keep: Any) -> None:
        """Close tabs of the Hush browser that nothing is using (not an app tab, not a sign-in popup)."""
        in_use = [p for p in self._app_pages.values()] + [keep]
        try:
            pages = list(context.pages)
        except Exception:
            return
        for p in pages:
            if self._page_closed(p) or any(p is u for u in in_use):
                continue
            low = str(getattr(p, "url", "") or "").lower()
            if any(marker in low for marker in ("accounts.google.com", "/login", "/signin", "oauth", "/auth")):
                continue  # a sign-in window the person may be using
            closer = getattr(p, "close", None)
            if callable(closer):
                try:
                    closer()
                    if self.audit:
                        self.audit.log("browser_closed_unused_tab", url=redact(low, limit=80))
                except Exception as exc:
                    if is_failsafe(exc):
                        raise

    def _is_logged_out(self, page: Any, app_cfg: dict[str, Any]) -> bool:
        """Return True if any logged-out indicator selector is visible or URL redirected to auth."""
        for sel in app_cfg.get("login_indicators", []):
            try:
                if page.locator(sel).first.is_visible(timeout=1000):
                    return True
            except Exception as exc:
                if is_failsafe(exc):
                    raise

        page_url = getattr(page, "url", None)
        app_url = app_cfg.get("url", "")
        if isinstance(page_url, str) and page_url and isinstance(app_url, str) and app_url:
            parsed = urlparse(page_url)
            target = urlparse(app_url)
            if target.netloc and parsed.netloc and parsed.netloc.lower() != target.netloc.lower():
                return True
            path_low = parsed.path.lower()
            if path_low.startswith("/login") or path_low.startswith("/signin"):
                return True
        return False

    def capture_frame(self, page: Any, label: str, min_interval: float = 2.0) -> None:
        """Save a screenshot of the page for the dashboard live view (throttled, never raises)."""
        if not self.frame_dir:
            return
        now = time.monotonic()
        if now - self._last_frame_at < min_interval:
            return
        self._last_frame_at = now
        try:
            from core.frames import save_frame

            save_frame(self.frame_dir, page.screenshot(type="png"), label=label, source="browser")
        except Exception as exc:
            if is_failsafe(exc):
                raise

    def navigate_app(
        self,
        app: str,
        *,
        login_timeout_seconds: float = 300.0,
        kill: Any | None = None,
    ) -> Any:
        """Open app tab (claude or gemini) and ensure logged-in state."""
        app_key = app.lower()
        if app_key not in self.selectors:
            raise ValueError(f"Unknown browser app: {app}. Available: claude, gemini")

        active_kill = kill if kill is not None else self.kill
        if is_killed(active_kill):
            if self.audit:
                self.audit.log("browser_login_aborted_kill", app=app)
            raise RuntimeError(f"Navigation to {app} aborted by kill switch.")

        app_cfg = self.selectors[app_key]
        url = app_cfg["url"]
        page = self.get_or_create_page(url)
        page.wait_for_load_state("domcontentloaded", timeout=15000)

        if not self._is_logged_out(page, app_cfg):
            return page

        clock_fn = self._clock_fn()
        timeout = max(0.0, float(login_timeout_seconds))
        deadline = clock_fn() + timeout
        prompted = False

        while self._is_logged_out(page, app_cfg):
            check_failsafe(self._pyautogui())
            if is_killed(active_kill):
                if self.audit:
                    self.audit.log("browser_login_aborted_kill", app=app)
                raise RuntimeError(f"Login wait for {app} aborted by kill switch.")

            if self.background:
                msg = (
                    f"{app.title()} is logged out in the background browser. Run "
                    "'python orchestrator.py --login' once (a visible window opens), log in, then start again."
                )
                if self.ask_human:
                    self.ask_human(msg)
                raise RuntimeError(msg)

            if self.ask_human and not prompted:
                prompt = (
                    f"Please log in to {app.title()} in the Hush {self.browser_display_name} browser window, "
                    "then press Enter to continue..."
                )
                raise_if_denied_or_aborted(self.ask_human(prompt))
                prompted = True
                if is_killed(active_kill):
                    if self.audit:
                        self.audit.log("browser_login_aborted_kill", app=app)
                    raise RuntimeError(f"Login wait for {app} aborted by kill switch.")
                page.reload()
                page.wait_for_load_state("domcontentloaded", timeout=15000)
                cur_url = getattr(page, "url", None)
                if isinstance(cur_url, str) and cur_url and not self._url_matches_target(cur_url, url):
                    page.goto(url)
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                if not self._is_logged_out(page, app_cfg):
                    break

            remaining = deadline - clock_fn()
            if remaining <= 1e-9:
                raise TimeoutError(f"Timed out waiting for {app} login after {int(timeout)}s.")

            _, aborted = self._sleep_chunked(
                min(1.0, remaining),
                kill=active_kill,
                chunk_seconds=0.5,
            )
            if aborted:
                if self.audit:
                    self.audit.log("browser_login_aborted_kill", app=app)
                raise RuntimeError(f"Login wait for {app} aborted by kill switch.")

        return page

    def _latest_reply_state(
        self, page: Any, app_cfg: dict[str, Any], *, deep: bool = False
    ) -> tuple[str, int | None]:
        """Return (text, count) for the newest visible reply block (the Deep Research report first when ``deep``)."""
        if deep:
            report = self._deep_research_report(page, app_cfg)
            if report:
                return report, None
        best_count: int | None = None
        for sel in app_cfg.get("reply_text", []):
            try:
                loc = page.locator(sel)
                raw_count = loc.count() if hasattr(loc, "count") else None
                count = raw_count if isinstance(raw_count, int) and not isinstance(raw_count, bool) else None
                if count is not None and best_count is None:
                    best_count = count
                last_loc = loc.last
                if last_loc.is_visible(timeout=500):
                    text = last_loc.inner_text()
                    if text.strip():
                        return text, count
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        return "", best_count

    def _deep_research_report(self, page: Any, app_cfg: dict[str, Any]) -> str:
        """Text of the Deep Research report, which Gemini shows in a side panel rather than in the chat."""
        for sel in app_cfg.get("deep_research_report", []):
            try:
                loc = page.locator(sel).last
                if loc.is_visible(timeout=500):
                    text = loc.inner_text()
                    if isinstance(text, str) and text.strip():
                        return text
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        return ""

    def _any_visible(self, page: Any, selectors: list[str]) -> bool:
        for sel in selectors:
            try:
                if page.locator(sel).first.is_visible(timeout=300):
                    return True
            except Exception as exc:
                if is_failsafe(exc):
                    raise
        return False

    def _latest_reply_text(self, page: Any, app_cfg: dict[str, Any]) -> str:
        """Return the text of the newest reply block, or an empty string."""
        text, _ = self._latest_reply_state(page, app_cfg)
        return text

    def _resolve_target(
        self,
        page: Any,
        selectors: list[str],
        *,
        require_enabled: bool = False,
        kill: Any | None = None,
    ) -> Any | None:
        """Resolve a selector list in priority order, preferring a unique visible match."""
        active_kill = kill if kill is not None else self.kill
        ambiguous_fallback: Any | None = None
        ambiguous_sel: str | None = None
        self._last_matched_selector = None

        for sel in selectors:
            if is_killed(active_kill):
                return None
            try:
                loc = page.locator(sel)
                raw_count = loc.count() if hasattr(loc, "count") else None
                count = raw_count if isinstance(raw_count, int) else None

                if count is not None:
                    if count == 0:
                        continue
                    if count == 1:
                        cand = loc.first
                        if cand.is_visible(timeout=1000) and (not require_enabled or cand.is_enabled(timeout=1000)):
                            self._last_matched_selector = sel
                            return cand
                        continue

                    visible_matches: list[Any] = []
                    has_nth = callable(getattr(loc, "nth", None))
                    indices = range(count) if has_nth else range(1)
                    for idx in indices:
                        cand = loc.nth(idx) if has_nth else loc.first
                        if cand.is_visible(timeout=1000) and (not require_enabled or cand.is_enabled(timeout=1000)):
                            visible_matches.append(cand)
                    if len(visible_matches) == 1:
                        self._last_matched_selector = sel
                        return visible_matches[0]
                    if len(visible_matches) > 1 and ambiguous_fallback is None:
                        ambiguous_fallback = visible_matches[0]
                        ambiguous_sel = sel
                else:
                    cand = loc.first
                    if cand.is_visible(timeout=1000) and (not require_enabled or cand.is_enabled(timeout=1000)):
                        self._last_matched_selector = sel
                        return cand
            except Exception as exc:
                if is_failsafe(exc):
                    raise

        if ambiguous_fallback is not None:
            self._last_matched_selector = ambiguous_sel
        return ambiguous_fallback

    def _learned(self, app: str, target_name: str) -> list[str]:
        """Selectors remembered for this target on this machine (empty without a memory)."""
        if self.memory is None:
            return []
        try:
            got = self.memory.get(app, target_name)
        except Exception:
            return []
        return [s for s in got if isinstance(s, str)] if isinstance(got, list) else []

    def _dom_find(
        self, page: Any, app: str, target_name: str, *, require_enabled: bool, kill: Any | None
    ) -> Any | None:
        """Ask the DOM agent which element is ``target_name``; remember the selector that worked."""
        finder = getattr(self.helper, "find", None)
        if not callable(finder):
            return None
        description = FIND_DESCRIPTIONS.get(target_name, f"the {target_name}")
        try:
            found = finder(page, description, app=app, kill=kill, editable=target_name in EDITABLE_TARGETS)
        except Exception as exc:
            if is_failsafe(exc):
                raise
            return None
        if found is None:
            return None
        if require_enabled:
            try:
                if not found.is_enabled(timeout=1000):
                    return None
            except Exception as exc:
                if is_failsafe(exc):
                    raise
                return None
        selector = getattr(self.helper, "last_found_selector", None)
        if self.memory is not None and isinstance(selector, str):
            try:
                if self.memory.remember(app, target_name, selector) and self.audit:
                    self.audit.log("selector_learned", app=app, target=target_name, selector=selector)
            except Exception:
                pass
        return found

    def _locate_target_with_retry(
        self,
        page: Any,
        selectors: list[str],
        *,
        target_name: str,
        app: str,
        require_enabled: bool = False,
        kill: Any | None = None,
        heal: bool = True,
    ) -> Any:
        """Locate a UI target; if missing, retry once, let the screenshot helper try, then ask the person."""
        active_kill = kill if kill is not None else self.kill
        if is_killed(active_kill):
            raise RuntimeError(f"Locating {target_name} for {app} aborted by kill switch.")

        target = self._resolve_target(page, selectors, require_enabled=require_enabled, kill=active_kill)
        if target is not None:
            return target

        learned = self._learned(app, target_name)
        if learned:
            target = self._resolve_target(page, learned, require_enabled=require_enabled, kill=active_kill)
            if target is not None:
                return target

        if is_killed(active_kill):
            raise RuntimeError(f"Locating {target_name} for {app} aborted by kill switch.")

        # Missing target -> capture a fresh screenshot/re-inspect and retry ONCE.
        shot_fn = getattr(page, "screenshot", None)
        if callable(shot_fn):
            try:
                shot_fn()
            except Exception as exc:
                if is_failsafe(exc):
                    raise

        _, aborted = self._sleep_chunked(0.2, kill=active_kill, chunk_seconds=0.2)
        if aborted or is_killed(active_kill):
            raise RuntimeError(f"Locating {target_name} for {app} aborted by kill switch.")

        target = self._resolve_target(page, selectors, require_enabled=require_enabled, kill=active_kill)
        if target is not None:
            return target

        if self.audit:
            self.audit.log("browser_target_missing", app=app, target=target_name)
        if heal and self.helper is not None:
            target = self._dom_find(page, app, target_name, require_enabled=require_enabled, kill=active_kill)
            if target is not None:
                return target
            self.helper.heal(
                page,
                f"Make the {target_name} on the {app.title()} page visible and usable "
                "(open the menu or panel it is in, if needed). Do not change any setting unrelated to it.",
                lambda: self._resolve_target(page, selectors, require_enabled=require_enabled, kill=active_kill)
                is not None,
                app=app,
                kill=active_kill,
            )
            target = self._resolve_target(page, selectors, require_enabled=require_enabled, kill=active_kill)
            if target is not None:
                return target
        msg = f"Could not locate {target_name} for {app}. Please check the browser window."
        if self.ask_human is not None:
            raise_if_denied_or_aborted(self.ask_human(msg))
        raise RuntimeError(msg)

    def send_prompt(self, app: str, prompt: str, kill: Any | None = None) -> str:
        """Send a prompt to the specified app using role/label selector fallbacks."""
        active_kill = kill if kill is not None else self.kill
        if self.enforce_escalation:
            from core.desktop_tools import request_escalation_approval

            allowed, gate_msg = request_escalation_approval(
                prompt,
                target=f"browser:{app}",
                ask_human=self.ask_human,
                kill=active_kill,
                audit=self.audit,
                pyautogui_mod=self._pyautogui(),
            )
            if not allowed:
                return gate_msg or "BLOCKED: Action requires human escalation."
        page = self.navigate_app(app, kill=active_kill)
        app_key = app.lower()
        app_cfg = self.selectors[app_key]
        # Remember the previous reply so wait_done can tell a new answer from an old one.
        base_text, base_count = self._latest_reply_state(page, app_cfg)
        self._baseline[app_key] = base_text
        self._baseline_count[app_key] = base_count
        self._awaiting_reply[app_key] = True
        self._completed_wait[app_key] = False

        prompt_box = self._locate_target_with_retry(
            page,
            app_cfg.get("prompt_box", []),
            target_name="prompt input",
            app=app,
            kill=active_kill,
        )

        self._point_at(prompt_box)
        prompt_box.click()
        prompt_box.fill(prompt)
        _, aborted = self._sleep_chunked(0.5, kill=active_kill, chunk_seconds=0.25)
        if aborted or is_killed(active_kill):
            raise RuntimeError(f"Sending prompt to {app} aborted by kill switch.")

        send_selectors = app_cfg.get("send_button", [])
        if send_selectors:
            send_btn = self._locate_target_with_retry(
                page,
                send_selectors,
                target_name="send button",
                app=app,
                require_enabled=True,
                kill=active_kill,
            )
            self._point_at(send_btn)
            send_btn.click()
        else:
            page.keyboard.press("Enter")

        if self.audit:
            self.audit.log("browser_prompt_sent", app=app, chars=len(prompt))
        self.capture_frame(page, f"prompt sent to {app}", min_interval=0.0)

        return f"Prompt ({len(prompt)} chars) submitted to {app}."

    def wait_done(
        self,
        app: str,
        timeout_seconds: int | None = None,
        stable_seconds: int = 8,
        kill: Any | None = None,
    ) -> bool:
        """Wait until generation completes (stop button gone and text stable for N seconds).

        Regularly polls kill switch / cancellation event to prevent blocking (A-011).
        """
        app_key = app.lower()
        app_cfg = self.selectors.get(app_key, {})
        active_mode = self._active_mode.get(app_key, "")
        default_timeout = 2400 if "deep" in active_mode else 600
        timeout = max(0.0, float(timeout_seconds if timeout_seconds is not None else default_timeout))
        if "deep" in active_mode:
            # Deep Research regularly runs 20+ minutes; never give up earlier than that, whatever was asked for.
            timeout = max(timeout, deep_research_wait_seconds())
        self.last_wait_note = None
        active_kill = kill if kill is not None else self.kill
        clock_fn = self._clock_fn()

        check_failsafe(self._pyautogui())
        if is_killed(active_kill):
            if self.audit:
                self.audit.log("browser_wait_aborted_kill", app=app)
            return False

        try:
            page = self.navigate_app(app) if kill is None else self.navigate_app(app, kill=active_kill)
        except Exception as exc:
            if is_failsafe(exc):
                raise
            if is_killed(active_kill):
                if self.audit:
                    self.audit.log("browser_wait_aborted_kill", app=app)
                return False
            raise

        # If entering wait_done after a prior completed wait without a new send_prompt
        # (e.g., manual click on "Start research"), snapshot current text as baseline.
        if self._completed_wait.get(app_key) and not self._awaiting_reply.get(app_key):
            entry_text, entry_count = self._latest_reply_state(page, app_cfg)
            self._baseline[app_key] = entry_text
            self._baseline_count[app_key] = entry_count
            self._completed_wait[app_key] = False

        start_time = clock_fn()
        deadline = start_time + timeout
        last_text = ""
        stable_count = 0
        stable_since: float | None = None
        saw_stop = False
        last_progress = start_time
        last_confirm_click = float("-inf")
        seen_text: str | None = None
        seen_count: int | None = None
        page_signature: int | None = None
        next_signature_at = start_time
        next_heartbeat_at = start_time + 120.0
        reloads = 0

        while True:
            check_failsafe(self._pyautogui())
            if is_killed(active_kill):
                if self.audit:
                    self.audit.log("browser_wait_aborted_kill", app=app)
                return False

            remaining = deadline - clock_fn()
            if remaining <= 1e-9:
                break

            now = clock_fn()

            # 1. Check if stop control is active
            stop_visible = False
            for sel in app_cfg.get("stop_control", []):
                try:
                    if page.locator(sel).first.is_visible(timeout=500):
                        stop_visible = True
                        saw_stop = True
                        break
                except Exception as exc:
                    if is_failsafe(exc):
                        raise

            if is_killed(active_kill):
                if self.audit:
                    self.audit.log("browser_wait_aborted_kill", app=app)
                return False

            # 2. Extract current reply text and block count
            current_text, current_count = self._latest_reply_state(page, app_cfg, deep="deep" in active_mode)
            self.capture_frame(page, f"waiting for {app}", min_interval=3.0)

            # Deep Research shows export buttons once the report is finished: that is a clear "done".
            if (
                "deep" in active_mode
                and not stop_visible
                and current_text
                and self._any_visible(page, app_cfg.get("deep_research_done", []))
            ):
                self._awaiting_reply[app_key] = False
                self._completed_wait[app_key] = True
                return True

            # Anything that moves counts as progress: the stop button, new reply text, or the page text changing.
            if stop_visible or current_text != seen_text or current_count != seen_count:
                last_progress = now
                seen_text, seen_count = current_text, current_count
            if now >= next_signature_at:
                next_signature_at = now + 15.0
                signature = self._page_signature(page)
                if signature is not None and signature != page_signature:
                    page_signature = signature
                    last_progress = now

            # 3. Deep Research: click the "Start research" plan button by itself, then keep waiting.
            deep_on = "deep" in active_mode or (app_key == "gemini" and self._gemini_deep_research_active(page, app_cfg))
            confirm_visible = False
            if deep_on:
                confirm_btn = self._resolve_target(
                    page, app_cfg.get("deep_research_confirm", []), require_enabled=True, kill=active_kill
                )
                if confirm_btn is not None:
                    confirm_visible = True
                    if now - last_confirm_click >= 8.0:
                        last_confirm_click = now
                        print("  [auto] Clicking the Start research button.")
                        if self.audit:
                            self.audit.log("browser_auto_confirm", app=app, what="start research")
                        try:
                            self._point_at(confirm_btn)
                            confirm_btn.click()
                        except Exception as exc:
                            if is_failsafe(exc):
                                raise
                        last_progress = now

            baseline = self._baseline.get(app_key, "")
            baseline_count = self._baseline_count.get(app_key)
            count_increased = baseline_count is not None and current_count is not None and current_count > baseline_count
            started = not baseline or current_text != baseline or count_increased or saw_stop

            if confirm_visible:
                if current_text:
                    self._baseline[app_key] = current_text
                    self._baseline_count[app_key] = current_count
                saw_stop = False
                stable_count = 0
                stable_since = None
            else:
                if not stop_visible and current_text and started:
                    if current_text == last_text:
                        stable_count += 1
                        if stable_since is None:
                            stable_since = now
                        if stable_count >= stable_seconds or (now - stable_since) >= stable_seconds:
                            self._awaiting_reply[app_key] = False
                            self._completed_wait[app_key] = True
                            return True
                    else:
                        stable_count = 0
                        stable_since = now
                        last_text = current_text
                else:
                    stable_count = 0
                    stable_since = None

            # 4. A tab that has shown nothing new for a while is reloaded (Deep Research carries on server-side;
            #    a reload also brings up a plan that was waiting for "Start research").
            stall_limit = 300.0 if deep_on else (180.0 if not started else None)
            if (
                stall_limit is not None
                and not stop_visible
                and not confirm_visible
                and now - last_progress >= stall_limit
                and reloads < MAX_STALL_RELOADS
            ):
                reloads += 1
                last_progress = now
                print(f"  [auto] {app.title()} looks stuck; reloading the tab ({reloads}/{MAX_STALL_RELOADS}).")
                if self.audit:
                    self.audit.log("browser_stall_reload", app=app, attempt=reloads)
                try:
                    page.reload()
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except Exception as exc:
                    if is_failsafe(exc):
                        raise
                page = self.navigate_app(app, kill=active_kill)

            if now >= next_heartbeat_at:
                next_heartbeat_at = now + 120.0
                print(f"  [waiting] {app.title()} is still working ({int((now - start_time) / 60)} min so far).")

            # Responsive chunked sleep (<= 1.0s) checking kill state and failsafe
            step_budget = min(1.0, deadline - clock_fn())
            if step_budget <= 1e-9:
                break
            _, aborted = self._sleep_chunked(
                step_budget,
                kill=active_kill,
                chunk_seconds=0.2,
            )
            if aborted:
                if self.audit:
                    self.audit.log("browser_wait_aborted_kill", app=app)
                return False

        if is_killed(active_kill):
            if self.audit:
                self.audit.log("browser_wait_aborted_kill", app=app)
            return False

        # Deep Research that never finished: carry on with the normal chat instead of asking the person.
        if "deep" in active_mode:
            report = self._deep_research_report(page, app_cfg)
            if report.strip():
                self.last_wait_note = (
                    f"Deep Research had not clearly finished after {int(timeout / 60)} minutes; the report text that "
                    "is on the page will be used. Call browser_get_reply now."
                )
                self._awaiting_reply[app_key] = False
                self._completed_wait[app_key] = True
                return True
            self.quick_research = True
            self._active_mode.pop(app_key, None)
            self._reset_to_new_chat(page, app_cfg)
            self.last_wait_note = (
                f"Deep Research did not finish within {int(timeout / 60)} minutes, so Hush switched to the normal "
                "Gemini chat (a new chat is open). Send the same prompt again with browser_send_artifact, then "
                "browser_wait_done and browser_get_reply. Do not select Deep Research again."
            )
            print("  [auto] Deep Research took too long; switching to the normal Gemini chat.")
            if self.audit:
                self.audit.log("deep_research_fallback", app=app, minutes=int(timeout / 60))
            return False

        # Timeout reached -> request operator attention
        if self.ask_human:
            reply = raise_if_denied_or_aborted(
                self.ask_human(
                    f"{app.title()} has been generating for {int(timeout / 60)} minutes. Has it completed? [y/N]: "
                )
            )
            return reply.strip().lower() in ("y", "yes")
        return False

    def _reset_to_new_chat(self, page: Any, app_cfg: dict[str, Any]) -> None:
        """Open a fresh chat (which also turns Deep Research off) in the same tab."""
        url = app_cfg.get("url")
        if not isinstance(url, str) or not url:
            return
        try:
            page.goto(url)
            page.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception as exc:
            if is_failsafe(exc):
                raise

    def get_reply(self, app: str, run_dir: str, artifact_name: str) -> tuple[str, str]:
        """Extract latest response text, store full reply as artifact, and log redacted preview."""
        check_failsafe(self._pyautogui())
        page = self.navigate_app(app)
        app_cfg = self.selectors.get(app.lower(), {})

        reply_text = ""
        for sel in app_cfg.get("reply_text", []):
            try:
                loc = page.locator(sel).last
                if loc.is_visible(timeout=1000):
                    reply_text = loc.inner_text()
                    if reply_text.strip():
                        break
            except Exception as exc:
                if is_failsafe(exc):
                    raise

        # A Deep Research report lives in a side panel; it is longer than the short chat note next to it.
        if "deep" in self._active_mode.get(app.lower(), "") or app_cfg.get("deep_research_report"):
            report = self._deep_research_report(page, app_cfg)
            if len(report.strip()) > len(reply_text.strip()):
                reply_text = report

        if not reply_text:
            raise RuntimeError(f"No reply text found in {app} window.")

        self.capture_frame(page, f"read reply from {app}", min_interval=0.0)
        art_path = save_artifact(run_dir, artifact_name, reply_text)
        if self.audit:
            self.audit.log(
                "browser_get_reply",
                app=app,
                artifact=artifact_name,
                chars=len(reply_text),
                preview=redact(reply_text, limit=200),
            )
        summary = f"Retrieved {len(reply_text)} characters from {app} and saved to artifact '{artifact_name}'."
        return summary, art_path

    def select_mode(self, app: str, mode: str, kill: Any | None = None) -> str:
        """Select specialized mode (e.g., Deep Research or Start research confirm in Gemini)."""
        if not mode or not mode.strip():
            raise ValueError("Mode must be a non-empty string.")
        app_key = app.lower()
        mode_low = mode.strip().lower()
        active_kill = kill if kill is not None else self.kill
        page = self.navigate_app(app, kill=active_kill)
        app_cfg = self.selectors.get(app_key, {})

        if app_key == "gemini" and self.quick_research and ("deep" in mode_low or "start" in mode_low):
            self._active_mode.pop(app_key, None)
            print("  [quick] Quick test mode: skipping Deep Research and using the normal Gemini chat.")
            if self.audit:
                self.audit.log("browser_quick_research", app=app, mode=mode)
            return (
                "Quick test mode: Deep Research was skipped on purpose and there is nothing to confirm. "
                "Send the prompt in the normal Gemini chat with browser_send_artifact, then browser_wait_done "
                "and browser_get_reply as usual."
            )

        if app_key == "gemini" and ("start" in mode_low or "confirm" in mode_low):
            cur_text, cur_count = self._latest_reply_state(page, app_cfg)
            self._baseline[app_key] = cur_text
            self._baseline_count[app_key] = cur_count
            self._awaiting_reply[app_key] = True
            self._completed_wait[app_key] = False

            confirm_btn = self._locate_target_with_retry(
                page,
                app_cfg.get("deep_research_confirm", []),
                target_name="deep research confirm button",
                app=app,
                require_enabled=True,
                kill=active_kill,
            )
            self._point_at(confirm_btn)
            confirm_btn.click()
            _, aborted = self._sleep_chunked(0.5, kill=active_kill, chunk_seconds=0.25)
            if aborted or is_killed(active_kill):
                raise RuntimeError(f"Deep Research confirmation for {app} aborted by kill switch.")

            self._active_mode[app_key] = "deep_research"
            return "Confirmed Gemini Deep Research plan."

        if app_key == "gemini" and "deep" in mode_low:
            self._select_gemini_deep_research(page, app, app_cfg, active_kill)

            # Check for optional Deep Research confirmation modal
            confirm_btn = self._resolve_target(
                page,
                app_cfg.get("deep_research_confirm", []),
                require_enabled=True,
                kill=active_kill,
            )
            if confirm_btn is not None:
                cur_text, cur_count = self._latest_reply_state(page, app_cfg)
                self._baseline[app_key] = cur_text
                self._baseline_count[app_key] = cur_count
                self._awaiting_reply[app_key] = True
                self._completed_wait[app_key] = False
                self._point_at(confirm_btn)
                confirm_btn.click()
                _, aborted = self._sleep_chunked(0.5, kill=active_kill, chunk_seconds=0.25)
                if aborted or is_killed(active_kill):
                    raise RuntimeError(f"Mode selection for {app} aborted by kill switch.")

            self._active_mode[app_key] = "deep_research"
            return "Selected Gemini Deep Research mode."

        if mode_low in ("default", "normal", "standard", "chat"):
            self._active_mode.pop(app_key, None)
            return f"Reset mode to '{mode}' for {app}."

        raise ValueError(f"Unsupported mode '{mode}' for {app}.")


    @staticmethod
    def _page_signature(page: Any) -> int | None:
        """A cheap fingerprint of the visible page text, or None when it cannot be read."""
        try:
            text = page.inner_text("body")
        except Exception as exc:
            if is_failsafe(exc):
                raise
            return None
        return hash(text) if isinstance(text, str) else None

    def _gemini_deep_research_active(self, page: Any, app_cfg: dict[str, Any]) -> bool:
        """True if Gemini already shows Deep Research as switched on (its chip or the research placeholder)."""
        selectors = list(app_cfg.get("deep_research_active", []))
        if not selectors:
            return False
        return self._resolve_target(page, selectors) is not None

    _WINDOW_JS = (
        "() => ({sx: window.screenX, sy: window.screenY, ow: window.outerWidth, oh: window.outerHeight, "
        "iw: window.innerWidth, ih: window.innerHeight, dpr: window.devicePixelRatio})"
    )

    def _point_at(self, target: Any, kind: str = "click") -> None:
        """Show the agent's cursor on ``target`` (browser clicks never move the real mouse). Never raises."""
        if self.pause_gate is not None:
            self.pause_gate()
        hook = self.cursor_hook
        if hook is None:
            return
        try:
            page = getattr(target, "page", None)
            box = target.bounding_box(timeout=800)
            if page is None or not box:
                return
            win = page.evaluate(self._WINDOW_JS)
            dpr = float(win.get("dpr") or 1.0)
            border = max(0.0, (float(win["ow"]) - float(win["iw"])) / 2.0)
            top = max(0.0, float(win["oh"]) - float(win["ih"]) - border)
            x = (float(win["sx"]) + border + float(box["x"]) + float(box["width"]) / 2.0) * dpr
            y = (float(win["sy"]) + top + float(box["y"]) + float(box["height"]) / 2.0) * dpr
            hook(int(x), int(y), kind, 0.35)
            page.wait_for_timeout(350)  # let the cursor arrive before the click lands
        except Exception:  # noqa: BLE001 - the view must not break a click
            pass

    def _click_and_wait(self, target: Any, app: str, kill: Any | None, seconds: float = 0.6) -> None:
        self._point_at(target)
        target.click()
        _, aborted = self._sleep_chunked(seconds, kill=kill, chunk_seconds=0.25)
        if aborted or is_killed(kill):
            raise RuntimeError(f"Mode selection for {app} aborted by kill switch.")

    def _resolve_waiting(
        self, page: Any, selectors: list[str], kill: Any | None, seconds: float = 3.0
    ) -> Any | None:
        """Resolve a menu entry that is still animating open: look now, then every 0.4 s for up to ``seconds``."""
        waited = 0.0
        while True:
            found = self._resolve_target(page, selectors, require_enabled=True, kill=kill)
            if found is not None or waited >= seconds:
                return found
            _, aborted = self._sleep_chunked(0.4, kill=kill, chunk_seconds=0.2)
            if aborted or is_killed(kill):
                raise RuntimeError("Mode selection for gemini aborted by kill switch.")
            waited += 0.4

    def _wait_deep_research_active(self, page: Any, app_cfg: dict[str, Any], kill: Any | None) -> bool:
        """After clicking the item, wait a few seconds for the chip. With no active-selectors configured, trust it."""
        if not app_cfg.get("deep_research_active"):
            return True
        for _ in range(8):
            if self._gemini_deep_research_active(page, app_cfg):
                return True
            _, aborted = self._sleep_chunked(0.4, kill=kill, chunk_seconds=0.2)
            if aborted or is_killed(kill):
                raise RuntimeError("Mode selection for gemini aborted by kill switch.")
        return False

    def _select_gemini_deep_research(self, page: Any, app: str, app_cfg: dict[str, Any], kill: Any | None) -> None:
        """Switch Gemini to Deep Research by following the menu the page really shows.

        Nothing here depends on where the message box is: the menu is found by its labels, so it works whether the
        box is centred (new chat) or docked at the bottom (open conversation), and whether the menu opens above or
        below it. Flow: message-box "+" button -> "More tools" (when the item is not listed directly) -> "Deep
        Research". If a step cannot be found, a screenshot is sent to the model and, only if that fails too, the
        person is asked.
        """
        if self._gemini_deep_research_active(page, app_cfg):
            return

        legacy = list(app_cfg.get("mode_selector", []))
        item_selectors = (
            list(app_cfg.get("deep_research_item", []))
            + list(app_cfg.get("mode_option", []))
            + [s for s in legacy if "deep" in s.lower() or "research" in s.lower()]
        )
        opener_selectors = list(app_cfg.get("composer_menu_button", [])) + [
            s for s in legacy if "deep" not in s.lower() and "research" not in s.lower()
        ]
        more_selectors = list(app_cfg.get("more_tools_item", []))

        def _note(text: str) -> None:
            print(f"  [deep-research] {text}")

        item_selectors += self._learned(app, "Deep Research option")
        opener_selectors += self._learned(app, "composer menu button")
        more_selectors += self._learned(app, "more tools item")

        item = self._resolve_target(page, item_selectors, require_enabled=True, kill=kill)
        if item is None and opener_selectors:
            opener = self._resolve_target(page, opener_selectors, require_enabled=True, kill=kill)
            if opener is None:
                opener = self._dom_find(page, app, "composer menu button", require_enabled=True, kill=kill)
            if opener is None:
                _note("the + button was not found")
            else:
                _note(f"opening the + menu via {self._last_matched_selector}")
                self._click_and_wait(opener, app, kill)
                # Deep Research is listed directly in some layouts and under "More tools" in others; whichever
                # shows up first once the menu has opened is used.
                item = self._resolve_waiting(page, item_selectors, kill, seconds=1.2)
                if item is None and more_selectors:
                    more = self._resolve_waiting(page, more_selectors, kill)
                    if more is None:
                        more = self._dom_find(page, app, "more tools item", require_enabled=True, kill=kill)
                    if more is None:
                        _note("'More tools' was not found after opening the + menu")
                    else:
                        _note(f"opening 'More tools' via {self._last_matched_selector}")
                        # A sub-menu often opens when the pointer rests on its entry, and a click then closes it
                        # again. So hover first, click only if nothing opened, and click once more if that closed it.
                        hover = getattr(more, "hover", None)
                        if callable(hover):
                            try:
                                hover()
                            except Exception as exc:
                                if is_failsafe(exc):
                                    raise
                            item = self._resolve_waiting(page, item_selectors, kill, seconds=1.2)
                        for _attempt in range(2):
                            if item is not None:
                                break
                            self._click_and_wait(more, app, kill)
                            item = self._resolve_waiting(page, item_selectors, kill, seconds=1.2)
                        if item is None:
                            item = self._dom_find(page, app, "Deep Research option", require_enabled=True, kill=kill)
                        if item is None:
                            _note("'Deep Research' was not found under 'More tools'")

        goal = (
            "Switch Gemini to Deep Research mode. In the message box, click the '+' button, open 'More tools' if "
            "Deep Research is not listed, then click 'Deep Research'. It is on when a 'Deep Research' chip shows "
            "in the message box and the placeholder reads 'What do you want to research?'. Do not send anything."
        )

        def _is_on() -> bool:
            return self._gemini_deep_research_active(page, app_cfg)

        if item is None:
            if self.helper is not None and self.helper.heal(page, goal, _is_on, app=app, kill=kill):
                return
            item = self._locate_target_with_retry(
                page,
                item_selectors,
                target_name="Deep Research option",
                app=app,
                require_enabled=True,
                kill=kill,
                heal=False,
            )

        self._click_and_wait(item, app, kill)
        if self._wait_deep_research_active(page, app_cfg, kill):
            return
        if self.helper is not None and self.helper.heal(page, goal, _is_on, app=app, kill=kill):
            return
        msg = (
            "Clicked Deep Research but Gemini did not switch it on (no Deep Research chip appeared). "
            "Please check the browser window."
        )
        if self.audit:
            self.audit.log("browser_target_missing", app=app, target="Deep Research active")
        if self.ask_human is not None:
            raise_if_denied_or_aborted(self.ask_human(msg))
        raise RuntimeError(msg)


def _instantiate_driver(**kwargs: Any) -> Any:
    """Instantiate BrowserDriver while tolerating test mocks with narrower __init__ signatures."""
    import inspect as _inspect

    try:
        sig = _inspect.signature(BrowserDriver)
        params = sig.parameters
        if any(p.kind == _inspect.Parameter.VAR_KEYWORD for p in params.values()):
            filtered = kwargs
        else:
            filtered = {k: v for k, v in kwargs.items() if k in params}
    except (TypeError, ValueError):
        filtered = kwargs
    return BrowserDriver(**filtered)


def run_doctor_ui(browser: str | None = None, browser_path: str | None = None) -> int:
    """Test every selector in selectors.json live and report valid vs stale."""
    print("\n" + "=" * 80)
    print(" HUSH BROWSER UI SELECTOR DOCTOR (--doctor-ui)")
    print("=" * 80)

    driver = _instantiate_driver(browser=browser, browser_path=browser_path)
    disp = getattr(driver, "browser_display_name", "browser")
    selectors = load_selectors()

    total_selectors = 0
    valid_selectors = 0

    try:
        try:
            driver.ensure_browser()
        except Exception as exc:
            if is_failsafe(exc):
                raise
            print(f"[FAIL] Could not launch {disp} or connect via CDP: {exc}")
            return 1

        print(f"Connected to dedicated {disp} on 127.0.0.1:{driver.port}")
        print(f"Profile: {driver.profile_dir}\n")

        for app, cfg in selectors.items():
            url = cfg.get("url", "")
            print(f"--- Checking {app.upper()} ({url}) ---")
            try:
                page = driver.get_or_create_page(url)
                page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception as e:
                print(f"  [WARN] Failed to load {url}: {e}")
                continue

            for category, sel_list in cfg.items():
                if category == "url":
                    continue
                if not isinstance(sel_list, list):
                    continue

                for sel in sel_list:
                    total_selectors += 1
                    try:
                        count = page.locator(sel).count()
                        is_vis = False
                        if count > 0:
                            is_vis = page.locator(sel).first.is_visible(timeout=500)
                        status = "VALID" if is_vis else ("IN_DOM" if count > 0 else "STALE")
                        if is_vis:
                            valid_selectors += 1
                        print(f"  [{status:<6}] {app}.{category:<14} -> {sel}")
                    except Exception as err:
                        print(f"  [ERROR ] {app}.{category:<14} -> {sel} ({err})")

            print()

        print("-" * 80)
        print(f"SELECTOR AUDIT SUMMARY: {valid_selectors}/{total_selectors} active selectors visible")
        print("=" * 80 + "\n")
        return 0
    finally:
        driver.close()


def run_login(browser: str | None = None, browser_path: str | None = None) -> int:
    """Open a visible browser window so you can log in to Claude and Gemini once.

    The login is stored in the dedicated Hush profile, which background (headless) runs then reuse.
    """
    driver = _instantiate_driver(
        ask_human=lambda msg: input(f"\n>>> {msg}\n    ") or "ok",
        background=False,
        browser=browser,
        browser_path=browser_path,
    )
    try:
        disp = getattr(driver, "browser_display_name", "browser")
        for app in ("claude", "gemini"):
            print(f"Opening {app.title()} in {disp}...")
            driver.navigate_app(app)
            print(f"  {app.title()}: logged in.")
        print("\nDone. Background runs can now use these logins.")
        import inspect as _inspect

        from core.readiness import record_login

        rec_params = _inspect.signature(record_login).parameters
        if "source" in rec_params:
            record_login(driver.profile_dir, source="manual", browser=driver.browser_name)
        else:
            record_login(driver.profile_dir)
        return 0
    except Exception as exc:
        print(f"Login check failed: {exc}")
        return 1
    finally:
        driver.close(reason="login_done")
