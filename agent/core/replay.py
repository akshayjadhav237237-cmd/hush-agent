"""Run replay: a time-lapse of what the agent saw and did, as one self-contained HTML file.

While a run is going, every screenshot saved for the live view is also kept as a small JPEG in
``<run_dir>/replay/``. When the run ends (or when ``--replay`` is passed), ``build_replay`` writes
``replay.html``: embedded screenshots, per-step captions (tool name, plain-language action, status,
timestamp, duration), jump controls for decisions/gates/errors/rounds, round-to-round artifact diffs,
and a dark/light theme toggle.

Captions never include typed text or prompts. All HTML and JSON are escaped so embedded content
cannot break out of the page. No external network requests are made.
``HUSH_REPLAY=0`` turns recording off.
"""

from __future__ import annotations

import base64
import datetime
import difflib
import hashlib
import html
import io
import json
import os
import re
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
MAX_DIFF_ARTIFACT_CHARS = 12_000
MAX_DIFF_LINES = 400
MAX_DIFF_ARTIFACTS = 24

_ROUND_ARTIFACT_RE = re.compile(r"^(.+?)_(\d+)$")

_GATE_EVENTS = frozenset(
    {
        "gate",
        "gate_halt",
        "gate_timeout",
        "gate_input_unavailable",
        "escalation_prompted",
        "human_note",
    }
)
_ERROR_EVENTS = frozenset(
    {
        "model_failure",
        "retry",
        "finish_rejected",
        "stuck",
        "kill",
        "failsafe_abort",
        "budget_exceeded",
        "limit",
    }
)
_DECISION_EVENTS = frozenset(
    {
        "model_text",
        "escalation_approved",
        "escalation_blocked",
        "switch",
        "plan_only_complete",
        "finish",
    }
)
_ROUND_EVENTS = frozenset({"round", "round_start", "round_end", "checkpoint"})
_DECISION_TOOLS = frozenset({"browser_select_mode", "switch_account", "finish"})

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


def _format_ts(epoch: float) -> str:
    try:
        dt = datetime.datetime.fromtimestamp(epoch, datetime.timezone.utc)
        return dt.strftime("%H:%M:%S UTC")
    except (OSError, OverflowError, ValueError):
        return ""


def _safe_int(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float) and val.is_integer():
        return int(val)
    return None


def _duration_ms_from_fields(fields: dict[str, Any]) -> int | None:
    raw_ms = fields.get("duration_ms")
    if isinstance(raw_ms, (int, float)) and not isinstance(raw_ms, bool) and raw_ms >= 0:
        return round(float(raw_ms))
    raw_s = fields.get("duration") or fields.get("elapsed_s")
    if isinstance(raw_s, (int, float)) and not isinstance(raw_s, bool) and raw_s >= 0:
        return round(float(raw_s) * 1000)
    return None


def _result_is_error(fields: dict[str, Any]) -> bool:
    if fields.get("ok") is False:
        return True
    if fields.get("error"):
        return True
    exit_code = _safe_int(fields.get("exit_code"))
    if exit_code is not None and exit_code != 0:
        return True
    status = str(fields.get("status", "")).strip().lower()
    if status in {"error", "failed", "failure"}:
        return True
    res = str(fields.get("result", "")).strip().lower()
    return res.startswith(("error:", "traceback", "failed:"))


def _event_round(kind: str, tool: str, fields: dict[str, Any]) -> int | None:
    explicit = _safe_int(fields.get("round"))
    if explicit is not None and explicit >= 0:
        return explicit
    if tool == "save_artifact":
        args = fields.get("args")
        name = ""
        if isinstance(args, dict):
            name = str(args.get("name") or "")
        if not name:
            name = str(fields.get("name") or fields.get("artifact") or "")
        m = _ROUND_ARTIFACT_RE.match(name.strip())
        if m:
            return int(m.group(2))
    if kind == "plan_only_complete":
        return 1
    return None


