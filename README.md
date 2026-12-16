<div align="center">

# 🤫 Hush

### *Builds quietly. Speaks only when it must.*

[![Agent Tests](https://github.com/akshayjadhav237237-cmd/hush-agent/actions/workflows/agent-tests.yml/badge.svg)](https://github.com/akshayjadhav237237-cmd/hush-agent/actions/workflows/agent-tests.yml)
[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python: 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://python.org)
[![TypeScript: 5+](https://img.shields.io/badge/TypeScript-5.0%2B-3178C6?logo=typescript&logoColor=white)](https://typescriptlang.org)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)](https://microsoft.com)
[![Model: Gemini 3.5 Flash-Lite + Gemma 4](https://img.shields.io/badge/Orchestrator-Gemini%203.5%20Flash--Lite%20%2B%20Gemma%204-4285F4?logo=google&logoColor=white)](https://deepmind.google/technologies/gemma/)

**An open-source agent that builds a project from a plain-language description, and speaks up only when it needs you.**  
There are two ways to run it. **API only** mode builds with the Gemini API alone, on any computer or in Docker. **Real** mode lets an orchestrator model (Gemini 3.5 Flash-Lite by default, Google Gemma 4 as fallback) drive Claude for architecture, Gemini Deep Research for investigation, and Antigravity for code generation on a Windows desktop. Safe operations run in the background; Hush pauses to alert you only when human judgment is strictly required.

[**Docs & Tutorials**](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/) • [**Pricing**](https://akshayjadhav237237-cmd.github.io/hush-agent/pricing/) • [**Security**](https://akshayjadhav237237-cmd.github.io/hush-agent/security/) • [**Roadmap**](https://akshayjadhav237237-cmd.github.io/hush-agent/roadmap/) • [**Changelog**](CHANGELOG.md) • [**Explore Live Showcase**](https://akshayjadhav237237-cmd.github.io/hush-agent/) • [**Preview Mirror (Vercel)**](https://hush-agent-alpha.vercel.app) • [**Control Panel**](https://akshayjadhav237237-cmd.github.io/hush-agent/app.html) • [**Interactive Simulator**](https://akshayjadhav237237-cmd.github.io/hush-agent/v1.html#simulator) • [**Agent Runner Guide**](agent/README.md) • [**Real Run Guide**](docs/REAL_RUN.md) • [**Troubleshooting Guide**](docs/TROUBLESHOOTING.md) • [**Architecture Diagram**](https://akshayjadhav237237-cmd.github.io/hush-agent/v1.html#architecture-diagram)

---

</div>

> [!NOTE]
> **Status: early, pre-1.0 (version 0.9).** The safety logic, control server and dashboard have automated tests. A complete real build with a live key, and a full real desktop run against Claude, Gemini and Antigravity, have **not** been independently verified yet. Read [Known limitations](#-known-limitations--truth-in-engineering) before relying on it. There are no paid plans yet; see [pricing](https://akshayjadhav237237-cmd.github.io/hush-agent/pricing/).

> [!WARNING]
> **Terms of Service Notice:** Scripting consumer chat UIs (Claude, Gemini) may conflict with their platform terms of service. Use only your own accounts and ensure compliance with all applicable policies. API only mode uses the official Gemini API instead.

### Where to go next

| I want to... | Go to |
|:---|:---|
| Try it with no desktop tools | [Getting started](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/getting-started/) (API only mode) |
| Follow a tutorial | [Build a to-do app](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/tutorial-todo-app/) |
| Run it on a server | [Self-hosting with Docker](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/self-hosting/) and [Protect your server](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/protect-your-server/) |
| Look something up | [Configuration](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/configuration/), [CLI](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/cli/), [Control server API](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/api-reference/) |
| Fix a problem | [Troubleshooting](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/troubleshooting/) and [Support](SUPPORT.md) |
| Report a vulnerability | [SECURITY.md](SECURITY.md) |
| Contribute | [CONTRIBUTING.md](CONTRIBUTING.md) |
| Understand the business and plans | [docs/BUSINESS.md](docs/BUSINESS.md), [docs/ROADMAP.md](docs/ROADMAP.md), [docs/LAUNCH_CHECKLIST.md](docs/LAUNCH_CHECKLIST.md) |

---

## 📑 Table of Contents

- [The Problem & The Hush Thesis](#-the-problem--the-hush-thesis)
- [How Hush Works](#-how-hush-works)
- [System Architecture](#-system-architecture)
- [Codebase Memory with Graphify](#-codebase-memory-with-graphify)
- [Security & Defense-in-Depth Guardrails](#-security--defense-in-depth-guardrails)
- [Real vs Simulated Verification Matrix](#-real-vs-simulated-verification-matrix)
- [Diagnostic CLI Commands](#-diagnostic-cli-commands)
- [Dedicated Chrome Profile & First-Run Setup](#-dedicated-chrome-profile--first-run-setup)
- [Quickstart: Run It Yourself](#-quickstart-run-it-yourself)
  - [1. Simulated Desktop Demo (Requires GEMINI_API_KEY for model inference)](#1-simulated-desktop-demo-requires-gemini_api_key-for-model-inference)
  - [2. Live Desktop Execution](#2-live-desktop-execution)
  - [3. Resuming Interrupted Runs](#3-resuming-interrupted-runs)
  - [4. Comparing Runs & Token Usage](#4-comparing-runs--token-usage)
  - [5. Verifying Cryptographic Audit Trail](#5-verifying-cryptographic-audit-trail)
- [Emergency Kill Controls](#-emergency-kill-controls)
- [Troubleshooting & Real-Desktop Edge Cases](#-troubleshooting--real-desktop-edge-cases)
- [Tool Registry (32 Declared Tools: 22 Base / 23 Account Switch / 31 Real Workflow)](#-tool-registry-32-declared-tools-22-base--23-account-switch--31-real-workflow)
- [Web Showcase](#-web-showcase)
- [Known Limitations & Truth in Engineering](#-known-limitations--truth-in-engineering)
- [License](#-license)

---

## 💡 The Problem & The Hush Thesis

Most autonomous desktop agents suffer from **notification exhaustion**: they constantly pause to ask trivial questions ("Should I click this button?", "Should I continue?"), training operators to blindly click "Approve" without reading.

**Hush inverts this paradigm.**
Benign tasks run silently and autonomously at machine speed. Hush escalates to the human operator only when it encounters an insurmountable gate:

| Escalation Trigger | Enforcement Mechanism | What Happens |
|:---|:---:|:---|
| **Auth & Security Prompts** | Model-Judged + Code | Halts immediately for CAPTCHAs, 2FA, logins, or biometrics (`notify_human`). |
| **Missing Secrets & Quotas** | Code + Model | Pauses cleanly when missing environment variables or API quotas (`report_limit`). |
| **Ambiguous Requirements** | Model-Judged | Halts if Claude flags `NEEDS_HUMAN` or user requirements branch. |
| **Dangerous Shell Commands** | Code-Enforced | Hard rejection of non-allowlisted binaries, command chaining, or directory escapes. |
| **Code Generation Stalls** | Code-Enforced | Alerts human if the Graphify AST report hash is byte-identical across 2 consecutive rounds. |
| **Visual Stagnation Loops** | Code-Enforced | Perceptual difference hashing (`dhash`) breaks repetitive UI clicking loops. |

---

## 🔄 How Hush Works

```mermaid
flowchart TD
    User([User Goal]) --> Gemma[Orchestrator: Gemini 3.5 Flash-Lite / Gemma 4]
    
    subgraph Research & Architecture
        Gemma -->|Vision & Paste| Claude[Claude Desktop / Web]
        Claude -->|Inquiry Brief| Gemini[Gemini Deep Research]
        Gemini -->|Findings & Patterns| Claude
        Claude -->|Structured Architecture Plan| Gemma
    end
    
    subgraph Implementation & Memory
        Gemma -->|Step Prompts| Antigravity[Antigravity IDE]
        Antigravity -->|Code Changes| Workspace[(Local Project Workspace)]
        Workspace --> Graphify[Graphify AST Parser]
        Graphify -->|Code Knowledge Graph| Gemma
    end
    
    subgraph Verification & Safety
        Graphify -->|SHA-256 Digest| StallCheck{Stall Detected?}
        StallCheck -->|Byte Identical| Escalate[Alert Human via Console / ntfy]
        StallCheck -->|Progress Made| Screenshot[Full Desktop Vision Check]
        Screenshot --> LoopBreaker{dhash Loop?}
        LoopBreaker -->|Visual Loop| Escalate
        LoopBreaker -->|Clear| Done{Task Complete?}
        Done -->|Yes| Finish[Save Checkpoint & Finish]
        Done -->|No| Gemma
    end
```

---

## 🏛️ System Architecture

Hush uses **Gemini 3.5 Flash-Lite** (`gemini-3.5-flash-lite`) as its control plane and vision evaluator by default, with **Google Gemma 4** (`gemma-4-26b-a4b-it`) as the automatic fallback. Run `--model gemma-4-26b-a4b-it` (or set `GEMMA_MODEL`) to make Gemma 4 the main orchestrator.

```
       +-------------------------------------------------------------+
       |                       Human Operator                        |
       +-------------------------------------------------------------+
                                      ^
                                      | High-priority escalations only
                                      v
       +-------------------------------------------------------------+
       |       Orchestrator (Gemini 3.5 Flash-Lite / Gemma 4)        |
       |             (Control Plane, Vision & Gatekeeper)            |
       +-------------------------------------------------------------+
              /                       |                       \
             /                        |                        \
            v                         v                         v
+------------------------+ +------------------------+ +------------------------+
|  Gemini Deep Research  | |         Claude         | |      Antigravity       |
|  (In-depth Web Mining) | |  (Architecture & Spec) | |   (IDE Code Editor)    |
+------------------------+ +------------------------+ +------------------------+
                                      |
                                      v
                               +--------------+
                                |   Graphify   |
                                | (AST Memory) |
                               +--------------+
```

### 🔁 End-to-End Execution Lifecycle
1. **Intake**: Operator specifies the application or idea to construct (`orchestrator.py "Build an offline kanban board"`).
2. **Research Synthesis**: Claude produces a targeted inquiry brief for external exploration.
3. **Deep Investigation**: Gemini Deep Research analyzes reference architectures, interface conventions, and dependencies.
4. **Specification**: Claude synthesizes research findings into step-by-step modular build directives.
5. **Execution**: Antigravity writes and modifies files directly within the local workspace.
6. **Code Graph Ingestion**: Graphify parses the repository via local tree-sitter AST extraction into an interactive knowledge graph (`graph.html`).
7. **Cryptographic Stall Check**: If `graphify-out/GRAPH_REPORT.md` produces identical SHA-256 hashes across consecutive cycles, execution pauses and alerts the operator.
8. **Vision Verification**: Gemma inspects desktop screenshots to confirm window state, layout, and visual fidelity.
9. **Clean Termination**: Gemma calls `finish` with a summary, writing an atomic checkpoint and audit log.

---

## 🧠 Codebase Memory with Graphify

Hush embeds [Graphify](https://github.com/Graphify-Labs/graphify) to solve the classic agent problem of **editing blind** on large codebases. Instead of repeatedly stuffing raw files into model context, Graphify extracts an abstract syntax tree (AST) locally using `tree-sitter`.

- **Local AST Parsing**: Code extraction runs entirely on your local machine; zero source code is transmitted to cloud endpoints for AST indexing.
- **6 Dedicated Native Graph Tools**:
  - `graph_build`: Initial AST extraction and clustering.
  - `graph_update`: Incremental graph refresh following file modifications.
  - `graph_report`: Markdown summary of modules, symbols, and dependencies.
  - `graph_query`: Natural language queries against codebase structure.
  - `graph_explain`: Deep structural relationships for a given symbol.
  - `graph_path`: Shortest dependency paths between two arbitrary symbols.
- **Automated Anti-Stall Guard**: Catches silent code generation loops before compute is wasted.

```bash
# Install Graphify CLI via uv
uv tool install graphifyy
```

---

## 🛡️ Security & Defense-in-Depth Guardrails

Hush includes **13 defense-in-depth safety gates** implemented across [`agent/core/`](agent/README.md):

| # | Defense Boundary | Implementation & Code Location | Verification Status |
|:-:|:---|:---|:---:|
| 1 | **Command Allowlist** | Permits only 10 binaries: `git`, `npm`, `node`, `python`, `pip`, `dir`, `type`, `echo`, `mkdir`, `cd`. Operator chaining (`&&`, `;`, `\|`) and redirection (`>`, `<`) are blocked on both raw and `NFKC`-normalized text ([`agent/core/command_safety.py`](agent/core/command_safety.py#L36-L80)) with `shell=False` in [`shell_tool.py`](agent/core/shell_tool.py#L105-L160). | *Implemented, unit-tested (44 showcase vectors + adversarial bypass suite incl. fullwidth Unicode operators)* |
| 2 | **Filesystem Confinement** | Target paths containing separators/`~`/`%`/`$`/`:`/`..`, bare existing single-segment names (e.g., junctions/symlinks), single-letter `/x` flags (skipped only for `dir`), and command cwd are normalized via `os.path.realpath` and checked against `os.path.commonpath`. Traversal (`..`), drive hopping (`C:\Windows`), ADS colons, 8.3 short names, Windows reserved device names, and UNC paths (`\\`) are blocked ([`agent/core/command_safety.py`](agent/core/command_safety.py#L279-L380)); built-ins (`dir`, `type`, `echo`, `mkdir`, `cd`) re-check `_resolve_inside()` ([`shell_tool.py`](agent/core/shell_tool.py#L53-L98)), and `--engine api` file tools confine via `resolve_in_project()` with sensitive substring, ADS `:`, and reserved device-name checks ([`api_engine.py`](agent/core/api_engine.py#L117-L137)). | *Implemented, unit-tested* |
| 3 | **Hard Step Ceiling** | `MAX_STEPS_DEFAULT = 80` (`--max-steps` positive integer; `5–200` in Control Panel) terminates loop execution with exit code 4 (`EXIT_MAX_STEPS`) to avoid runaway billing or unbounded execution ([`agent/core/constants.py`](agent/core/constants.py#L27), [`agent/core/loop.py`](agent/core/loop.py#L277), [`#L659-L660`](agent/core/loop.py#L659-L660)). | *Implemented, unit-tested* |
| 4 | **Global Kill Hotkey** | Background daemon thread polls Win32 `GetAsyncKeyState` at 20 Hz for `Ctrl+Alt+K` (subject to Windows UIPI/UAC/lock-screen boundaries), triggers `ProcessTracker` cleanup, and exits immediately with exit code 3 (`EXIT_KILL`) ([`agent/core/killswitch.py`](agent/core/killswitch.py#L161-L253), [`agent/core/process_tracker.py`](agent/core/process_tracker.py#L272-L634)). | *Implemented, tested via synthetic injection (INJECTED); physical hardware verification pending* |
| 5 | **Hardware Mouse-Corner Abort** | Instant PyAutoGUI hardware failsafe trips when pointer reaches `(0, 0)` (checked on actions, screenshots, and `interruptible_sleep` wait loops), intercepted and routed to exit code 2 (`EXIT_FAILSAFE`) ([`agent/core/desktop_tools.py`](agent/core/desktop_tools.py#L130), [`agent/core/loop.py`](agent/core/loop.py#L254-L259), [`#L453-L457`](agent/core/loop.py#L453-L457), [`#L597-L601`](agent/core/loop.py#L597-L601)). | *Implemented, tested via synthetic injection (INJECTED); physical hardware verification pending* |
| 6 | **Perceptual Loop Breaker** | Difference hashing (`dhash`) tuned (`DEFAULT_MAX_DISTANCE=4`, `DEFAULT_SAME_THRESHOLD=3`, `DEFAULT_WAIT_THRESHOLD=15`) plus alternating 2-step cycle detection (`deque(maxlen=6)`) and repeating non-screenshot tool sequence checks ([`agent/core/loopbreaker.py`](agent/core/loopbreaker.py#L8-L130), [`agent/core/loop.py`](agent/core/loop.py#L479-L557)). | *Implemented, unit-tested (WEAK); physical hardware verification pending* |
| 7 | **Cryptographic Audit Log** | Tamper-evident JSONL audit record with SHA-256 hash chaining (`prev` field) and per-session `genesis_seed` (`audit.seed`, `I-013`) verifiable via `verify_chain()` ([`agent/core/audit.py`](agent/core/audit.py#L15-L36), [`agent/core/audit.py`](agent/core/audit.py#L185-L329)). | *Implemented, unit-tested* |
| 8 | **Automated Secret Redaction** | `redact()` strips `AIza...`, `AQ.<20+ chars>`, `sk-proj-` / `sk[-_]...`, `[rp]k[-_](live\|test)...`, JWTs (`eyJ...`), `gh[pousr]_...` / `github_pat_...`, `xox[abeoprs]-...`, `AKIA...`, `npm_...`, `vcp_...`, and `Bearer`/`bearer` tokens from audit logs (200-char default limit; 8,000-char limit for `model_text.text` and `plan_only_complete.plan`, without false positives on `"task"`), `browser_get_reply` previews, `selftest` outputs, `REPORT.md`, and `ntfy.sh` push alerts ([`agent/core/audit.py`](agent/core/audit.py#L44-L112), [`agent/core/notify.py`](agent/core/notify.py#L207-L240)); `RunManager.redact_text()` / `redact_value()` scrub console, `status()` `idea`, pending question, `/api/diagnostics`, `/api/runs`, `/api/runs/{id}/events`, `/api/runs/{id}/report`, `/api/runs/{id}/artifacts/{name}`, and `/api/doctor` HTTP outputs, including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS` ([`agent/server/runner.py`](agent/server/runner.py#L28)) (while `checkpoint.json` keeps `idea` unredacted on disk, zip downloads `/api/runs/{id}/download` are not scrubbed, and direct `print()` in [`notify.py:249`](agent/core/notify.py#L249) emits raw text when run outside `runner.py`). | *Implemented, unit-tested* |
| 9 | **Atomic Checkpoints & Resume** | Clean atomic serialization (`checkpoint_*.tmp` -> `checkpoint.json`) after every step allows resuming with `--resume latest` ([`agent/core/checkpoint.py`](agent/core/checkpoint.py#L53-L94)). | *Implemented, unit-tested (WEAK); physical hardware verification pending* |
| 10 | **Deterministic Demo World** | Offline simulated environment (`--demo`) with synthetic 1280x720 PNG screenshots and mock workflows for safe evaluation ([`agent/core/demo/`](agent/core/demo/)). | *Implemented, unit-tested* |
| 11 | **Graph Stall Detection** | SHA-256 hashing of `GRAPH_REPORT.md` detects zero-progress coding loops across 2 consecutive rounds and alerts operator ([`agent/core/graph_tools.py`](agent/core/graph_tools.py#L68-L90)). | *Implemented, unit-tested, not verified on real runs* |
| 12 | **Service Limit Cooldown** | Automated countdown timer pausing operations when rate limits occur while polling the kill switch every 1 second (`DEFAULT_CHUNK_SECONDS = 1`) ([`agent/core/limits.py`](agent/core/limits.py#L11-L58)). | *Implemented, unit-tested* |
| 13 | **Multi-Profile Account Switch** | Chrome profile rotation bounded by a hard cap of 2 switches, 120s cooldown, clipboard clearing on switch, and operator consent token (`--demo` or `--plan-only` only; blocked in real CDP runs by [`cli.py:320-325`](agent/core/cli.py#L320-L325)) ([`agent/core/accounts.py`](agent/core/accounts.py#L9-L145)). | *Implemented, unit-tested (offline)* |

> [!NOTE]
> *The command allowlist is an operational guardrail, not an operating system sandbox; permitted interpreters like `python` and `node` can execute user-level code within the workspace context.*

---

## 🔬 Real vs Simulated Verification Matrix

Hush maintains a strict separation between simulated unit test harnesses and physical hardware execution. The following matrix reflects **unit test and synthetic injection verification**, driven directly by [`verification/real_desktop_results.json`](verification/real_desktop_results.json). Physical hardware verification remains pending across all items:

| Feature ID | Capability / Safety Boundary | Mode | Status | Test Evidence & Detail | Cryptographic Evidence Hash |
|:---|:---|:---:|:---:|:---|:---|
| `safety-global-kill-hotkey` | Emergency Kill Hotkey (`Ctrl+Alt+K`) | Injected | **PASS (Hardware Pending)** | Tested via synthetic keybd_event with in-memory software fallback at 20 Hz polling, exits with code 3; physical keyboard hotkey verification pending. | `sha256:8f519373392166a954153eff7db3027e24d2fe05e00696c6b16922bf3310a3e7` |
| `safety-mouse-corner-abort` | Hardware Mouse-Corner Failsafe | Injected | **PASS (Hardware Pending)** | Tested via programmatic moveTo(0, 0) with self-raising software fallback; intercepts FailSafeException and routes to exit code 2; physical human mouse motion verification pending. | `sha256:5fc1417e46e48c2e5fa0545eb623565f128682c6f8d2ff38c21c047608d8b65f` |
| `safety-checkpoint-resume` | Atomic Checkpoint Resumption | Unit-tested | **PASS (Hardware Pending)** | Unit-tested (WEAK): Atomic checkpoint resumption verified via DummyDesktop & ResumedModel harness; recovered from step 3, appended to audit trail, unbroken SHA-256 chain (7 events). | `sha256:95ba57350683b3cb510c3cf2d14a4ef55d45655d6df5ca9ba552754e805a5689` |
| `safety-graph-stall` | Graphify AST Code Stall Detection | Unit-tested | **Implemented, unit-tested, not verified on real runs** | Graphify AST extraction and 2-round SHA-256 stall alerting verified in isolated unit/temp-directory tests without live IDE orchestration. | `sha256:8e7969b7ce63647ecee1befed947d6ab1411a7e107f1ef443a70af22b23e6881` |
| `safety-screenshot-loop-breaker`| Perceptual Loop Breaker (`dhash`) | Unit-tested | **PASS (Hardware Pending)** | Unit-tested (WEAK): Production `LoopBreaker` defaults to `DEFAULT_MAX_DISTANCE=4`, `DEFAULT_SAME_THRESHOLD=3` (`agent/core/loopbreaker.py`); synthetic Pillow harness in `tests_real/test_loopbreaker.py` tested with `max_distance=2` and is not verified against physical screen frames. | `sha256:350f084387f6bf3641b80b727fafbb61a1ab57047bbceb0658966a2e99eaabe9` |
| `safety-human-notify-gate` | Push Notification Gate (`ntfy.sh`) | Unit-tested | **PASS (Hardware Pending)** | Unit-tested (WEAK): Push notification gate tested via automated HTTP POST probe to ntfy.sh topic (HTTP status 200 confirmed by broker); verified without physical human interaction. | `sha256:8ecac3e61eb4b0433af719c3179e353a459768376bbdf83e5840ac8439376eec` |
| `desktop-clipboard-transfer` | Massive Text Clipboard Transfer | Unit-tested | **PASS (Hardware Pending)** | Unit-tested (WEAK): 5,000-character text payload verified intact across software clipboard API (pyperclip); no physical keystrokes or mouse motion. | `sha256:1dd4193750bb177bc5cd98a1afa7af83b7bed3a873181de908e1913a9b88df64` |
| `desktop-notepad-paste-verify` | Desktop Application Buffer Verification | Injected | **PASS (Hardware Pending)** | Tested via synthetic injection (INJECTED): Notepad opened and text pasted via synthetic PyAutoGUI OS events; verified buffer content intact via clipboard round-trip; physical user-driven interaction verification pending. | `sha256:2947f8789165b1aae4f3065152a95d5991f23539666548422e44e73d44e07909` |

---

## 🩺 Diagnostic CLI Commands

Hush includes built-in operational commands to verify environment readiness, test live web selectors, calibrate display coordinates, and dry-run architectures:

### 1. System & Capability Doctor (`--doctor`)
Runs a comprehensive 17-checkpoint audit of your Windows automation environment:
```bash
python orchestrator.py --doctor
```
- Checks Python version, required packages, model configuration, API credentials, `ntfy.sh` reachability, interactive desktop session, display DPI scaling (warns if $\ne$ 100%), multi-monitor setup, screenshot capture, Chrome executable path, Graphify CLI, clipboard read/write roundtrip, Win32 kill hotkey hook, PyAutoGUI failsafe, Antigravity IDE, free disk space, and project folder permissions.
- Prints a structured report and saves timestamped JSON evidence to `verification/doctor_<timestamp>.json`.

### 2. Browser UI Selector Audit (`--doctor-ui`)
Connects to dedicated Chrome over Chrome DevTools Protocol (port 9222) and tests live DOM selectors:
```bash
python orchestrator.py --doctor-ui
```
- Validates prompt inputs, send buttons, stop controls, and reply containers for Claude and Gemini against `config/selectors.json`.
- Categorizes each selector as `VALID` (rendered and visible), `IN_DOM` (present in DOM tree but hidden), or `STALE` (not found).

### 3. Screen Coordinate Calibration (`--calibrate`)
Calibrates mouse coordinates for physical desktop automation:
```bash
python orchestrator.py --calibrate
```
- Guides the operator to hover over target interface elements (`agent_input` and `editor_area`).
- Captures raw physical pixel coordinates after a 5-second countdown and serializes configuration to `config/calibration.json` (used via `click_physical()` only when `calibrated: true`).

### 4. Stage-by-Stage Capability Self-Test (`--selftest`)
Runs opt-in checks for individual real-desktop components before a live workflow (`basic`, `model`, `browser` [alias `chrome`], `claude`, `gemini`, `antigravity`, `killtest` [or `killtest gate`], or `all`):
```bash
python orchestrator.py --selftest basic
python orchestrator.py --selftest all
```
- Prints `PASS` / `FAIL` / `SKIP` with fix hints, supports `KillSwitch` (`EXIT_KILL = 3`) and `FailSafeException` (`EXIT_FAILSAFE = 2`) cancellation (`run_selftest(..., kill=...)`), and saves JSON results to `verification/selftest_{stamp}.json`. See [**docs/REAL_RUN.md**](docs/REAL_RUN.md) for the full supervised Windows setup checklist.

### 5. Architectural Plan Dry-Run (`--plan-only`)
Generates the end-to-end multi-agent execution plan without triggering any desktop, mouse, keyboard, or browser actions:
```bash
python orchestrator.py --plan-only "Build an offline kanban board with SQLite"
```
- Enables review of architecture and decomposition steps before committing compute or interacting with local workspaces.

> [!NOTE]
> Diagnostic flags (`--doctor`, `--doctor-ui`, `--calibrate`, `--login`, `--selftest`, `--import-profile`, `--forget-browser-profile`) are mutually exclusive and cannot be combined with `--demo`, `--resume`, `--plan-only`, or `--account-switch`. Select a Chromium browser with `--browser chrome|brave|edge|chromium|auto` or `HUSH_BROWSER` (plus optional `HUSH_BROWSER_PATH`).

---

## 🌐 Dedicated Browser Profile & First-Run Setup

To interact with Claude and Gemini safely, Hush uses a dedicated Chromium browser instance (`chrome` default, or `brave`, `edge`, `chromium`, `auto` via `--browser` / `HUSH_BROWSER`) running on an isolated user profile connected via Chrome DevTools Protocol (CDP): `%LOCALAPPDATA%\Hush\<browser>-profile`.

### Option A: Copy your local browser login once (stays on this computer)
```bash
python orchestrator.py --browser brave --import-profile
```
This inspects only cookie host domains (`host_key`) in read-only mode to pick your profile with `claude.ai` and Google/Gemini, copies local session files into `%LOCALAPPDATA%\Hush\brave-profile` without closing your live browser (never reads cookie values or `Login Data`), and can be deleted anytime with `--forget-browser-profile`.

### Option B: Launch Dedicated Browser in CDP Mode & Sign In Manually
Or let Hush open the isolated profile directly (`python orchestrator.py --browser brave --login`), or launch on port `9222`:

```cmd
chrome.exe ^
  --remote-debugging-port=9222 ^
  --remote-debugging-address=127.0.0.1 ^
  --user-data-dir="%LOCALAPPDATA%\Hush\chrome-profile" ^
  --no-first-run ^
  --no-default-browser-check ^
  about:blank
```

- `--remote-debugging-port=9222`: Opens the CDP interface for Playwright automation.
- `--remote-debugging-address=127.0.0.1`: **Strict security control** binding the debugging port exclusively to localhost loopback.
- `--user-data-dir=%LOCALAPPDATA%\Hush\chrome-profile`: Completely isolates session cookies and cache from your daily browsing profile, avoiding SQLite database locks (`SingletonLock`) (replaced by `<browser>-profile` when using `brave`, `edge`, or `chromium`).
- `--no-first-run` & `--no-default-browser-check`: Suppresses onboarding wizard dialogs.

### First-Run Manual Login Instructions
1. In the newly opened dedicated browser window, navigate to [claude.ai](https://claude.ai) and [gemini.google.com](https://gemini.google.com).
2. Manually log in with your personal credentials, completing any 2FA or CAPTCHA challenges.
3. Once logged in, close the browser window.
4. Your authenticated sessions remain saved in `%LOCALAPPDATA%\Hush\chrome-profile` and will be loaded automatically by Hush during live runs.

---

## 🚀 Quickstart: Run It Yourself

### Prerequisites
- **OS**: Windows 10 or 11 (for physical desktop automation) or any OS (for simulated demo mode & unit tests).
- **Python**: 3.10+ (tested on 3.10, 3.11, 3.12, and 3.13).
- **Package Manager**: `uv` or `pip`.

```bash
# Clone repository
git clone https://github.com/akshayjadhav237237-cmd/hush-agent.git
cd hush-agent/agent

# Install dependencies
pip install -r requirements.txt

# Install development & test dependencies (required for pytest)
pip install -r requirements-dev.txt

# Run the unit test suite
python -m pytest tests/ -q
```

---

### 0. Control Panel (web UI)
**Windows, easiest way:** double-click **`Start-Hush.bat`**. It installs what is missing (once), builds the dashboard, starts the server and opens your browser on the **Setup** tab, which checks your Gemini key, Chrome, Antigravity and sign-in and fixes what it can.

Or run it yourself, to run, watch, and edit Hush from a local dashboard instead of the CLI:

```bash
cd agent
pip install -r requirements.txt
python -m server.app          # API on http://127.0.0.1:8765 (loopback only)

# in another terminal, from the repo root
npm install && npm run build   # the server then also serves the UI at http://127.0.0.1:8765/
# or for live development: npm run dev  ->  http://localhost:5173/app.html
```

- **Run**: start/stop/resume, a **Live view** (workflow stage, what the agent is doing in plain words, and the newest picture of what it sees), the activity feed, a prompt card when Hush needs you, and a plain-language **run report** when a run ends.
- **Pipeline**: drag to reorder, toggle, and edit stages (saved to `agent/config/pipeline.json`). Safety and escalation rules are always appended and cannot be removed.
- **History**: past runs, audit-chain verification, resume.
- **Settings**: demo / plan-only mode, **Background mode**, provider, step limit, and API keys (kept in server memory only).

> [!NOTE]
> **Simulated Hosted/In-Browser Demo:** When `app.html` is hosted statically (e.g., on GitHub Pages) or opened with `?demo=1` without a running local `python -m server.app` process, the UI installs [`src/app/mock.ts`](src/app/mock.ts) — an entirely simulated in-browser backend (scripted run events, simulated doctor output, no real agent execution).

### API engine (no desktop, no browser)
`python orchestrator.py --engine api "a to-do app"` builds the project using **only the official Gemini API**: the model reads and writes files in its own folder (`agent/runs/<id>/project`), runs allowlisted commands, and asks you when it needs a decision. It needs just `GEMINI_API_KEY`, works on any operating system, does not touch Claude's or Gemini's websites, and keeps the kill switch, pause/notes, stuck guard, audit log and run report. In the dashboard choose **API only** on the Run tab.

### Background mode and stuck-run protection
- `python orchestrator.py --login` opens a visible Chrome once so you can sign in to Claude and Gemini.
- `python orchestrator.py --background "your idea"` then runs Claude and Gemini in a hidden browser and minimizes Antigravity, so you can keep using your computer.
- Antigravity's chat box is located from the real window controls (Windows UI Automation, then an optional YOLO model via `HUSH_YOLO_WEIGHTS`), not from fixed coordinates.
- A progress guard stops runs that idle, keep failing or stall (exit code 8) after asking you a few times. Every run writes `runs/<id>/REPORT.md` explaining what happened.
- Step-by-step setup checks: `python orchestrator.py --selftest basic|model|chrome|claude|gemini|antigravity` (see [docs/REAL_RUN.md](docs/REAL_RUN.md)).

### 1. Simulated Desktop Demo (Requires GEMINI_API_KEY for model inference)
Run a simulated multi-agent build without touching your physical mouse or keyboard (requires `GEMINI_API_KEY` for model inference):

```bash
set GEMINI_API_KEY=your_gemini_api_key
python orchestrator.py --demo --demo-answer "SQLite" "a modern task board application"
```

- Renders synthetic 1280x720 PNG displays for Claude, Gemini, and Antigravity.
- Simulates human intervention gates (`NEEDS_HUMAN`) answered automatically via `--demo-answer`.
- Produces verified checkpoints and cryptographic `audit.jsonl` logs in `agent/runs/<run_id>/`.

---

### 2. Live Desktop Execution
To orchestrate your physical Windows desktop:

```bash
# Set your API credentials
set GEMINI_API_KEY=your_gemini_api_key
# Optional: set OPENAI_API_KEY if using --provider openai
set OPENAI_API_KEY=your_openai_api_key

# Verify environment readiness first
python orchestrator.py --doctor

# Launch live orchestration
python orchestrator.py "Build a real-time markdown editor with preview"
```

To run with OpenAI as the model provider:
```bash
python orchestrator.py --provider openai "Build a personal portfolio site"
```

---

### 3. Resuming Interrupted Runs
If a run is interrupted or paused by the user, resume it instantly from the exact last saved step without repeating completed work:

```bash
# Resume the most recent run
python orchestrator.py --resume latest

# Or resume a specific historical run
python orchestrator.py --resume 20261024-120000
```

---

### 4. Comparing Runs & Token Usage
Hush includes a tamper-evident run comparator to evaluate token spend, wall time, tool counts, and costs across runs:

```bash
# Compare two runs side-by-side
python compare_runs.py runs/20261024-120000 runs/20261024-130000

# Compare with custom pricing models
python compare_runs.py runs/run_a runs/run_b --price-in 0.15 --price-out 0.60
```

---

### 5. Verifying Cryptographic Audit Trail
Hush logs every action, prompt, tool invocation, and gate to `audit.jsonl` with SHA-256 hash chaining (`prev` field). To verify that an audit trail has not been tampered with or corrupted:

```bash
# Verify cryptographic hash chain using verify_chain()
python -c "from core.audit import verify_chain; ok, n, err = verify_chain('runs/<RUN_ID>/audit.jsonl'); print(f'PASS: {n} events verified' if ok else f'FAIL: {err}')"

# Or export and verify replay data in one step:
python export_replay.py <RUN_ID>
```

---

## 🛑 Emergency Kill Controls

You maintain total physical control over Hush at all times:

1. **Global Keyboard Kill Hotkey**: Press **`Ctrl + Alt + K`** at any moment. The 20 Hz polling thread immediately aborts the orchestrator and all child tasks (**Exit Code 3**).
2. **Mouse-Corner Failsafe**: Slam your physical mouse into the **top-left corner of your display `(0, 0)`**. PyAutoGUI trips the hardware failsafe and halts immediately (**Exit Code 2**).

---

## 🔧 Troubleshooting & Real-Desktop Edge Cases

For comprehensive resolution steps on real-desktop failure modes, see [**docs/TROUBLESHOOTING.md**](docs/TROUBLESHOOTING.md):
- **PyAutoGUI Failsafe at `(0, 0)`**: Resolving false-positive failsafe triggers when Windows background or headless sessions park the cursor at origin.
- **Windows 11 Notepad UWP Lifecycle**: Managing Modern MSIX packaged app processes and disabling automatic tab restore.
- **Chrome CDP Connection**: Dedicated debugging flags, loopback address binding, and preventing `SingletonLock` errors.
- **Windows Console Encoding**: Fixing `UnicodeEncodeError` in non-UTF8 consoles (`chcp 65001` and Windows Terminal).
- **Login & CAPTCHA Walls**: Standard operating protocol when encountering bot challenges (`notify_human` pause and resume).

---

## 🧰 Tool Registry (32 Declared Tools: 22 Base / 23 Account Switch / 31 Real Workflow)

[`agent/core/tool_schema.py`](agent/core/tool_schema.py) declares **32 total tools** (`total_declared = 32`: `22` base + `1` `switch_account` + `9` `BROWSER_TOOL_NAMES`). `screenshot` and `finish` are handled directly inside `core/loop.py` (`loop_handled = 2`), while all other active tools are registered in [`agent/core/tool_registry.py`](agent/core/tool_registry.py):
- **`default`** (`--demo` or `--plan-only`): `active_schema = 22`, `active_registry = 20`, `loop_handled = 2`
- **`account_switch`** (`--account-switch` in `--demo`/`--plan-only`): `active_schema = 23`, `active_registry = 21`, `loop_handled = 2`
- **`browser`** (real workflow, `not --plan-only`): `active_schema = 31`, `active_registry = 29`, `loop_handled = 2`
- **`browser_account_switch`**: `active_schema = 32`, `active_registry = 30`, `loop_handled = 2` *(blocked at runtime by [`cli.py:320-325`](agent/core/cli.py#L320-L325) on real CDP browser runs)*

| Category | Native Function Names | Description |
|:---|:---|:---|
| **Vision & Mouse** | `screenshot`, `click`, `scroll` | High-res full-screen capture, DPI-scaled coordinate clicking, and scrolling. |
| **Keyboard & Window** | `paste_text`, `press_keys`, `focus_window`, `open_app`, `open_url` | Text entry via clipboard, shortcut chords, and window targeting. |
| **System & Shell** | `read_clipboard`, `run_cmd`, `wait` | Clipboard extraction, allowlisted command execution, and chunked pauses. |
| **Artifacts** | `save_artifact`, `paste_artifact` | Zero-truncation storage and pasting for massive source code files. |
| **Knowledge Graph** | `graph_build`, `graph_update`, `graph_report`, `graph_query`, `graph_explain`, `graph_path` | Local AST parsing, relationship tracing, and stall detection. |
| **Browser & IDE (Real Workflow)** | `browser_send_prompt`, `browser_send_artifact`, `browser_wait_done`, `browser_get_reply`, `browser_select_mode`, `antigravity_open_workspace`, `antigravity_send_artifact`, `antigravity_wait_done`, `snapshot_project` | Dedicated Chrome CDP drivers for Claude/Gemini (`NEEDS_HUMAN` auto-escalation), Antigravity IDE automation, and workspace snapshots. |
| **Policy & Gates** | `report_limit`, `notify_human`, `finish`, `switch_account` | Cooldown management, human escalation, completion gate, and Chrome profile rotation (demo/plan-only). |

---

## 🌐 Web Showcase

The repository builds three Vite entry points (`index.html`, `v1.html`, and `app.html`):
- **Primary Landing Page (`index.html`, `src/v2/`)**: Overview, attention gates, system comparatives diff, live test/gate stats, FAQ, and Control Panel link.
- **Classic Showcase (`v1.html`, `src/features/`)**: Interactive Replay Player (scrubbable timeline, 1x/2x/4x speed controls, simulated execution replay; `public/replay_real.json` is a placeholder stub while physical run capture is pending), animated Architecture Flow Diagram, 44-case Red Team Command Matrix, and Safety Audit cards.
- **Control Panel (`app.html`, `src/app/`)**: Connects to the local `agent/server` FastAPI backend (`127.0.0.1:8765`) when running locally; on static hosting or with `?demo=1`, automatically switches to the **simulated in-browser backend** ([`src/app/mock.ts`](src/app/mock.ts)) with zero real agent execution.

```bash
# Run the web showcase locally
npm install
npm run dev

# Build production bundle
npm run build
```

---

## 🎛️ Editable Pipeline & Control Panel Architecture

### Custom Stage Pipeline (`--pipeline` & [`agent/core/pipeline.py`](agent/core/pipeline.py))
- [`agent/config/pipeline.default.json`](agent/config/pipeline.default.json) is the tracked, read-only default 5-stage pipeline (`save_pipeline()` refuses to overwrite it); user customizations save to the gitignored `agent/config/pipeline.json`.
- Real desktop workflow runs (`not --plan-only`, except `--engine api`) automatically use the default pipeline (`--pipeline default`) unless overridden. Run explicitly with your saved/default pipeline:
  ```bash
  python orchestrator.py --pipeline "Build an offline kanban board"
  ```
- Or supply a custom JSON pipeline file (also supported alongside `--resume`):
  ```bash
  python orchestrator.py --pipeline path/to/pipeline.json "Build an offline kanban board"
  ```
- `validate_pipeline()` enforces 1–20 stages (`MAX_STAGES = 20`), unique stage IDs, `max_build_rounds` between 1 and 10 (`MAX_ROUNDS_CAP = 10`, default `3`), `agent` in `{"claude", "gemini", "antigravity", "graphify", "hush"}`, and at least one enabled stage. Each stage provides `instructions` (real workflow) and optional `demo_instructions` (`build_playbook(pipe, mode=mode)`). In both `DEFAULT_PIPELINE` and [`agent/config/pipeline.default.json`](agent/config/pipeline.default.json), `deep_research` runs before `build_spec`, and `validate_pipeline()` rejects any configuration where an enabled stage reads an artifact not produced by an earlier enabled stage (`PipelineValidationError`, returned as HTTP `422` by the control server).
- `build_playbook()` compiles enabled stages in order and **always appends `_SAFETY_TAIL` verbatim** (human escalation, `report_limit`, `finish`) so custom edits cannot weaken safety rules.

### Tracked Process Cleanup, DPI Scaling & CLI Flags
- **Tracked Process Lifecycle ([`agent/core/process_tracker.py`](agent/core/process_tracker.py))**: `ProcessTracker` tracks only PIDs explicitly launched or registered by Hush and performs bottom-up child tree cleanup on exit, exceptions, `KillSwitch`, `FailSafeException`, and `atexit` without touching personal browser windows.
- **DPI Awareness ([`agent/core/dpi.py`](agent/core/dpi.py))**: `make_dpi_aware()` enables per-monitor DPI awareness on Windows, `screenshot_to_screen()` maps screenshot coordinates to physical pixels, and `click_physical()` handles raw calibrated pixels.
- **Complete CLI Flags ([`agent/core/cli.py`](agent/core/cli.py#L111-L238))**: `idea`, `--resume`, `--demo`, `--demo-limit`, `--demo-answer`, `--account-switch`, `--i-accept-account-switch-terms`, `--log-text`, `--provider`, `--model`, `--doctor`, `--doctor-ui`, `--calibrate`, `--plan-only`, `--pipeline`, `--selftest`, `--background`, `--login`, `--engine`, `--max-steps`, `-h`/`--help`.

### Local Control Panel Server ([`agent/server/`](agent/server/app.py))
- [`agent/server/app.py`](agent/server/app.py) serves a FastAPI API bound to `127.0.0.1` by default (port `8765`, configurable via `HUSH_PORT`) with `local_only` middleware blocking foreign `Host`/`Origin` headers (`403`; extra names go in `HUSH_ALLOWED_HOSTS`). Setting `HUSH_HOST` to any other address **requires** `HUSH_ACCESS_TOKEN` (16+ characters) or the server refuses to start. With a token set, the API needs a session cookie or `Authorization: Bearer`, sign-in and state-changing endpoints are rate limited, and requests with `Content-Length` over 512 KB are refused. See [`agent/server/security.py`](agent/server/security.py), the [docs](https://akshayjadhav237237-cmd.github.io/hush-agent/docs/protect-your-server/) and `.env.example`.
- **Docker:** [`Dockerfile`](Dockerfile) and [`docker-compose.yml`](docker-compose.yml) run the control panel and the API engine as an unprivileged user with a read-only root filesystem and a data volume. The desktop engine is not part of the image. Written, not yet verified outside the development team.
- **Portable Windows bundle and installer script:** [`tools/make_portable.py`](tools/make_portable.py) and [`packaging/hush.iss`](packaging/hush.iss). Experimental and not code-signed.
- [`agent/server/runner.py`](agent/server/runner.py) manages a single supervised `orchestrator.py` subprocess (`RunManager`), enforces a single server step ceiling `MAX_STEPS_LIMIT = 200` (`MIN_STEPS_LIMIT = 5`, exposed in `GET /api/settings`, validated in `PUT /api/settings`, and read dynamically by the Settings slider in [`src/app/SettingsView.tsx`](src/app/SettingsView.tsx)), whitelists settings (`agent/config/settings.json`), validates run IDs (`^[0-9]{8}-[0-9]{6}$`), stores secrets only in server memory, scrubs active secrets (including `HUSH_ACCESS_TOKEN` via `REDACT_ENV_KEYS`, kept out of `SECRET_KEYS` because `SECRET_KEYS` is passed to runs and editable in Settings) and token patterns from console, `status()` `idea`, pending question, `/api/diagnostics`, `/api/runs`, `/api/runs/{run_id}/events`, `/api/runs/{run_id}/report`, `/api/runs/{run_id}/artifacts/{name}`, and `/api/doctor` HTTP outputs via `RunManager.redact_text()` / `redact_value()` (while `checkpoint.json` keeps `idea` unredacted on disk, `/api/runs/{run_id}/download` zips raw project files, and direct `print()` in [`agent/core/notify.py:249`](agent/core/notify.py#L249) emits raw text when run outside `runner.py`), and relays operator replies from the UI prompt card to subprocess `stdin`.
- **Simulated Hosted/In-Browser Backend:** Static deployments (such as GitHub Pages) and `?demo=1` views use [`src/app/mock.ts`](src/app/mock.ts), which simulates `/api/*` endpoints entirely in the browser.

### Model Fallback & Process Exit Codes
- **Fallback Model (`FALLBACK_MODEL`):** [`agent/core/constants.py`](agent/core/constants.py#L24) defines `FALLBACK_MODEL = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-26b-a4b-it")` (resolved by `get_fallback_model()` at [`#L50-L52`](agent/core/constants.py#L50-L52)) and [`agent/core/model_client.py`](agent/core/model_client.py#L77) supports `fallback_model`. Both [`agent/core/cli.py:600`](agent/core/cli.py#L600) and [`agent/core/api_engine.py:314`](agent/core/api_engine.py#L314) pass `fallback_model=get_fallback_model()` into `ModelClient(...)`; after the fallback answers once, it is tried first for the rest of the run ([`model_client.py:162`](agent/core/model_client.py#L162)).
- **Exact Exit Codes ([`agent/core/constants.py`](agent/core/constants.py#L12-L20) & [`#L69`](agent/core/constants.py#L69), [`agent/core/cli.py`](agent/core/cli.py#L25-L31)):** `0` (`EXIT_OK` / alias `EXIT_SUCCESS`), `1` (`EXIT_ERROR`), `2` (`EXIT_FAILSAFE`), `3` (`EXIT_KILL`), `4` (`EXIT_MAX_STEPS`), `5` (`EXIT_MODEL_FAILURE` / alias `EXIT_HUMAN_TIMEOUT`), `6` (`EXIT_NO_INTERACTIVE_DESKTOP`), `7` (`EXIT_KILLTEST_TIMEOUT`), `8` (`EXIT_STUCK`).

---

## ⚖️ Known Limitations & Truth in Engineering

- **Real Workflow Has No Human-Run Evidence Yet**: End-to-end physical execution of the browser-driven real workflow on Windows has not yet been verified by a human operator; all current verification comes from offline unit tests, mocked e2e runs, and synthetic/injected checks. Run your first real workflow supervised using test accounts (see [**docs/REAL_RUN.md**](docs/REAL_RUN.md)).
- **API Engine Has No Independent Real-Build Evidence Yet**: It is tested with a stand-in model; one live run generated files and 12 passing tests before hitting a `FailSafeException` crash (subsequently fixed in [`api_engine.py:328`](agent/core/api_engine.py#L328) and [`loop.py:254-259`](agent/core/loop.py#L254-L259), live re-run pending). A complete real build with a live key has not been independently verified end to end yet.
- **Docker Compose and Installer Are Unverified Locally**: The portable Windows bundle (`tools/make_portable.py`) was smoke-tested locally (requires host Python 3.10+ and `pip install`); Docker Compose and the Inno Setup installer have not been built and tested locally on clean machines (see [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md)). The installer is not code-signed.
- **Legal Pages Are Drafts**: The privacy policy and terms on the website have not been reviewed by a lawyer.
- **Windows Platform Target**: Physical automation drivers require Windows 10/11 APIs (simulated demo mode, the API engine and unit test suites run cross-platform on Linux/macOS).
- **Physical Coordinate Calibration**: Display scaling and non-standard taskbar layouts may still benefit from `100%` display scaling or raw coordinate calibration via `python orchestrator.py --calibrate`.
- **Cloud Vision Transmission**: Desktop screenshots are transmitted to the configured model API endpoint (Google Gemini or OpenAI).
- **Interactive Platform Terms**: Scripting consumer chat UIs (Claude, Gemini) can conflict with platform terms of service and risk account restrictions. Use dedicated test accounts you own and ensure compliance with all applicable policies.

---

## 📄 License

Hush is released under the [Apache 2.0 License](LICENSE). Gemma 4 is released by Google under the [Apache 2.0 License](https://deepmind.google/technologies/gemma/).

Graphify is an independent open-source library created by [Graphify Labs](https://graphify.com), licensed under Apache 2.0.
