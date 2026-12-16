# Morning checklist

Short handover list for the owner, in plain order.

1. **Rotate the API key pasted into chat overnight.**  
   Generate a fresh key in your model provider console, revoke the old one, and store the new key only in your environment or the local dashboard Settings. (The key was never written into any repository file, log, commit, report, or PR comment.)

2. **Turn on GitHub's Dependency graph.**  
   Open **Settings → Security → Advanced Security → Dependency graph** and enable it. That clears the only red GitHub Actions check (`Dependency review`) on PR #38.

3. **Open the Vercel preview on your phone.**  
   Check the landing page, navigation menu, docs pages (`/docs/`, `/docs/getting-started/`), and `/app.html?demo=1` on a real phone screen. Confirm the hero looks right and nothing scrolls sideways or overlaps.

4. **Fill the owner placeholders.**  
   - `site/terms.md`: `[Company name]`, `[jurisdiction]`, `[contact email]`
   - `site/privacy.md`: waitlist webhook service name (`"Placeholder: to be filled in at launch"`)
   - `SUBMISSION.md`: `[FILL: VIDEO_SRC]`, `[FILL: HACKATHON_NAME]`, `[FILL: TEAM]` (or remove the hackathon section)
   - `site/pricing.md`: leave prices empty until you have tested pricing with real users
   - `lighthouserc.json`: keep assertions at `warn` until you are ready to treat simulated FCP/LCP misses as errors

5. **Run the interactive desktop checks from a normal Start-menu PowerShell (`desktop=Default`, TEST accounts, inside `agent/`).**  
   *(Optional: choose `chrome`, `brave`, `edge`, `chromium`, or `auto` with `--browser <name>` / `$env:HUSH_BROWSER="brave"`, and optionally copy your local session with `--import-profile`. Keep `Ctrl+Alt+K` ready; moving the mouse to `(0, 0)` also aborts.)*
   1. `python orchestrator.py --selftest basic` — expect **8/8** passing.
   2. `python orchestrator.py --selftest model` (retry with `--model gemma-4-26b-a4b-it` if the default hits HTTP 503).
   3. `python orchestrator.py --selftest browser` *(or `chrome`)*
   4. `python orchestrator.py --login` *(or `--import-profile` first)* — ensure you are signed in with dedicated **test** accounts (manual 2FA/CAPTCHA if needed).
   5. `python orchestrator.py --selftest claude` and `python orchestrator.py --selftest gemini`
   6. `python orchestrator.py --calibrate`
   7. `python orchestrator.py --selftest antigravity`
   8. `python orchestrator.py --selftest killtest`, then `python orchestrator.py --selftest killtest gate`
   9. **One supervised full desktop build** on a small idea. During it, test `Ctrl+Alt+K` (exit **3**), mouse to `(0, 0)` (exit **2**), and the usage-limit wait.
   *(Exit codes: `0` finished, `1` error, `2` failsafe, `3` killed, `4` max steps, `5` model/human timeout, `6` non-interactive desktop, `7` killtest timeout, `8` stuck.)*

6. **Decide hosting, waitlist webhook, trademark, and legal review.**  
   - Choose Vercel (security headers + `/api/waitlist`) or GitHub Pages (static only) and set `SITE_URL`.
   - Configure `WAITLIST_WEBHOOK_URL` if you want the early-access form live.
   - Check trademark availability for **Hush** and have a lawyer review `site/terms.md` and `site/privacy.md` before removing `draft: true`.

7. **Optional deferred items from overnight.**  
   - Run `docker compose up --build` on a Docker host and compile/install/uninstall `packaging/hush.iss` with Inno Setup on Windows.
   - Re-run `--engine api` once Gemini API quota/demand clears (the overnight run hit repeated HTTP 429/503s after 2/10 runs, though run 1's generated CLI todo app still passed `7/7` pytest tests).
   - Finish N5 extra unit tests for `ui_locator.py`, `process_tracker.py`, `antigravity_driver.py`, `browser_driver.py` and N6 remaining phone `<44px` secondary/footer link targets.
   - Fix the minor N4 hardening items noted in `docs/VERIFICATION_REPORT.md` §8 (`npm_` 20-char regex, explicit `\x00` & `"CON .txt"`, `npm --script-shell`/`pip download`/`wheel`, `api_engine` NFKC, `401` skipping fallback).

8. **Merge PR #38 and tag `v0.9.0` only when you are satisfied.**  
   Do not publish a release until steps 1–6 are done.
