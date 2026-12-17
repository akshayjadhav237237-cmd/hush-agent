"""Run replay: recording screenshots, building replay.html, the CLI flag and the server route."""

from __future__ import annotations

import datetime
import io
import json
import os
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from core import frames, replay


def png(color: tuple[int, int, int], size: tuple[int, int] = (1600, 900)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, format="PNG")
    return out.getvalue()


def test_record_frame_shrinks_to_a_small_jpeg_and_indexes_it(tmp_path: Path) -> None:
    run = str(tmp_path)
    assert replay.record_frame(run, png((200, 30, 30)), label="desktop screenshot", step=3, now=1000.0)
    items = replay._read_index(str(tmp_path / "replay"))
    assert len(items) == 1 and items[0]["step"] == 3
    with Image.open(tmp_path / "replay" / items[0]["file"]) as img:
        assert img.format == "JPEG" and img.width == replay.WIDTH and img.height == 405


def test_identical_and_too_frequent_frames_are_skipped(tmp_path: Path) -> None:
    run = str(tmp_path)
    assert replay.record_frame(run, png((1, 2, 3)), now=1000.0)
    assert not replay.record_frame(run, png((1, 2, 3)), now=1010.0)  # same picture
    assert not replay.record_frame(run, png((9, 9, 9)), now=1000.3)  # too soon
    assert replay.record_frame(run, png((9, 9, 9)), now=1002.0)


def test_recording_can_be_turned_off(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setenv("HUSH_REPLAY", "0")
    assert not replay.record_frame(str(tmp_path), png((1, 1, 1)), now=1.0)
    assert not (tmp_path / "replay").exists()


def test_bad_image_data_never_raises(tmp_path: Path) -> None:
    assert replay.record_frame(str(tmp_path), b"not an image", now=1.0) is False


def test_saving_a_live_frame_also_records_the_replay(tmp_path: Path) -> None:
    assert frames.save_frame(str(tmp_path), png((5, 5, 5)), label="x", source="browser", step=1)
    assert len(replay._read_index(str(tmp_path / "replay"))) == 1


def test_old_frames_are_thinned_not_the_newest(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(replay, "MAX_FRAMES", 6)
    run = str(tmp_path)
    for n in range(20):
        replay.record_frame(run, png((n * 10, 0, 0), (64, 36)), label=f"f{n}", now=1000.0 + n * 2)
    items = replay._read_index(str(tmp_path / "replay"))
    assert len(items) <= 6
    assert items[0]["label"] == "f0" and items[-1]["label"] == "f19"
    on_disk = {p.name for p in (tmp_path / "replay").glob("*.jpg")}
    assert on_disk == {i["file"] for i in items}


def _audit(run: Path, lines: list[tuple[float, str, dict[str, Any]]]) -> None:
    with open(run / "audit.jsonl", "w", encoding="utf-8") as f:
        for when, event, fields in lines:
            ts = datetime.datetime.fromtimestamp(when, datetime.timezone.utc).isoformat()
            f.write(json.dumps({"ts": ts, "event": event, "fields": fields}) + "\n")


def test_build_replay_makes_a_self_contained_page_with_safe_captions(tmp_path: Path) -> None:
    run = str(tmp_path)
    replay.record_frame(run, png((10, 10, 10)), source="desktop", now=1000.0)
    replay.record_frame(run, png((20, 20, 20)), source="browser", now=1005.0)
    _audit(
        tmp_path,
        [
            (1001.0, "tool_call", {"tool": "click", "args": {"x": 1, "y": 2}}),
            (1004.0, "tool_call", {"tool": "type_text", "args": {"text": "my-secret-password"}}),
        ],
    )
    path = replay.build_replay(run)
    assert path and path.endswith("replay.html")
    page = Path(path).read_text(encoding="utf-8")
    assert "data:image/jpeg;base64," in page and "Starting" in page
    assert "my-secret-password" not in page
    assert "http://" not in page and "https://" not in page  # nothing is loaded from the web
    data = json.loads(page.split("const F=")[1].split(";let i=0")[0])
    assert [f["where"] for f in data] == ["screen", "browser"]
    assert data[0]["caption"] == "Starting"
    assert data[1]["caption"] != "Starting"


def test_build_replay_returns_none_when_nothing_was_recorded(tmp_path: Path) -> None:
    assert replay.build_replay(str(tmp_path)) is None


def test_html_in_a_caption_cannot_break_out_of_the_page(tmp_path: Path) -> None:
    run = str(tmp_path)
    replay.record_frame(run, png((1, 1, 1)), now=1000.0)
    _audit(tmp_path, [(1000.0, "tool_call", {"tool": "focus_window", "args": {"title_contains": "</script><b>x"}})])
    page = Path(replay.build_replay(run) or "").read_text(encoding="utf-8")
    assert "</script><b>" not in page.split("<script>")[1]


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: Any) -> Any:
    from fastapi.testclient import TestClient

    import core.pipeline as pipeline
    import server.runner as runner
    from server.app import app

    monkeypatch.setattr(pipeline, "PIPELINE_PATH", str(tmp_path / "pipeline.json"))
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    return TestClient(app, base_url="http://localhost")


def test_server_serves_the_replay_with_a_strict_policy(client: Any, tmp_path: Path) -> None:
    run = tmp_path / "runs" / "20260101-000000"
    run.mkdir(parents=True)
    (run / "audit.jsonl").write_text("")
    replay.record_frame(str(run), png((3, 3, 3)), now=1000.0)
    response = client.get("/api/runs/20260101-000000/replay")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert os.path.isfile(run / "replay.html")


def test_server_replay_is_404_when_nothing_was_recorded(client: Any, tmp_path: Path) -> None:
    run = tmp_path / "runs" / "20260101-000001"
    run.mkdir(parents=True)
    assert client.get("/api/runs/20260101-000001/replay").status_code == 404
