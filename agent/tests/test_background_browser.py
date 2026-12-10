"""Real headless-browser test: Hush drives a (fake) chat page in background mode via Playwright.

Skipped automatically when Chromium or Playwright is not available. It proves the parts that unit
tests with fakes cannot: Chrome starts without a window, Playwright connects over CDP, text is typed
and sent, the driver waits for the reply to finish streaming, reads it back, and the live-view frame
is written.
"""

import http.server
import os
import socket
import threading

import pytest

pytest.importorskip("playwright")

CANDIDATES = [
    os.getenv("HUSH_CHROME_PATH", ""),
    "/opt/pw-browsers/chromium-1243/chrome-linux64/chrome",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome",
]
CHROME = next((c for c in CANDIDATES if c and os.path.exists(c)), None)
pytestmark = pytest.mark.skipif(CHROME is None, reason="no Chromium/Chrome binary available")

PAGE = b"""<!doctype html><html><body>
<div id="reply" class="font-claude-message" data-is-streaming="false">Previous answer</div>
<div role="textbox" contenteditable="true" aria-label="Write your prompt to Claude" id="box"></div>
<button aria-label="Send message" id="send">Send</button>
<button aria-label="Stop response" id="stop" style="display:none">Stop</button>
<script>
const reply = document.getElementById('reply'), box = document.getElementById('box');
document.getElementById('send').onclick = () => {
  const text = box.innerText.trim(); box.innerText = '';
  document.getElementById('stop').style.display = 'inline';
  reply.innerText = ''; let i = 0; const words = ('Echo: ' + text + ' done').split(' ');
  const t = setInterval(() => { reply.innerText += (i ? ' ' : '') + words[i++];
    if (i >= words.length) { clearInterval(t); document.getElementById('stop').style.display = 'none'; } }, 250);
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


@pytest.fixture()
def chat_server():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


def test_background_browser_full_chat_roundtrip(tmp_path, monkeypatch, chat_server):
    import core.browser_driver as bd
    from core.frames import latest_frame

    monkeypatch.setenv("HUSH_CHROME_PATH", CHROME)
    # GitHub runners block unprivileged user namespaces, so Chrome cannot sandbox itself there.
    monkeypatch.setenv("HUSH_CHROME_NO_SANDBOX", "1")
    monkeypatch.setenv("HUSH_CHROME_START_TIMEOUT", "90")  # shared CI machines start Chrome slowly
    driver = bd.BrowserDriver(
        profile_dir=str(tmp_path / "profile"),
        port=free_port(),
        background=True,
        frame_dir=str(tmp_path),
        enforce_escalation=False,
    )
    driver.selectors = {
        "claude": {
            "url": chat_server,
            "login_indicators": ["input[type='password']"],
            "prompt_box": ["[role='textbox'][aria-label*='Claude' i]"],
            "send_button": ["button[aria-label*='Send' i]"],
            "stop_control": ["button[aria-label*='Stop' i]"],
            "reply_text": [".font-claude-message"],
        }
    }
    try:
        assert "submitted" in driver.send_prompt("claude", "hello hush")
        assert driver.wait_done("claude", timeout_seconds=40, stable_seconds=2) is True
        summary, _ = driver.get_reply("claude", str(tmp_path), "research_prompt")
        text = (tmp_path / "artifacts" / "research_prompt.txt").read_text()
        assert "Echo: hello hush done" in text and "Previous answer" not in text
        assert "Retrieved" in summary
        frame = latest_frame(str(tmp_path))
        assert frame is not None and frame[0].startswith(b"\x89PNG") and frame[1]["source"] == "browser"
        assert driver._proc is not None and any("--headless=new" in str(a) for a in driver._proc.args)
    finally:
        driver.close(reason="test_done")
