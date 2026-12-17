"""Run replay: a time-lapse of what the agent saw and did, as one HTML file you can open and scrub.

While a run is going, every screenshot saved for the live view is also kept as a small JPEG in
``<run_dir>/replay/``. When the run ends, ``build_replay`` writes ``replay.html``: the pictures (embedded, so the
file works on its own) with a one-line caption for each step ("Clicking a button", "Typing", ...) taken from the
audit log. Captions never include typed text or prompts. The pictures stay on this computer, in the run folder.

Limits keep the folder small: about ``MAX_FRAMES`` pictures per run (older ones are thinned out, not the newest),
at most ``MAX_BYTES`` in total. ``HUSH_REPLAY=0`` turns recording off.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import html
import io
import json
import os
import threading
import time
from typing import Any

REPLAY_DIR = "replay"
INDEX_NAME = "index.jsonl"
HTML_NAME = "replay.html"
MAX_FRAMES = 150
MAX_BYTES = 24_000_000
WIDTH = 720
QUALITY = 55
MIN_GAP_SECONDS = 1.0

_lock = threading.Lock()
_last: dict[str, tuple[float, str]] = {}


def enabled() -> bool:
    return os.getenv("HUSH_REPLAY", "1").strip().lower() not in {"0", "false", "no", "off"}


def _read_index(folder: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    try:
        with open(os.path.join(folder, INDEX_NAME), encoding="utf-8") as f:
            for line in f:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and isinstance(item.get("file"), str):
                    items.append(item)
    except OSError:
        pass
    return items


def _write_index(folder: str, items: list[dict[str, Any]]) -> None:
    tmp = os.path.join(folder, INDEX_NAME + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for item in items:
            f.write(json.dumps(item) + "\n")
    os.replace(tmp, os.path.join(folder, INDEX_NAME))


def _shrink(png: bytes) -> bytes | None:
    from PIL import Image

    with Image.open(io.BytesIO(png)) as img:
        rgb = img.convert("RGB")
    if rgb.width > WIDTH:
        height = max(1, round(rgb.height * WIDTH / rgb.width))
        rgb = rgb.resize((WIDTH, height), Image.Resampling.BOX)
    out = io.BytesIO()
    rgb.save(out, format="JPEG", quality=QUALITY, optimize=True)
    return out.getvalue()


def _thin(folder: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Over the limit: drop every second picture, keeping the first and the newest."""
    keep: list[dict[str, Any]] = []
    for i, item in enumerate(items):
        if i % 2 == 0 or i == len(items) - 1:
            keep.append(item)
        else:
            try:
                os.remove(os.path.join(folder, item["file"]))
            except OSError:
                pass
    return keep


def record_frame(
    run_dir: str,
    png: bytes,
    *,
    label: str = "",
    source: str = "desktop",
    step: int | None = None,
    now: float | None = None,
) -> bool:
    """Keep a small copy of this screenshot for the replay. Never raises."""
    if not enabled() or not png:
        return False
    try:
        stamp = time.time() if now is None else now
        digest = hashlib.sha1(png, usedforsecurity=False).hexdigest()
        with _lock:
            previous = _last.get(run_dir)
            if previous is not None and (digest == previous[1] or stamp - previous[0] < MIN_GAP_SECONDS):
                return False
            jpeg = _shrink(png)
            if not jpeg:
                return False
            folder = os.path.join(run_dir, REPLAY_DIR)
            os.makedirs(folder, exist_ok=True)
            items = _read_index(folder)
            name = f"f{int(stamp * 1000)}.jpg"
            with open(os.path.join(folder, name), "wb") as f:
                f.write(jpeg)
            items.append({"file": name, "time": stamp, "label": label[:80], "source": source, "step": step})
            total = sum(_size(folder, i) for i in items)
            while len(items) > 2 and (len(items) > MAX_FRAMES or total > MAX_BYTES):
                items = _thin(folder, items)
                total = sum(_size(folder, i) for i in items)
            _write_index(folder, items)
            _last[run_dir] = (stamp, digest)
        return True
    except Exception:  # noqa: BLE001 - the replay must never break a run
        return False


def _size(folder: str, item: dict[str, Any]) -> int:
    try:
        return os.path.getsize(os.path.join(folder, item["file"]))
    except OSError:
        return 0


