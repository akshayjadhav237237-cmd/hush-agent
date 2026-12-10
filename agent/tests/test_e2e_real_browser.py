"""Dress rehearsal: the whole real workflow through a REAL hidden browser, with fake chat pages.

Real here: headless Chromium over CDP, the browser driver, the tool registry, the agent loop,
artifacts, the progress guard, live frames and the run report.
Faked: the Claude and Gemini websites (a local page that "answers"), the model (scripted tool
calls) and Antigravity (writes a file when sent a prompt).

Skipped when Chromium or Playwright is missing.
"""

import http.server
import os
import socket
import threading
from unittest.mock import MagicMock

import pytest

pytest.importorskip("playwright")
from google.genai import types  # noqa: E402

CANDIDATES = [
    os.getenv("HUSH_CHROME_PATH", ""),
    "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome",
]
CHROME = next((c for c in CANDIDATES if c and os.path.exists(c)), None)
pytestmark = pytest.mark.skipif(CHROME is None, reason="no Chromium/Chrome binary available")

PAGE = b"""<!doctype html><html><body>
<div id="reply" class="font-claude-message" data-is-streaming="false">Welcome</div>
<div role="textbox" contenteditable="true" aria-label="Write your prompt to Claude" id="box"></div>
<button aria-label="Send message" id="send">Send</button>
<button aria-label="Stop response" id="stop" style="display:none">Stop</button>
<script>
function answer(t) {
  if (t.includes('PROJECT STATE')) return 'DONE';
  if (t.includes('Write build prompt 1')) return 'Create index.html containing a to-do list.';
  if (t.includes('Write a research prompt')) return 'Investigate the features of simple to-do apps.';
  if (t.includes('Investigate')) return 'Research report: to-do apps need add, complete and delete.';
  return 'Okay.';
}
const reply = document.getElementById('reply'), box = document.getElementById('box');
document.getElementById('send').onclick = () => {
  const text = box.innerText.trim(); box.innerText = '';
  document.getElementById('stop').style.display = 'inline';
  reply.innerText = ''; const words = answer(text).split(' '); let i = 0;
  const t = setInterval(() => { reply.innerText += (i ? ' ' : '') + words[i++];
    if (i >= words.length) { clearInterval(t); document.getElementById('stop').style.display = 'none'; } }, 120);
};
</script></body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *args):
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeAntigravity:
    """Stands in for the IDE: writes a file when it receives a build prompt."""

    def __init__(self, project_dir):
        self.project_dir, self.prompts = project_dir, []

    def open_workspace(self, folder):
        return f"opened {folder}"

    def submit_prompt(self, prompt):
        self.prompts.append(prompt)
        with open(os.path.join(self.project_dir, "index.html"), "w", encoding="utf-8") as f:
            f.write("<h1>To-do</h1><ul id='list'></ul>")
        return "submitted"

    def wait_completion(self, folder, stable_seconds=10, timeout_seconds=600):
        return True


def call(name, **args):
    return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)])


def test_whole_workflow_with_real_hidden_browser(tmp_path, monkeypatch):
    import core.artifacts as artifacts
    import core.browser_driver as bd
    from core.checkpoint import RunState
    from core.constants import EXIT_OK
    from core.loop import run_loop
    from core.loopbreaker import LoopBreaker
    from core.run_report import write_report
    from core.tool_registry import build_registry
    from core.types import RunContext

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setenv("HUSH_CHROME_PATH", CHROME)
    monkeypatch.setenv("HUSH_CHROME_NO_SANDBOX", "1")
    monkeypatch.setenv("HUSH_CHROME_START_TIMEOUT", "90")

    run_dir, project = tmp_path / "run", tmp_path / "project"
    run_dir.mkdir()
    project.mkdir()
    selectors = {
        "url": "",
        "login_indicators": ["input[type='password']"],
        "prompt_box": ["[role='textbox'][aria-label*='Claude' i]"],
        "send_button": ["button[aria-label*='Send' i]"],
        "stop_control": ["button[aria-label*='Stop' i]"],
        "reply_text": [".font-claude-message"],
    }
    browser = bd.BrowserDriver(
        profile_dir=str(tmp_path / "profile"),
        port=free_port(),
        background=True,
        frame_dir=str(run_dir),
        enforce_escalation=False,
    )
    browser.selectors = {
        "claude": {**selectors, "url": base + "/claude"},
        "gemini": {**selectors, "url": base + "/gemini"},
    }

    kill = MagicMock()
    kill.is_set.return_value = False
    notifier = MagicMock()
    notifier.ask_human.return_value = "ok"
    ctx = RunContext(
        run_id="20261211-060606",
        run_dir=str(run_dir),
        project_dir=str(project),
        mode="real",
        audit=MagicMock(),
        kill=kill,
        breaker=LoopBreaker(),
        notifier=notifier,
        switcher=None,
        state=RunState(run_id="20261211-060606", idea="a to-do app"),
        max_steps=60,
    )
    ctx.browser = browser
    ctx.antigravity = FakeAntigravity(str(project))
    artifacts.save_artifact(str(run_dir), "claude_bootstrap", "Write a research prompt for: a to-do app")

    class Desktop:
        def funcs(self):
            return {}

        def screenshot_png(self):
            return b""

    script = [
        call("browser_send_artifact", app="claude", artifact_name="claude_bootstrap"),
        call("browser_wait_done", app="claude", timeout_seconds=60),
        call("browser_get_reply", app="claude", artifact_name="research_prompt"),
        call("browser_send_artifact", app="gemini", artifact_name="research_prompt"),
        call("browser_wait_done", app="gemini", timeout_seconds=60),
        call("browser_get_reply", app="gemini", artifact_name="research_report"),
        call("browser_send_artifact", app="claude", artifact_name="research_report", preface="Write build prompt 1."),
        call("browser_wait_done", app="claude", timeout_seconds=60),
        call("browser_get_reply", app="claude", artifact_name="build_prompt_1"),
        call("antigravity_open_workspace"),
        call("antigravity_send_artifact", artifact_name="build_prompt_1"),
        call("antigravity_wait_done"),
        call("snapshot_project", round=1),
        call("browser_send_artifact", app="claude", artifact_name="build_report_1", preface="Round 1 done."),
        call("browser_wait_done", app="claude", timeout_seconds=60),
        call("browser_get_reply", app="claude", artifact_name="build_prompt_2"),
        call("finish", summary="To-do app built."),
    ]

    class Model:
        def __init__(self):
            self.turns = list(script)

        def generate(self, contents):
            return self.turns.pop(0)

    try:
        registry = build_registry(ctx, Desktop())
        code = run_loop(ctx, Desktop(), registry, Model(), "start", start_step=0)
    finally:
        browser.close(reason="test_done")
        srv.shutdown()

    assert code == EXIT_OK
    load = lambda n: artifacts.load_artifact(str(run_dir), n)  # noqa: E731
    assert "Investigate" in load("research_prompt")  # Claude's reply to the bootstrap
    assert "to-do apps need" in load("research_report")  # Gemini's reply
    assert "index.html" in load("build_prompt_1")  # Claude's build prompt
    assert load("build_prompt_2").strip() == "DONE"  # Claude saw the project snapshot and said done
    assert (project / "index.html").exists() and "index.html" in ctx.antigravity.prompts[0]
    assert os.path.isfile(run_dir / "frames" / "latest.png")  # live view had something to show
    report = write_report(str(run_dir), code, idea="a to-do app")
    assert report and "**Outcome:** Finished" in open(report, encoding="utf-8").read()
