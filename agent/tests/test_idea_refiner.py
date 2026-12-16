"""Idea refiner and its endpoint."""

import pytest

from core import idea_refiner as ir


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    import core.pipeline as pipeline
    import server.runner as runner
    from server.app import app

    monkeypatch.setattr(pipeline, "PIPELINE_PATH", str(tmp_path / "pipeline.json"))
    monkeypatch.setattr(runner, "SETTINGS_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(runner, "RUNS_DIR", str(tmp_path / "runs"))
    return TestClient(app, base_url="http://localhost")


class Resp:
    def __init__(self, text):
        self.text = text


class Client:
    def __init__(self, text="  A tidy to-do app\nwith filters. "):
        self.text, self.seen = text, []

        class Models:
            def generate_content(inner, **kw):  # noqa: N805
                self.seen.append(kw)
                return Resp(self.text)

        self.models = Models()


def test_refine_cleans_whitespace_and_sends_the_rules():
    c = Client()
    assert ir.refine_idea("todo   app", "k", "m", client=c) == "A tidy to-do app with filters."
    sent = c.seen[0]
    assert (
        sent["model"] == "m"
        and "Rough idea: todo app" in sent["contents"]
        and "Output only the brief" in sent["contents"]
    )


def test_refine_rejects_empty_and_empty_answers_and_caps_length():
    with pytest.raises(ValueError):
        ir.refine_idea("   ", "k", "m", client=Client())
    with pytest.raises(RuntimeError):
        ir.refine_idea("x", "k", "m", client=Client(text=""))
    assert len(ir.refine_idea("x", "k", "m", client=Client(text="w " * 5000))) <= ir.MAX_BRIEF_CHARS


def test_endpoint_needs_key_validates_and_hides_secrets(client, monkeypatch):
    import server.app as app_mod

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app_mod.manager.secrets.pop("GEMINI_API_KEY", None)
    assert client.post("/api/ideas/refine", json={"idea": "a todo app"}).status_code == 409
    app_mod.manager.secrets["GEMINI_API_KEY"] = "AIza" + "E" * 35
    try:
        monkeypatch.setattr(ir, "make_client", lambda key: Client(text="A to-do app. Key AIza" + "E" * 35))
        ok = client.post("/api/ideas/refine", json={"idea": "a todo app"})
        assert ok.status_code == 200 and "AIza" + "E" * 35 not in ok.text
        assert client.post("/api/ideas/refine", json={"idea": ""}).status_code == 422
        assert client.post("/api/ideas/refine", json={"idea": "x" * 5000}).status_code == 422

        def boom(key):
            raise RuntimeError("503 overloaded AIza" + "E" * 35)

        monkeypatch.setattr(ir, "make_client", boom)
        bad = client.post("/api/ideas/refine", json={"idea": "a todo app"})
        assert bad.status_code == 502 and "AIza" + "E" * 35 not in bad.text
    finally:
        app_mod.manager.secrets.pop("GEMINI_API_KEY", None)