def _audit_events(run_dir: str) -> list[tuple[float, str]]:
    """(epoch seconds, caption) for each action in the audit log. Typed text and prompts are never included."""
    from core.overlay_state import describe_action

    events: list[tuple[float, str]] = []
    try:
        with open(os.path.join(run_dir, "audit.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    when = datetime.datetime.fromisoformat(entry["ts"]).timestamp()
                except (ValueError, KeyError, TypeError):
                    continue
                kind = entry.get("event")
                fields = entry.get("fields") or {}
                if kind == "tool_call" and isinstance(fields, dict):
                    args = fields.get("args")
                    events.append(
                        (when, describe_action(str(fields.get("tool", "")), args if isinstance(args, dict) else {}))
                    )
                elif kind == "gate":
                    events.append((when, "Waiting for you"))
    except OSError:
        pass
    return events


def _captions(items: list[dict[str, Any]], events: list[tuple[float, str]]) -> list[str]:
    captions: list[str] = []
    for item in items:
        current = "Starting"
        for when, text in events:
            if when <= float(item.get("time", 0)) + 0.5:
                current = text
            else:
                break
        captions.append(current)
    return captions


def build_replay(run_dir: str) -> str | None:
    """Write ``replay.html`` for a run. Returns its path, or None if there is nothing to show."""
    folder = os.path.join(run_dir, REPLAY_DIR)
    items = _read_index(folder)
    if not items:
        return None
    events = sorted(_audit_events(run_dir))
    captions = _captions(items, events)
    start = float(items[0].get("time", 0))
    frames: list[dict[str, Any]] = []
    for item, caption in zip(items, captions, strict=True):
        try:
            with open(os.path.join(folder, item["file"]), "rb") as f:
                data = base64.b64encode(f.read()).decode("ascii")
        except OSError:
            continue
        frames.append(
            {
                "img": "data:image/jpeg;base64," + data,
                "t": round(float(item.get("time", 0)) - start, 1),
                "caption": caption,
                "where": "browser" if item.get("source") == "browser" else "screen",
            }
        )
    if not frames:
        return None
    run_name = os.path.basename(os.path.normpath(run_dir))
    page = _PAGE.replace("__TITLE__", html.escape(f"Hush replay {run_name}")).replace(
        "__DATA__", json.dumps(frames).replace("</", "<\\/")
    )
    path = os.path.join(run_dir, HTML_NAME)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    os.replace(tmp, path)
    return path


_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
:root{color-scheme:light dark;--bg:#f4f1fa;--fg:#241f31;--mut:#6f6784;--card:#fff;--acc:#b06ae8}
@media (prefers-color-scheme:dark){:root{--bg:#15121c;--fg:#f0ecf8;--mut:#9a92b0;--card:#211c2d}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px system-ui,sans-serif;
display:flex;flex-direction:column;align-items:center;gap:14px;padding:16px}
h1{font-size:15px;font-weight:600;margin:0;color:var(--mut)}
.shot{width:min(100%,960px);background:var(--card);border-radius:14px;overflow:hidden;
box-shadow:0 8px 30px rgba(0,0,0,.18)}.shot img{display:block;width:100%;height:auto}
#cap{font-size:18px;min-height:1.4em;text-align:center}
.bar{width:min(100%,960px);display:flex;align-items:center;gap:10px}
button,select{font:inherit;color:inherit;background:var(--card);border:1px solid var(--mut);border-radius:10px;padding:6px 12px}
input[type=range]{flex:1;accent-color:var(--acc)}small{color:var(--mut)}
</style></head><body>
<h1>__TITLE__</h1>
<div class="shot"><img id="img" alt="What the agent saw"></div>
<div id="cap" aria-live="polite"></div>
<div class="bar"><button id="play" aria-label="Play or pause">Play</button>
<input id="seek" type="range" min="0" value="0" aria-label="Position">
<select id="speed" aria-label="Speed"><option value="1500">0.5x</option><option value="800" selected>1x</option>
<option value="400">2x</option><option value="200">4x</option></select><small id="pos"></small></div>
<small>Space plays or pauses, the arrow keys step.</small>
<script>
const F=__DATA__;let i=0,timer=null;
const $=id=>document.getElementById(id),seek=$("seek");seek.max=F.length-1;
function show(n){i=Math.max(0,Math.min(F.length-1,n));$("img").src=F[i].img;
$("cap").textContent=F[i].caption+(F[i].where==="browser"?" (browser)":"");
seek.value=i;$("pos").textContent=(i+1)+" / "+F.length+"  "+F[i].t+"s"}
function stop(){clearInterval(timer);timer=null;$("play").textContent="Play"}
function play(){if(i>=F.length-1)show(0);$("play").textContent="Pause";
timer=setInterval(()=>{if(i>=F.length-1){stop();return}show(i+1)},+$("speed").value)}
function toggle(){timer?stop():play()}
$("play").onclick=toggle;seek.oninput=()=>{stop();show(+seek.value)};
$("speed").onchange=()=>{if(timer){stop();play()}};
addEventListener("keydown",e=>{if(e.key===" "){e.preventDefault();toggle()}
else if(e.key==="ArrowRight"){stop();show(i+1)}else if(e.key==="ArrowLeft"){stop();show(i-1)}});
show(0);
</script></body></html>
"""