def _audit_entries(run_dir: str) -> list[dict[str, Any]]:
    """Structured, redacted audit entries for the replay timeline. Never includes typed text or prompts."""
    from core.audit import redact
    from core.overlay_state import describe_action

    entries: list[dict[str, Any]] = []
    pending_calls: dict[str, list[tuple[float, dict[str, Any]]]] = {}
    last_round: int | None = None

    try:
        with open(os.path.join(run_dir, "audit.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    when = datetime.datetime.fromisoformat(entry["ts"]).timestamp()
                except (ValueError, KeyError, TypeError):
                    continue

                kind = str(entry.get("event") or "")
                fields = entry.get("fields")
                if not isinstance(fields, dict):
                    fields = {}

                step = _safe_int(fields.get("step"))
                if step is None:
                    step = _safe_int(entry.get("seq"))

                tool = ""
                if kind in {"tool_call", "tool_result"}:
                    tool = str(fields.get("tool") or fields.get("name") or "").strip()

                caption = ""
                status = "info"
                markers: list[str] = []
                duration_ms = _duration_ms_from_fields(fields)
                round_num = _event_round(kind, tool, fields)

                if kind == "tool_call":
                    args = fields.get("args")
                    safe_args = args if isinstance(args, dict) else {}
                    caption = redact(describe_action(tool, safe_args), limit=120)
                    status = "ok"
                    if tool == "notify_human":
                        status = "gate"
                        markers.append("gate")
                    elif tool in _DECISION_TOOLS:
                        status = "decision"
                        markers.append("decision")
                    if tool == "save_artifact" and round_num is not None:
                        markers.append("round")
                    item = {
                        "t": when,
                        "ts": _format_ts(when),
                        "kind": kind,
                        "tool": tool,
                        "caption": caption,
                        "status": status,
                        "duration_ms": duration_ms,
                        "round": round_num,
                        "step": step,
                        "markers": markers,
                    }
                    if tool:
                        pending_calls.setdefault(tool, []).append((when, item))
                    entries.append(item)
                    if round_num is not None and round_num != last_round:
                        last_round = round_num
                    continue

                if kind == "tool_result":
                    matched_call: tuple[float, dict[str, Any]] | None = None
                    if tool and pending_calls.get(tool):
                        matched_call = pending_calls[tool].pop(0)
                        if duration_ms is None:
                            delta_ms = round((when - matched_call[0]) * 1000)
                            if delta_ms >= 0:
                                duration_ms = delta_ms
                        if matched_call[1]["duration_ms"] is None and duration_ms is not None:
                            matched_call[1]["duration_ms"] = duration_ms

                    if _result_is_error(fields):
                        status = "error"
                        markers.append("error")
                        caption = f"{tool or 'Action'} failed"
                        if matched_call is not None:
                            matched_call[1]["status"] = "error"
                            if "error" not in matched_call[1]["markers"]:
                                matched_call[1]["markers"].append("error")
                    else:
                        status = "ok"
                        caption = f"Finished {tool}" if tool else "Action complete"
                    entries.append(
                        {
                            "t": when,
                            "ts": _format_ts(when),
                            "kind": kind,
                            "tool": tool,
                            "caption": caption,
                            "status": status,
                            "duration_ms": duration_ms,
                            "round": round_num,
                            "step": step,
                            "markers": markers,
                        }
                    )
                    continue

                if kind == "gate":
                    caption = "Waiting for you"
                    trigger = str(fields.get("trigger") or "").strip()
                    if trigger:
                        caption = f"Waiting for you ({redact(trigger, limit=40)})"
                    status = "gate"
                    markers.append("gate")
                elif kind == "escalation_prompted":
                    target = redact(str(fields.get("target") or "action"), limit=40)
                    caption = f"Asked permission for {target}"
                    status = "gate"
                    markers.append("gate")
                elif kind == "escalation_approved":
                    caption = "Permission approved"
                    status = "decision"
                    markers.append("decision")
                elif kind == "escalation_blocked":
                    caption = "Permission declined"
                    status = "decision"
                    markers.append("decision")
                elif kind == "gate_halt":
                    caption = "Paused at attention gate"
                    status = "gate"
                    markers.append("gate")
                elif kind == "gate_timeout":
                    caption = "Attention gate timed out"
                    status = "gate"
                    markers.append("gate")
                elif kind == "human_note":
                    caption = "Human note received"
                    status = "gate"
                    markers.append("gate")
                elif kind == "model_failure":
                    caption = "Model call failed"
                    status = "error"
                    markers.append("error")
                elif kind == "retry":
                    attempt = _safe_int(fields.get("attempt"))
                    caption = f"Retrying after error (attempt {attempt})" if attempt is not None else "Retrying after error"
                    status = "error"
                    markers.append("error")
                elif kind == "finish_rejected":
                    caption = "Finish rejected"
                    status = "error"
                    markers.append("error")
                elif kind == "stuck":
                    caption = "Run appears stuck"
                    status = "error"
                    markers.append("error")
                elif kind == "kill":
                    caption = "Run stopped by user"
                    status = "error"
                    markers.append("error")
                elif kind == "failsafe_abort":
                    caption = "Run aborted by failsafe"
                    status = "error"
                    markers.append("error")
                elif kind == "budget_exceeded":
                    caption = "Budget limit reached"
                    status = "error"
                    markers.append("error")
                elif kind == "limit":
                    caption = "Rate limit reached"
                    status = "error"
                    markers.append("error")
                elif kind == "model_text":
                    caption = "Deciding next step"
                    status = "decision"
                    markers.append("decision")
                elif kind == "switch":
                    caption = "Switched account profile"
                    status = "decision"
                    markers.append("decision")
                elif kind == "plan_only_complete":
                    caption = "Plan completed"
                    status = "decision"
                    markers.extend(["decision", "round"])
                elif kind == "finish":
                    caption = "Run finished"
                    status = "decision"
                    markers.append("decision")
                elif kind == "checkpoint":
                    caption = f"Checkpoint saved (step {step})" if step is not None else "Checkpoint saved"
                    status = "round"
                    markers.append("round")
                elif kind in _ROUND_EVENTS:
                    caption = f"Round {round_num}" if round_num is not None else "Round boundary"
                    status = "round"
                    markers.append("round")
                elif kind == "run_start":
                    caption = "Run started"
                    status = "info"
                elif kind == "paused":
                    caption = "Paused"
                    status = "info"
                elif kind == "resumed_from_pause":
                    caption = "Resumed"
                    status = "info"
                else:
                    continue

                if round_num is not None and round_num != last_round:
                    last_round = round_num
                    if "round" not in markers:
                        markers.append("round")

                entries.append(
                    {
                        "t": when,
                        "ts": _format_ts(when),
                        "kind": kind,
                        "tool": tool,
                        "caption": caption,
                        "status": status,
                        "duration_ms": duration_ms,
                        "round": round_num,
                        "step": step,
                        "markers": sorted(set(markers)),
                    }
                )
    except OSError:
        pass

    entries.sort(key=lambda item: float(item["t"]))
    return entries


def _audit_events(run_dir: str) -> list[tuple[float, str]]:
    """(epoch seconds, caption) for each action in the audit log. Typed text and prompts are never included."""
    return [
        (float(entry["t"]), str(entry["caption"]))
        for entry in _audit_entries(run_dir)
        if entry["kind"] in {"tool_call", "gate"}
    ]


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


def _assign_entries_to_frames(
    items: list[dict[str, Any]],
    entries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Attach caption, tool, status, timestamp, duration, round, step, and markers to each frame."""
    metadata: list[dict[str, Any]] = []
    prev_cutoff = float("-inf")
    latest_action: dict[str, Any] | None = None

    for item in items:
        frame_time = float(item.get("time", 0))
        cutoff = frame_time + 0.5
        window_markers: set[str] = set()
        window_duration: int | None = None
        window_status = ""

        for entry in entries:
            et = float(entry["t"])
            if et > cutoff:
                break
            if entry["kind"] in {"tool_call", "gate"} or entry["markers"]:
                latest_action = entry
            if et > prev_cutoff:
                for m in entry.get("markers") or ():
                    window_markers.add(str(m))
                if entry.get("duration_ms") is not None:
                    window_duration = int(entry["duration_ms"])
                if entry.get("status") == "error":
                    window_status = "error"
                elif entry.get("status") == "gate" and window_status != "error":
                    window_status = "gate"

        if latest_action is None:
            meta = {
                "caption": "Starting",
                "tool": "",
                "status": window_status or "info",
                "ts": _format_ts(frame_time),
                "duration_ms": window_duration,
                "round": None,
                "step": _safe_int(item.get("step")),
                "markers": sorted(window_markers),
            }
        else:
            status = window_status or str(latest_action.get("status") or "ok")
            meta = {
                "caption": str(latest_action.get("caption") or "Working"),
                "tool": str(latest_action.get("tool") or ""),
                "status": status,
                "ts": str(latest_action.get("ts") or _format_ts(frame_time)),
                "duration_ms": (
                    window_duration if window_duration is not None else latest_action.get("duration_ms")
                ),
                "round": latest_action.get("round"),
                "step": (
                    _safe_int(item.get("step"))
                    if _safe_int(item.get("step")) is not None
                    else latest_action.get("step")
                ),
                "markers": sorted(window_markers),
            }
        metadata.append(meta)
        prev_cutoff = cutoff

    return metadata


def _diff_lines(from_name: str, to_name: str, from_text: str, to_text: str) -> tuple[list[dict[str, str]], int, int]:
    """Build capped structured unified diff lines with added/removed counts."""
    raw = difflib.unified_diff(
        from_text.splitlines(),
        to_text.splitlines(),
        fromfile=from_name,
        tofile=to_name,
        lineterm="",
        n=2,
    )
    out: list[dict[str, str]] = []
    added = 0
    removed = 0
    for line in raw:
        if len(out) >= MAX_DIFF_LINES:
            out.append({"t": "hdr", "s": "... diff truncated ..."})
            break
        if line.startswith(("+++", "---", "@@")):
            out.append({"t": "hdr", "s": line})
        elif line.startswith("+"):
            added += 1
            out.append({"t": "add", "s": line})
        elif line.startswith("-"):
            removed += 1
            out.append({"t": "del", "s": line})
        else:
            out.append({"t": "ctx", "s": line})
    return out, added, removed


def _build_diffs(run_dir: str) -> dict[str, Any]:
    """Compute redacted round-to-round artifact diffs for the Diff panel."""
    from core.artifacts import list_artifacts, load_artifact
    from core.audit import redact

    names = sorted(list_artifacts(run_dir))[:MAX_DIFF_ARTIFACTS]
    texts: dict[str, str] = {}
    for name in names:
        content = load_artifact(run_dir, name)
        if content is not None:
            texts[name] = redact(content, limit=MAX_DIFF_ARTIFACT_CHARS)

    series: dict[str, list[tuple[int, str]]] = {}
    for name in texts:
        m = _ROUND_ARTIFACT_RE.match(name)
        if m:
            series.setdefault(m.group(1), []).append((int(m.group(2)), name))

    round_diffs: list[dict[str, Any]] = []
    for base, versions in sorted(series.items()):
        versions.sort(key=lambda pair: pair[0])
        if len(versions) < 2:
            continue
        for (r1, n1), (r2, n2) in zip(versions, versions[1:], strict=False):
            lines, added, removed = _diff_lines(n1, n2, texts[n1], texts[n2])
            round_diffs.append(
                {
                    "id": f"{base}:{r1}->{r2}",
                    "label": f"{base}: round {r1} to {r2}",
                    "series": base,
                    "from_name": n1,
                    "to_name": n2,
                    "from_round": r1,
                    "to_round": r2,
                    "added": added,
                    "removed": removed,
                    "lines": lines,
                }
            )

    artifact_lines: dict[str, list[str]] = {
        name: text.splitlines()[:200] for name, text in texts.items()
    }
    return {"round_diffs": round_diffs, "artifacts": artifact_lines}


def _safe_json(obj: Any) -> str:
    """Serialize JSON safely for inline <script> embedding so XSS or tag breakout is impossible."""
    return (
        json.dumps(obj, ensure_ascii=True)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def build_replay(run_dir: str) -> str | None:
    """Write ``replay.html`` for a run. Returns its path, or None if there is nothing to show."""
    folder = os.path.join(run_dir, REPLAY_DIR)
    items = _read_index(folder)
    if not items:
        return None
    entries = _audit_entries(run_dir)
    frame_meta = _assign_entries_to_frames(items, entries)
    start = float(items[0].get("time", 0))
    frames: list[dict[str, Any]] = []
    for item, meta in zip(items, frame_meta, strict=True):
        try:
            with open(os.path.join(folder, item["file"]), "rb") as f:
                data = base64.b64encode(f.read()).decode("ascii")
        except OSError:
            continue
        frames.append(
            {
                "img": "data:image/jpeg;base64," + data,
                "t": round(float(item.get("time", 0)) - start, 1),
                "caption": meta["caption"],
                "where": "browser" if item.get("source") == "browser" else "screen",
                "tool": meta["tool"],
                "status": meta["status"],
                "ts": meta["ts"],
                "duration_ms": meta["duration_ms"],
                "round": meta["round"],
                "step": meta["step"],
                "markers": meta["markers"],
            }
        )
    if not frames:
        return None
    diffs = _build_diffs(run_dir)
    run_name = os.path.basename(os.path.normpath(run_dir))
    page = (
        _PAGE.replace("__TITLE__", html.escape(f"Hush replay {run_name}", quote=True))
        .replace("__DATA__", _safe_json(frames))
        .replace("__DIFFS__", _safe_json(diffs))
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
:root{
  color-scheme:light dark;
  --bg:#f4f5f6;
  --surface:#ffffff;
  --surface-2:#eceef1;
  --fg:#14171a;
  --muted:#525d69;
  --border:#d5dbe1;
  --acc:#0d9488;
  --acc-soft:rgba(13,148,136,0.12);
  --err:#c22d2d;
  --gate:#b45309;
  --dec:#0f766e;
  --rnd:#4b5563;
  --add-bg:#e6f6ec;
  --add-fg:#115e32;
  --del-bg:#fceaea;
  --del-fg:#8a1c1c;
  --font-ui:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  --font-mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){
  :root:not([data-theme="light"]){
    --bg:#111417;
    --surface:#181c20;
    --surface-2:#20252b;
    --fg:#eef1f4;
    --muted:#9aa5b1;
    --border:#2d343d;
    --acc:#2dd4bf;
    --acc-soft:rgba(45,212,191,0.14);
    --err:#f87171;
    --gate:#fbbf24;
    --dec:#5eead4;
    --rnd:#9ca3af;
    --add-bg:#12291c;
    --add-fg:#86efac;
    --del-bg:#2d1517;
    --del-fg:#fca5a5;
  }
}
:root[data-theme="dark"]{
  --bg:#111417;
  --surface:#181c20;
  --surface-2:#20252b;
  --fg:#eef1f4;
  --muted:#9aa5b1;
  --border:#2d343d;
  --acc:#2dd4bf;
  --acc-soft:rgba(45,212,191,0.14);
  --err:#f87171;
  --gate:#fbbf24;
  --dec:#5eead4;
  --rnd:#9ca3af;
  --add-bg:#12291c;
  --add-fg:#86efac;
  --del-bg:#2d1517;
  --del-fg:#fca5a5;
}
*{box-sizing:border-box}
body{
  margin:0;
  background:var(--bg);
  color:var(--fg);
  font:14px/1.45 var(--font-ui);
}
.wrap{
  max-width:1280px;
  margin:0 auto;
  padding:16px;
  display:flex;
  flex-direction:column;
  gap:16px;
}
header{
  display:flex;
  flex-wrap:wrap;
  align-items:center;
  justify-content:space-between;
  gap:12px;
  padding-bottom:12px;
  border-bottom:1px solid var(--border);
}
h1{
  margin:0;
  font-size:16px;
  font-weight:600;
  letter-spacing:-0.01em;
}
.hdr-right{
  display:flex;
  align-items:center;
  gap:8px;
  flex-wrap:wrap;
}
.stat{
  font:12px var(--font-mono);
  color:var(--muted);
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:6px;
  padding:4px 8px;
}
button,select{
  font:13px var(--font-ui);
  color:var(--fg);
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:6px;
  padding:6px 12px;
  cursor:pointer;
}
button:hover:not(:disabled),select:hover:not(:disabled){
  border-color:var(--acc);
}
button:focus-visible,select:focus-visible,input:focus-visible{
  outline:2px solid var(--acc);
  outline-offset:2px;
}
button:disabled{
  opacity:0.45;
  cursor:not-allowed;
}
button.primary{
  background:var(--acc);
  border-color:var(--acc);
  color:#0a1211;
  font-weight:600;
}
.layout{
  display:grid;
  grid-template-columns:minmax(0,1fr) 340px;
  gap:16px;
  align-items:start;
}
@media (max-width:960px){
  .layout{grid-template-columns:1fr}
}
.main{
  display:flex;
  flex-direction:column;
  gap:12px;
}
.shot{
  position:relative;
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:8px;
  overflow:hidden;
}
.shot img{
  display:block;
  width:100%;
  height:auto;
  min-height:180px;
  background:var(--surface-2);
}
.img-err{
  display:none;
  padding:24px;
  text-align:center;
  color:var(--muted);
}
.where-badge{
  position:absolute;
  top:12px;
  right:12px;
  font:11px var(--font-mono);
  text-transform:uppercase;
  letter-spacing:0.04em;
  background:var(--surface);
  color:var(--fg);
  border:1px solid var(--border);
  border-radius:4px;
  padding:2px 6px;
}
.caption-card{
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:8px;
  padding:12px 16px;
  display:flex;
  flex-direction:column;
  gap:8px;
}
.cap-text{
  font-size:16px;
  font-weight:600;
  min-height:1.4em;
}
.meta-row{
  display:flex;
  flex-wrap:wrap;
  align-items:center;
  gap:8px;
  font:12px var(--font-mono);
  color:var(--muted);
}
.pill{
  display:inline-block;
  font:11px var(--font-mono);
  border:1px solid var(--border);
  border-radius:4px;
  padding:2px 6px;
  color:var(--fg);
  background:var(--surface-2);
}
.pill.status-error{color:var(--err);border-color:var(--err)}
.pill.status-gate{color:var(--gate);border-color:var(--gate)}
.pill.status-decision{color:var(--dec);border-color:var(--dec)}
.pill.status-round{color:var(--rnd);border-color:var(--rnd)}
.controls{
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:8px;
  padding:12px 16px;
  display:flex;
  flex-direction:column;
  gap:12px;
}
.timeline-wrap{
  position:relative;
  padding-top:12px;
}
.marker-track{
  position:absolute;
  left:8px;
  right:8px;
  top:0;
  height:10px;
  pointer-events:none;
}
.tick{
  position:absolute;
  top:0;
  width:3px;
  height:10px;
  border-radius:1px;
  transform:translateX(-50%);
}
.tick-decision{background:var(--dec)}
.tick-gate{background:var(--gate)}
.tick-error{background:var(--err)}
.tick-round{background:var(--rnd)}
input[type=range]{
  width:100%;
  accent-color:var(--acc);
  margin:0;
}
.bar{
  display:flex;
  flex-wrap:wrap;
  align-items:center;
  gap:8px;
}
.pos{
  margin-left:auto;
  font:12px var(--font-mono);
  color:var(--muted);
}
.jumps{
  display:flex;
  flex-wrap:wrap;
  align-items:center;
  gap:8px;
  border-top:1px solid var(--border);
  padding-top:12px;
}
.jump-label{
  font-size:12px;
  color:var(--muted);
  margin-right:4px;
}
.jump-btn{
  padding:4px 10px;
  font-size:12px;
  display:inline-flex;
  align-items:center;
  gap:6px;
}
.dot{
  width:7px;
  height:7px;
  border-radius:50%;
  display:inline-block;
}
.dot-decision{background:var(--dec)}
.dot-gate{background:var(--gate)}
.dot-error{background:var(--err)}
.dot-round{background:var(--rnd)}
.hint{
  font-size:12px;
  color:var(--muted);
}
.side{
  background:var(--surface);
  border:1px solid var(--border);
  border-radius:8px;
  display:flex;
  flex-direction:column;
  overflow:hidden;
  max-height:760px;
}
.tabs{
  display:flex;
  border-bottom:1px solid var(--border);
}
.tab{
  flex:1;
  border:0;
  border-radius:0;
  background:transparent;
  padding:10px 12px;
  font-weight:600;
  color:var(--muted);
  border-bottom:2px solid transparent;
}
.tab.active{
  color:var(--fg);
  border-bottom-color:var(--acc);
}
.panel{
  overflow-y:auto;
  padding:8px;
  display:none;
}
.panel.active{
  display:block;
}
.step-item{
  width:100%;
  text-align:left;
  border:1px solid transparent;
  border-radius:6px;
  padding:8px;
  margin-bottom:4px;
  background:transparent;
  display:flex;
  flex-direction:column;
  gap:4px;
}
.step-item:hover{
  background:var(--surface-2);
  border-color:transparent;
}
.step-item.active{
  background:var(--acc-soft);
  border-color:var(--acc);
}
.step-top{
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:8px;
  font:11px var(--font-mono);
  color:var(--muted);
}
.step-cap{
  font-size:13px;
  color:var(--fg);
}
.step-tags{
  display:flex;
  flex-wrap:wrap;
  gap:4px;
}
.diff-controls{
  display:flex;
  flex-direction:column;
  gap:8px;
  padding:4px;
  margin-bottom:8px;
}
.diff-pair{
  display:flex;
  gap:6px;
  align-items:center;
}
.diff-pair select{
  flex:1;
  min-width:0;
}
.diff-summary{
  font:12px var(--font-mono);
  color:var(--muted);
  padding:4px;
}
.diff-box{
  border:1px solid var(--border);
  border-radius:6px;
  overflow-x:auto;
  font:12px/1.45 var(--font-mono);
  background:var(--bg);
}
.dline{
  padding:1px 8px;
  white-space:pre;
}
.dline-add{background:var(--add-bg);color:var(--add-fg)}
.dline-del{background:var(--del-bg);color:var(--del-fg)}
.dline-hdr{color:var(--muted);background:var(--surface-2);font-weight:600}
.empty{
  padding:16px 12px;
  color:var(--muted);
  font-size:13px;
  text-align:center;
}
</style></head><body>
<div class="wrap">
  <header>
    <h1>__TITLE__</h1>
    <div class="hdr-right">
      <span class="stat" id="summary-stat"></span>
      <button id="theme-btn" type="button" aria-label="Toggle color theme">Theme</button>
    </div>
  </header>

  <div class="layout">
    <section class="main">
      <div class="shot">
        <img id="img" alt="What the agent saw">
        <div id="img-err" class="img-err">Frame image could not be displayed.</div>
        <span id="where" class="where-badge"></span>
      </div>

      <div class="caption-card">
        <div id="cap" class="cap-text" aria-live="polite"></div>
        <div class="meta-row" id="meta-row"></div>
      </div>

      <div class="controls">
        <div class="timeline-wrap">
          <div id="marker-track" class="marker-track" aria-hidden="true"></div>
          <input id="seek" type="range" min="0" value="0" aria-label="Timeline position">
        </div>
        <div class="bar">
          <button id="prev" type="button" aria-label="Previous step">Prev</button>
          <button id="play" class="primary" type="button" aria-label="Play or pause">Play</button>
          <button id="next" type="button" aria-label="Next step">Next</button>
          <select id="speed" aria-label="Playback speed">
            <option value="1500">0.5x</option>
            <option value="800" selected>1x</option>
            <option value="400">2x</option>
            <option value="200">4x</option>
          </select>
          <span id="pos" class="pos"></span>
        </div>
        <div class="jumps" id="jumps">
          <span class="jump-label">Jump:</span>
          <button type="button" class="jump-btn" data-marker="decision"><span class="dot dot-decision"></span>Decision <span id="cnt-decision">(0)</span></button>
          <button type="button" class="jump-btn" data-marker="gate"><span class="dot dot-gate"></span>Gate <span id="cnt-gate">(0)</span></button>
          <button type="button" class="jump-btn" data-marker="error"><span class="dot dot-error"></span>Error <span id="cnt-error">(0)</span></button>
          <button type="button" class="jump-btn" data-marker="round"><span class="dot dot-round"></span>Round <span id="cnt-round">(0)</span></button>
        </div>
        <div class="hint">Keys: Space plays or pauses, Left/Right or J/K step.</div>
      </div>
    </section>

    <aside class="side">
      <div class="tabs" role="tablist">
        <button id="tab-steps" class="tab active" type="button" role="tab" aria-selected="true">Steps</button>
        <button id="tab-diff" class="tab" type="button" role="tab" aria-selected="false">Diffs</button>
      </div>
      <div id="panel-steps" class="panel active" role="tabpanel"></div>
      <div id="panel-diff" class="panel" role="tabpanel">
        <div id="diff-body"></div>
      </div>
    </aside>
  </div>
</div>

<script>
const F=__DATA__;let i=0,timer=null;
const D=__DIFFS__;
const $=id=>document.getElementById(id),seek=$("seek");
seek.max=Math.max(0,F.length-1);

const markerIndex={decision:[],gate:[],error:[],round:[]};
F.forEach((f,idx)=>{
  (f.markers||[]).forEach(m=>{if(markerIndex[m])markerIndex[m].push(idx)});
});

function fmtDuration(ms){
  if(ms===null||ms===undefined)return "";
  if(ms<1000)return ms+" ms";
  return (ms/1000).toFixed(1)+" s";
}

function el(tag,cls,text){
  const node=document.createElement(tag);
  if(cls)node.className=cls;
  if(text!==undefined&&text!==null)node.textContent=String(text);
  return node;
}

function setTheme(theme){
  document.documentElement.setAttribute("data-theme",theme);
  $("theme-btn").textContent=theme==="dark"?"Light":"Dark";
}

(function initTheme(){
  const prefersDark=window.matchMedia&&window.matchMedia("(prefers-color-scheme: dark)").matches;
  setTheme(prefersDark?"dark":"light");
})();

$("theme-btn").onclick=()=>{
  const cur=document.documentElement.getAttribute("data-theme")==="dark"?"dark":"light";
  setTheme(cur==="dark"?"light":"dark");
};

const totalTime=F.length?F[F.length-1].t:0;
$("summary-stat").textContent=F.length+" frames  "+totalTime+"s";

const track=$("marker-track");
["error","gate","decision","round"].forEach(m=>{
  const list=markerIndex[m];
  $("cnt-"+m).textContent="("+list.length+")";
  const btn=document.querySelector('[data-marker="'+m+'"]');
  if(btn){
    btn.disabled=list.length===0;
    btn.title=list.length?"Jump to next "+m:"No "+m+" events in this run.";
    btn.onclick=()=>{
      stop();
      if(!list.length)return;
      const next=list.find(idx=>idx>i);
      show(next!==undefined?next:list[0]);
    };
  }
  const denom=Math.max(1,F.length-1);
  list.forEach(idx=>{
    const tick=el("span","tick tick-"+m);
    tick.style.left=(F.length===1?0:(idx/denom)*100)+"%";
    track.appendChild(tick);
  });
});

const stepsPanel=$("panel-steps");
const stepButtons=[];
if(!F.length){
  stepsPanel.appendChild(el("div","empty","No frames recorded for this run."));
}else{
  F.forEach((f,idx)=>{
    const btn=el("button","step-item");
    btn.type="button";
    const top=el("div","step-top");
    top.appendChild(el("span","",("#"+(idx+1))+(f.ts?"  "+f.ts:"")));
    top.appendChild(el("span","",f.t+"s"));
    btn.appendChild(top);
    btn.appendChild(el("div","step-cap",f.caption||"Working"));
    const tags=el("div","step-tags");
    if(f.tool)tags.appendChild(el("span","pill",f.tool));
    if(f.status&&f.status!=="info")tags.appendChild(el("span","pill status-"+f.status,f.status));
    if(f.round!==null&&f.round!==undefined)tags.appendChild(el("span","pill","round "+f.round));
    if(tags.childNodes.length)btn.appendChild(tags);
    btn.onclick=()=>{stop();show(idx)};
    stepsPanel.appendChild(btn);
    stepButtons.push(btn);
  });
}

function renderDiffLines(container,lines,summaryText){
  container.textContent="";
  if(summaryText)container.appendChild(el("div","diff-summary",summaryText));
  const box=el("div","diff-box");
  if(!lines.length){
    box.appendChild(el("div","empty","No text differences between these versions."));
  }else{
    lines.forEach(ln=>{
      box.appendChild(el("div","dline dline-"+ln.t,ln.s));
    });
  }
  container.appendChild(box);
}

function computeSimpleDiff(nameA,linesA,nameB,linesB){
  const out=[
    {t:"hdr",s:"--- "+nameA},
    {t:"hdr",s:"+++ "+nameB}
  ];
  let added=0,removed=0;
  const maxLen=Math.max(linesA.length,linesB.length);
  const limit=Math.min(maxLen,250);
  for(let idx=0;idx<limit;idx++){
    const a=linesA[idx],b=linesB[idx];
    if(a===b){
      if(a!==undefined)out.push({t:"ctx",s:" "+a});
    }else{
      if(a!==undefined){out.push({t:"del",s:"-"+a});removed++}
      if(b!==undefined){out.push({t:"add",s:"+"+b});added++}
    }
  }
  if(maxLen>limit)out.push({t:"hdr",s:"... diff truncated ..."});
  return {lines:out,added,removed};
}

(function initDiffs(){
  const body=$("diff-body");
  const roundDiffs=(D&&D.round_diffs)||[];
  const artifacts=(D&&D.artifacts)||{};
  const names=Object.keys(artifacts);
  if(!roundDiffs.length&&names.length<2){
    body.appendChild(el("div","empty","No round diffs available for this run. Save two or more versions of an artifact (such as build_prompt_1 and build_prompt_2) to compare changes here."));
    return;
  }
  const controls=el("div","diff-controls");
  const output=el("div","");
  if(roundDiffs.length){
    const sel=el("select","");
    sel.setAttribute("aria-label","Round diff");
    roundDiffs.forEach((d,idx)=>{
      const opt=el("option","",d.label+" (+"+d.added+" / -"+d.removed+")");
      opt.value=String(idx);
      sel.appendChild(opt);
    });
    const showSelected=()=>{
      const d=roundDiffs[+sel.value];
      renderDiffLines(output,d.lines,d.from_name+" -> "+d.to_name+"  +"+d.added+" / -"+d.removed);
    };
    sel.onchange=showSelected;
    controls.appendChild(sel);
    showSelected();
  }
  if(names.length>=2){
    const pair=el("div","diff-pair");
    const selA=el("select",""),selB=el("select","");
    selA.setAttribute("aria-label","First artifact");
    selB.setAttribute("aria-label","Second artifact");
    names.forEach((n,idx)=>{
      const oa=el("option","",n);oa.value=n;selA.appendChild(oa);
      const ob=el("option","",n);ob.value=n;if(idx===1)ob.selected=true;selB.appendChild(ob);
    });
    const cmp=el("button","","Compare");
    cmp.type="button";
    cmp.onclick=()=>{
      const a=selA.value,b=selB.value;
      const res=computeSimpleDiff(a,artifacts[a]||[],b,artifacts[b]||[]);
      renderDiffLines(output,res.lines,a+" -> "+b+"  +"+res.added+" / -"+res.removed);
    };
    pair.appendChild(selA);
    pair.appendChild(selB);
    pair.appendChild(cmp);
    controls.appendChild(pair);
    if(!roundDiffs.length){
      const a=selA.value,b=selB.value;
      const res=computeSimpleDiff(a,artifacts[a]||[],b,artifacts[b]||[]);
      renderDiffLines(output,res.lines,a+" -> "+b+"  +"+res.added+" / -"+res.removed);
    }
  }
  body.appendChild(controls);
  body.appendChild(output);
})();

function selectTab(which){
  const stepsActive=which==="steps";
  $("tab-steps").classList.toggle("active",stepsActive);
  $("tab-steps").setAttribute("aria-selected",String(stepsActive));
  $("panel-steps").classList.toggle("active",stepsActive);
  $("tab-diff").classList.toggle("active",!stepsActive);
  $("tab-diff").setAttribute("aria-selected",String(!stepsActive));
  $("panel-diff").classList.toggle("active",!stepsActive);
}
$("tab-steps").onclick=()=>selectTab("steps");
$("tab-diff").onclick=()=>selectTab("diff");

$("img").onerror=()=>{
  $("img").style.display="none";
  $("img-err").style.display="block";
};
$("img").onload=()=>{
  $("img").style.display="block";
  $("img-err").style.display="none";
};

function show(n){
  if(!F.length)return;
  i=Math.max(0,Math.min(F.length-1,n));
  const f=F[i];
  $("img").src=f.img;
  $("where").textContent=f.where==="browser"?"browser":"screen";
  $("cap").textContent=f.caption;
  const meta=$("meta-row");
  meta.textContent="";
  if(f.tool)meta.appendChild(el("span","pill",f.tool));
  if(f.status)meta.appendChild(el("span","pill status-"+f.status,f.status));
  if(f.round!==null&&f.round!==undefined)meta.appendChild(el("span","pill","round "+f.round));
  if(f.step!==null&&f.step!==undefined)meta.appendChild(el("span","pill","step "+f.step));
  if(f.ts)meta.appendChild(el("span","",f.ts));
  const dur=fmtDuration(f.duration_ms);
  if(dur)meta.appendChild(el("span","",dur));
  seek.value=i;
  $("pos").textContent=(i+1)+" / "+F.length+"  +"+f.t+"s";
  $("prev").disabled=i<=0;
  $("next").disabled=i>=F.length-1;
  stepButtons.forEach((b,idx)=>b.classList.toggle("active",idx===i));
  if(stepButtons[i]&&stepButtons[i].scrollIntoView){
    stepButtons[i].scrollIntoView({block:"nearest"});
  }
}

function stop(){clearInterval(timer);timer=null;$("play").textContent="Play"}
function play(){
  if(!F.length)return;
  if(i>=F.length-1)show(0);
  $("play").textContent="Pause";
  timer=setInterval(()=>{if(i>=F.length-1){stop();return}show(i+1)},+$("speed").value);
}
function toggle(){timer?stop():play()}

$("play").onclick=toggle;
$("prev").onclick=()=>{stop();show(i-1)};
$("next").onclick=()=>{stop();show(i+1)};
seek.oninput=()=>{stop();show(+seek.value)};
$("speed").onchange=()=>{if(timer){stop();play()}};

addEventListener("keydown",e=>{
  const tag=(e.target&&e.target.tagName)||"";
  if(tag==="INPUT"||tag==="SELECT"||tag==="TEXTAREA")return;
  if(e.key===" "){e.preventDefault();toggle()}
  else if(e.key==="ArrowRight"||e.key==="j"||e.key==="J"){e.preventDefault();stop();show(i+1)}
  else if(e.key==="ArrowLeft"||e.key==="k"||e.key==="K"){e.preventDefault();stop();show(i-1)}
});

show(0);
</script></body></html>
"""
