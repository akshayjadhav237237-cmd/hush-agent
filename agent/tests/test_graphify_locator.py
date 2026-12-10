"""Graphify must be found in uv's tool folder even when PATH does not include it."""

import core.graphify_locator as gl


def test_found_on_path(monkeypatch):
    monkeypatch.setattr(gl.shutil, "which", lambda n: "/usr/bin/graphify" if n == "graphify" else None)
    assert gl.find_graphify() == "/usr/bin/graphify"


def test_found_in_uv_bin_dir_when_not_on_path(monkeypatch, tmp_path):
    exe = tmp_path / "graphify"
    exe.write_text("x")
    monkeypatch.setattr(gl.shutil, "which", lambda n: None)
    monkeypatch.setattr(gl, "_candidate_dirs", lambda: [str(tmp_path / "nope"), str(tmp_path)])
    assert gl.find_graphify() == str(exe)


def test_alternate_command_name_and_missing(monkeypatch, tmp_path):
    (tmp_path / "graphifyy").write_text("x")
    monkeypatch.setattr(gl.shutil, "which", lambda n: None)
    monkeypatch.setattr(gl, "_candidate_dirs", lambda: [str(tmp_path)])
    assert gl.find_graphify() == str(tmp_path / "graphifyy")
    monkeypatch.setattr(gl, "_candidate_dirs", lambda: [str(tmp_path / "empty")])
    assert gl.find_graphify() is None


def test_candidate_dirs_include_uv_reported_bin(monkeypatch):
    class R:
        stdout = "/custom/uv/bin\n"

    monkeypatch.setattr(gl.shutil, "which", lambda n: "/usr/bin/uv" if n == "uv" else None)
    monkeypatch.setattr(gl.subprocess, "run", lambda *a, **k: R())
    assert gl._candidate_dirs()[0] == "/custom/uv/bin"
