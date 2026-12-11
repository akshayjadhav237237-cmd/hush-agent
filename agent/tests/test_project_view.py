"""Artifacts and project views for finished runs."""

import json

import pytest

from core import project_view as pv
from core.artifacts import save_artifact


def test_artifact_list_and_text_with_validation(tmp_path):
    save_artifact(str(tmp_path), "research_prompt", "Investigate to-do apps")
    save_artifact(str(tmp_path), "build_prompt_1", "x" * 70_000)
    names = {a["name"]: a["chars"] for a in pv.artifact_list(str(tmp_path))}
    assert names == {"build_prompt_1": 70_000, "research_prompt": 22}
    assert pv.artifact_text(str(tmp_path), "research_prompt") == "Investigate to-do apps"
    assert "shortened" in pv.artifact_text(str(tmp_path), "build_prompt_1")
    for bad in ("../../etc/passwd", "evil", "research_prompt.txt", "build_prompt_0"):
        assert pv.artifact_text(str(tmp_path), bad) is None
    assert pv.artifact_text(str(tmp_path), "research_report") is None  # valid name, not saved


def test_project_summary_is_bounded_and_skips_junk(tmp_path):
    (tmp_path / "index.html").write_text("<h1>hi</h1>")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.js").write_text("1")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk.js").write_text("x")
    s = pv.project_summary(str(tmp_path))
    assert s["has_index"] and s["exists"] and {f["path"] for f in s["files"]} == {"index.html", "src/app.js"}
    for i in range(pv.MAX_FILES + 5):
        (tmp_path / f"f{i}.txt").write_text("x")
    big = pv.project_summary(str(tmp_path))
    assert len(big["files"]) == pv.MAX_FILES and big["total_files"] == pv.MAX_FILES + 7
    assert pv.project_summary(str(tmp_path / "missing"))["exists"] is False


def test_project_dir_for_modes(tmp_path, monkeypatch):
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    assert pv.project_dir_for(str(tmp_path / "run"), "demo") == str(tmp_path / "run" / "project")
    assert pv.project_dir_for(str(tmp_path / "run"), "real").endswith("project")
    monkeypatch.setenv("PROJECT_DIR", str(tmp_path / "elsewhere"))
    assert pv.project_dir_for(str(tmp_path / "run"), "demo") == str(tmp_path / "elsewhere")


def test_open_in_system_checks_before_opening(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(pv.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(pv.subprocess, "Popen", lambda args, **kw: opened.append(args))
    with pytest.raises(FileNotFoundError):
        pv.open_in_system(str(tmp_path / "nope"))
    with pytest.raises(FileNotFoundError):
        pv.open_in_system(str(tmp_path), "index")
    (tmp_path / "index.html").write_text("x")
    assert "browser" in pv.open_in_system(str(tmp_path), "index") and opened[0].startswith("file://")
    assert "folder" in pv.open_in_system(str(tmp_path))


def _make_run(tmp_path, rid="20261212-010101", mode="demo"):
    run = tmp_path / "runs" / rid
    run.mkdir(parents=True)
    (run / "audit.jsonl").write_text(json.dumps({"seq": 1, "event": "run_start", "mode": mode, "fields": {}}) + "\n")
    return run


def test_api_artifacts_and_project(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import server.runner as runner
    from server.app import app

    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.delenv("PROJECT_DIR", raising=False)
    client = TestClient(app, base_url="http://localhost")
    run = _make_run(tmp_path)
    save_artifact(str(run), "research_prompt", "key AIza" + "C" * 35)
    (run / "project").mkdir()
    (run / "project" / "index.html").write_text("<h1>x</h1>")

    rid = run.name
    assert client.get(f"/api/runs/{rid}/artifacts").json() == [{"name": "research_prompt", "chars": 43}]
    body = client.get(f"/api/runs/{rid}/artifacts/research_prompt").text
    assert "AIza" + "C" * 35 not in body  # secrets are redacted before display
    assert client.get(f"/api/runs/{rid}/artifacts/evil").status_code == 404
    assert client.get("/api/runs/abc/artifacts").status_code == 400
    proj = client.get(f"/api/runs/{rid}/project").json()
    assert proj["has_index"] and proj["files"][0]["path"] == "index.html"

    opened = []
    monkeypatch.setattr(pv, "open_in_system", lambda folder, target="folder": opened.append((folder, target)) or "ok")
    assert client.post("/api/actions/open-project", json={"run_id": rid, "target": "index"}).status_code == 200
    assert opened[0][1] == "index" and opened[0][0].endswith("project")
    assert client.post("/api/actions/open-project", json={"run_id": rid, "target": "../etc"}).status_code == 422
    assert client.post("/api/actions/open-project", json={"run_id": "nope!"}).status_code in (400, 422)


def test_zip_project_skips_junk_and_limits_size(tmp_path):
    import io
    import zipfile

    (tmp_path / "index.html").write_text("<h1>x</h1>")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.js").write_text("1")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "junk.js").write_text("x")
    names = zipfile.ZipFile(io.BytesIO(pv.zip_project(str(tmp_path)))).namelist()
    assert sorted(names) == ["index.html", "src/a.js"]
    with pytest.raises(ValueError, match="too large"):
        pv.zip_project(str(tmp_path), max_bytes=3)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="no files"):
        pv.zip_project(str(empty))
    with pytest.raises(FileNotFoundError):
        pv.zip_project(str(tmp_path / "missing"))
