# Real run on Windows: step by step

Hush drives Claude and Gemini through a dedicated Chrome window (Playwright over CDP) and Antigravity through
the desktop. Test one piece at a time with `--selftest`, then do a full run.

## 0. One-time setup
1. Windows 10/11, Python 3.10+, Google Chrome, Antigravity, and Node (only for the web UI).
2. `cd agent` then `pip install -r requirements.txt`, and `python -m playwright install chromium` is **not** needed
   (Hush uses your installed Chrome).
3. `uv tool install graphifyy` (code memory).
4. Get a Gemini API key at https://aistudio.google.com and set it:
   ```
   set GEMINI_API_KEY=your_key
   ```
5. Optional but recommended: set Windows display scaling to **100%** (Settings, System, Display). Hush handles
   other scales, but 100% removes a whole class of click-position problems.

## 1. Self-test, one stage at a time
Run these in order from the `agent` folder. Each prints PASS/FAIL with a hint and saves
`verification/selftest_*.json`. Send me any FAIL lines.

| Command | Checks |
|---|---|
| `python orchestrator.py --selftest basic` | display scaling, clipboard, screenshot, Chrome / Antigravity / Graphify installed, API key |
| `python orchestrator.py --selftest model` | model replies, supports tool calls, understands images |
| `python orchestrator.py --selftest chrome` | dedicated Chrome starts and Playwright connects |
| `python orchestrator.py --selftest claude` | you log in once, Hush sends a prompt and reads the reply |
| `python orchestrator.py --selftest gemini` | same for Gemini |
| `python orchestrator.py --calibrate` | records where Antigravity's chat box is |
| `python orchestrator.py --selftest antigravity` | opens a scratch folder, sends a prompt, a file appears |

First time for `claude` and `gemini`: a Chrome window opens. Log in there yourself (2FA, CAPTCHA included). The
login is kept in `%LOCALAPPDATA%\Hush\chrome-profile`.

If chat selectors are stale (claude.ai and gemini change their pages): `python orchestrator.py --doctor-ui`
lists each selector as VALID / IN_DOM / STALE. Fix them in `agent/config/selectors.json`.

## 2. Full run
```
python orchestrator.py --doctor
python orchestrator.py "A single-page to-do app with local storage"
```
Or start it from the control panel with Demo mode switched **off**. Keep your hands off the mouse and keyboard
while it works. Emergency stop: **Ctrl+Alt+K**, or move the mouse to the top-left corner.

What happens, in order: Claude writes a research prompt, Gemini Deep Research investigates, Claude writes build
prompt 1, Antigravity builds in `agent/workspace/project`, Hush snapshots the project (file tree plus Graphify
report) and asks Claude for the next prompt or `DONE`, up to the build-round limit (default 3).

## 3. If something goes wrong
- Run folder: `agent/runs/<id>/` has `audit.jsonl`, `checkpoint.json` and `artifacts/` (the prompts and reports).
- Resume: `python orchestrator.py --resume latest`.
- Antigravity asks for a permission: approve edits inside the project; anything else, Hush will ask you.
- Gemini Deep Research reply not captured: Hush falls back to clicking the copy button and reading the clipboard.
