# Hush Copyright and Intellectual Property Write-Up (Draft)

> **Notice:** This document is a draft prepared for academic/CEP submission and owner review. It is not legal advice. Every field marked `[OWNER: ...]` must be reviewed and filled in by the project owner before submission.

## 1. Work Identification

| Field | Value |
| --- | --- |
| Project name | Hush (`hush-agent`) |
| Agent version | `0.9.0` (`agent/core/version.py`) |
| Web/dashboard package version | `0.1.0` (`package.json`, `private: true`) |
| Repository URL | `https://github.com/akshayjadhav237237-cmd/hush-agent` |
| Software license | Apache License, Version 2.0 (`LICENSE`) |
| Primary author / maintainer | Akshay Jadhav (`[OWNER: Confirm legal full name and contact email]`) |
| Affiliation / institution | `[OWNER: Department, college/university, or organization name]` |
| Year of first publication | `[OWNER: Confirm copyright year(s), e.g., 2026]` |
| CEP submission / faculty guide | `[OWNER: Course code, submission date, guide/reviewer name]` |

## 2. Authorship and Original Code

The original source code in this repository is licensed under the **Apache License 2.0** (full text in `LICENSE`). Based on the repository git history (`git shortlog -sn --all`), commits are attributed to:

- `Akshay Jadhav` (108 commits) — primary human author and maintainer.
- `Claude` (52 commits) — AI-assisted coding commits made during development.
- `Hush Test Agent` (21 commits) — automated test/tooling commits.

`[OWNER: Confirm whether any other human contributors, teammates, or mentors hold copyright claims in any portion of the codebase or documentation, and add their names here if applicable.]`

### AI-Assisted Development Disclosure
Some commits in the repository history were authored with AI coding assistance (see commit attribution above). Under current copyright law in several jurisdictions, purely AI-generated text or code may not receive copyright protection on its own, while human selection, arrangement, architecture, and original edits may. `[OWNER: Verify your institution's policy on disclosing AI-assisted development and update this paragraph accordingly.]`

### Original Components Covered
Original modules written for Hush include:
- Orchestration CLI, pipeline runner, and dual engines (`agent/orchestrator.py`, `agent/core/`)
- Safety layers: command allowlist (`command_safety.py`), kill switch (`killswitch.py`), pause hotkey (`pause_hotkey.py`), loop breaker (`loopbreaker.py`), privacy shield (`privacy_shield.py`), usage meter (`usage_meter.py`), and hash-chained audit logger (`audit.py`)
- Win32 transparent cursor overlay and glass control bar (`overlay_app.py`, `overlay_win32.py`, `overlay_glass.py`)
- FastAPI control server and access gate (`agent/server/`)
- React/TypeScript web dashboard, replay viewer, and landing site (`src/`, `tools/`)
- Automated test suites (`agent/tests/`, 91 `test_*.py` files) and documentation (`docs/`)

## 3. Third-Party Dependencies

Hush distributes only its own source code in this repository and declares external packages via `agent/requirements*.txt` and `package.json`. Third-party packages remain the property of their respective copyright holders under their own licenses.

### Key Python Dependencies (`agent/requirements.txt` and `agent/requirements-api.txt`)

| Package | Version Pin | Role | License (verify via `pip-licenses` before filing) |
| --- | --- | --- | --- |
| `google-genai` | `2.33.0` | Official Gemini API client | Apache 2.0 |
| `openai` | `3.37.0` | Optional secondary model provider | Apache 2.0 |
| `fastapi` | `0.165.2` | Control server web framework | MIT |
| `starlette` | `1.10.0` | ASGI toolkit | BSD 3-Clause |
| `uvicorn` | `0.55.0` | ASGI server | BSD 3-Clause |
| `httpx` | `0.28.1` | HTTP client | BSD 3-Clause |
| `requests` | `2.34.2` | HTTP client (ntfy and probes) | Apache 2.0 |
| `playwright` | `1.64.0` | Browser automation | Apache 2.0 |
| `pillow` | `13.0.0` | Screenshot hashing, resizing, and blur | MIT-CMU |
| `psutil` | `7.0.0` | Process tracking | BSD 3-Clause |
| `pyautogui` | `0.9.54` | Desktop mouse/keyboard automation | BSD 3-Clause |
| `pyperclip` | `1.11.0` | Clipboard transfer | BSD 3-Clause |
| `pygetwindow` | `0.0.9` | Window geometry and focus | BSD 3-Clause |
| `pywinauto` | `0.6.9` | Windows UI automation | BSD 3-Clause |

