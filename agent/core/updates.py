"""Opt-in update check.

Hush never phones home on its own. When the user presses **Check for updates** in the dashboard, the server asks GitHub for
the latest published release (a public, anonymous request that carries no data about the user or their runs) and compares
version numbers.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from core.version import LATEST_RELEASE_API, RELEASES_URL, __version__

_VERSION_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-.+]?([0-9A-Za-z.-]+))?$")
TIMEOUT_SECONDS = 5.0

Fetch = Callable[[str, float], tuple[int, dict[str, Any]]]


def parse_version(text: str) -> tuple[int, int, int, bool] | None:
    """``"v1.2.3-beta.1"`` becomes ``(1, 2, 3, True)``; the last item is True for a pre-release."""
    match = _VERSION_RE.match((text or "").strip())
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3)), bool(match.group(4))


def is_newer(latest: str, current: str) -> bool:
    """True when ``latest`` is a later version than ``current``. A final release beats a pre-release of the same number."""
    a, b = parse_version(latest), parse_version(current)
    if a is None or b is None:
        return False
    return (a[:3], not a[3]) > (b[:3], not b[3])


def _fetch(url: str, timeout: float) -> tuple[int, dict[str, Any]]:
    import requests

    resp = requests.get(
        url,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "hush-update-check"},
        timeout=timeout,
    )
    data = resp.json() if resp.status_code == 200 else {}
    return resp.status_code, data if isinstance(data, dict) else {}


def check_latest(fetch: Fetch = _fetch, current: str = __version__, timeout: float = TIMEOUT_SECONDS) -> dict[str, Any]:
    """Compare the running version with the newest GitHub release. Never raises."""
    base: dict[str, Any] = {
        "ok": False,
        "current": current,
        "latest": None,
        "update_available": False,
        "url": RELEASES_URL,
        "detail": "",
    }
    try:
        status, data = fetch(LATEST_RELEASE_API, timeout)
    except Exception:  # network down, DNS, TLS, bad JSON: all mean "could not check"
        base["detail"] = "Could not reach GitHub. Check your internet connection and try again."
        return base
    if status == 404:
        base.update(ok=True, detail="No release has been published yet, so you are on the newest version.")
        return base
    if status != 200:
        base["detail"] = f"GitHub answered with status {status}. Try again later."
        return base
    tag = str(data.get("tag_name") or "").strip()
    if parse_version(tag) is None:
        base["detail"] = "GitHub returned a release name Hush could not read."
        return base
    url = str(data.get("html_url") or "")
    base.update(ok=True, latest=tag.lstrip("v"), url=url if url.startswith("https://github.com/") else RELEASES_URL)
    if is_newer(tag, current):
        base.update(update_available=True, detail=f"Version {tag.lstrip('v')} is available.")
    else:
        base["detail"] = "You are on the newest version."
    return base
