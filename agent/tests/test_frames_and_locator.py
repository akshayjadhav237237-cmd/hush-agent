"""Tests for live frames and the coordinate-free input locator."""

import io

from PIL import Image

from core import frames
from core.ui_locator import Box, pick_input_box, yolo_available


def png(color=(10, 20, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 20), color).save(buf, format="PNG")
    return buf.getvalue()


def test_save_and_read_latest_frame(tmp_path):
    assert frames.save_frame(str(tmp_path), png(), label="sent prompt", source="browser", step=3)
    data, meta = frames.latest_frame(str(tmp_path))
    assert data.startswith(b"\x89PNG") and meta["label"] == "sent prompt" and meta["source"] == "browser"
    assert meta["step"] == 3


def test_frame_history_is_bounded(tmp_path, monkeypatch):
    monkeypatch.setattr(frames, "HISTORY_KEEP", 3)
    clock = iter(range(1000, 2000))
    monkeypatch.setattr(frames.time, "time", lambda: next(clock))
    for _ in range(8):
        frames.save_frame(str(tmp_path), png())
    kept = [f for f in (tmp_path / "frames").iterdir() if f.name.startswith("frame-")]
    assert len(kept) == 3


def test_save_frame_never_raises_and_rejects_bad_input(tmp_path):
    assert frames.save_frame(str(tmp_path), b"") is False
    assert frames.save_frame(str(tmp_path), b"x" * (frames.MAX_FRAME_BYTES + 1)) is False
    assert frames.save_frame("/proc/definitely/not/writable", png()) is False
    assert frames.latest_frame(str(tmp_path / "nothing")) is None


def test_pick_input_prefers_hinted_wide_low_box():
    boxes = [
        Box(0, 0, 1900, 40, label="menu"),  # wide but at the top
        Box(300, 900, 1500, 960, label="Ask anything"),  # the chat input
        Box(300, 600, 1500, 640, label=""),  # wide, middle
    ]
    assert pick_input_box(boxes, 1920, 1080).label == "Ask anything"


def test_pick_input_falls_back_to_lowest_wide_box_and_rejects_tiny_or_offscreen():
    low = Box(100, 800, 900, 850)
    assert pick_input_box([Box(10, 10, 30, 30), low, Box(100, 500, 900, 540)], 1920, 1080) == low
    assert pick_input_box([Box(10, 900, 50, 930)], 1920, 1080) is None  # too narrow
    assert pick_input_box([Box(100, 900, 3000, 950)], 1920, 1080) is None  # off screen
    assert pick_input_box([], 1920, 1080) is None


def test_yolo_only_when_weights_exist(tmp_path, monkeypatch):
    monkeypatch.delenv("HUSH_YOLO_WEIGHTS", raising=False)
    assert yolo_available() is False
    weights = tmp_path / "w.pt"
    weights.write_bytes(b"x")
    monkeypatch.setenv("HUSH_YOLO_WEIGHTS", str(weights))
    assert yolo_available() is True


def test_chrome_sandbox_is_only_disabled_on_explicit_request(monkeypatch, tmp_path):
    """The browser sandbox must stay on by default; only the opt-in variable (or root) turns it off."""
    import os

    import core.browser_driver as bd

    seen = {}

    class Boom(Exception):
        pass

    def fake_popen(cmd, **kw):
        seen["cmd"] = cmd
        raise Boom

    monkeypatch.setattr(bd, "find_chrome_binary", lambda: "/usr/bin/chrome")
    monkeypatch.setattr(bd.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(os, "geteuid", lambda: 1000, raising=False)
    for flag, expected in (("", False), ("1", True)):
        monkeypatch.setenv("HUSH_CHROME_NO_SANDBOX", flag)
        d = bd.BrowserDriver(profile_dir=str(tmp_path / "p"), port=1, background=True)
        try:
            d.ensure_browser()
        except Boom:
            pass
        assert ("--no-sandbox" in seen["cmd"]) is expected
        assert "--headless=new" in seen["cmd"]