### Key JavaScript / Web Dependencies (`package.json`)

| Package | Version Pin | Role | License (verify before filing) |
| --- | --- | --- | --- |
| `react` / `react-dom` | `19.3.1` | UI rendering | MIT |
| `vite` | `8.3.5` | Dev server and bundler | MIT |
| `typescript` | `7.0.2` | Type checking | Apache 2.0 |
| `tailwindcss` | `4.3.3` | Utility styling | MIT |
| `lucide-react` | `1.61.0` | UI icons | ISC |
| `@radix-ui/*` | `1.2.1–1.4.1` | Accessible UI primitives | MIT |
| `motion` | `14.5.0` | UI animation | MIT |
| `@fontsource*` | `5.3.0` | Self-hosted fonts (Geist, JetBrains Mono, Instrument Serif, Inter Tight) | SIL OFL 1.1 / MIT (per font) |

`[OWNER: Before formal IP filing, run a license scanner such as pip-licenses or npm license-checker to confirm exact license strings for every transitive dependency in the locked install.]`

### External Open-Source Tool Referenced (Not Bundled)
- **Graphify** (by Graphify Labs, Apache 2.0): referenced by Hush for AST-based code mapping (`agent/core/graph_tools.py`, `agent/core/graphify_locator.py`). Graphify is a separate project and is not redistributed inside this repository.

## 4. Media Assets and Provenance

Background videos in `public/v2/media/` (`hero.mp4`, `hero.webm`, `bento.mp4`, `bento.webm`, and their WebP posters) were sourced from external CloudFront URLs documented in [../MEDIA_CREDITS.md](../MEDIA_CREDITS.md), stripped of audio, and re-encoded locally.

`[OWNER: Confirm redistribution rights for the hero and bento background video assets documented in docs/MEDIA_CREDITS.md before any commercial or institutional redistribution. Remove or replace them if license terms are unclear.]`

## 5. Trademarks and Non-Affiliation Disclaimer

The following product and company names appear in Hush documentation solely to identify compatible third-party services, APIs, or tools:

- **Claude** is a trademark of Anthropic, PBC.
- **Gemini** and **Gemma** are trademarks of Google LLC.
- **Antigravity** is referenced as the external editor tool targeted by Hush's desktop engine and belongs to its respective owner.
- **OpenAI** and **GPT-4o** are trademarks of OpenAI, L.L.C.
- **Windows** is a trademark of Microsoft Corporation.
- **Graphify** belongs to Graphify Labs.

Hush is an independent open-source project. It is **not affiliated with, sponsored by, or endorsed by** Anthropic, Google, OpenAI, Microsoft, Graphify Labs, or any other third-party vendor named in this repository.

## 6. Third-Party Terms of Service Notice

- The **API engine** (`--engine api`) interacts only with documented model provider APIs using the user's own API key.
- The **Desktop engine** (`--engine desktop`) automates web chat interfaces (Claude and Gemini) inside a separate browser profile. Automated interaction with those websites may conflict with their terms of service. Users remain responsible for reviewing provider terms before running the desktop engine.

## 7. Owner Review Checklist

- [ ] `[OWNER: Confirm legal name, email, and copyright year(s) in Section 1]`
- [ ] `[OWNER: Confirm institutional affiliation and faculty/reviewer details in Section 1]`
- [ ] `[OWNER: Verify human co-author status and AI-assistance disclosure policy in Section 2]`
- [ ] `[OWNER: Run license audit on locked Python and npm dependency trees in Section 3]`
- [ ] `[OWNER: Confirm redistribution license for hero/bento media assets in Section 4]`
- [ ] `[OWNER: Decide whether to add a root NOTICE file alongside LICENSE for Apache 2.0 attribution]`
