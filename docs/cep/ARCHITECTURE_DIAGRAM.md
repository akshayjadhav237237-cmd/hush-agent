# Hush Architecture Diagrams

These Mermaid diagrams map directly to modules in Hush `0.9.0` (`agent/core/version.py`). Every component name reflects an existing file or route in this repository.

## 1. System Overview (`flowchart`)

```mermaid
flowchart TB
    User["User (CLI / Browser / Phone)"]

    subgraph UI["Control Interfaces"]
        CLI["CLI (agent/orchestrator.py, core/cli.py)"]
        Dashboard["React Dashboard (src/, Vite 8)"]
        Overlay["Win32 Overlay & Bar (core/overlay_app.py)"]
        Ntfy["Mobile Push via ntfy (core/notify.py)"]
    end

    subgraph Server["Control Server (agent/server/app.py)"]
        FastAPI["FastAPI REST + Event Stream"]
        SecGate["AccessGate & RateLimiter (server/security.py)"]
        Runner["Run Manager (server/runner.py)"]
    end

    subgraph Engines["Dual Execution Engines"]
        DesktopEngine["Desktop Engine (--engine desktop, Windows 11)"]
        ApiEngine["API Engine (--engine api, cross-platform)"]
    end

    subgraph Models["Model Clients"]
        Gemini["Default: gemini-3.5-flash-lite"]
        Gemma["Fallback: gemma-4-26b-a4b-it"]
        OpenAI["Optional: openai (gpt-4o)"]
    end

    subgraph Safety["Safety Gates and Controls"]
        KillSwitch["Kill Switch: Ctrl+Alt+K (exit 3)"]
        Failsafe["Mouse Corner Failsafe (exit 2)"]
        PauseKey["Pause Hotkey: Ctrl+Alt+P"]
        LoopGuard["Loop Breaker & Progress Guard (exit 8)"]
        CmdSafety["Command Allowlist (core/command_safety.py)"]
        Shield["Privacy Shield (--privacy-shield)"]
        Meter["Usage Meter (core/usage_meter.py, exit 9)"]
    end

    subgraph Targets["External Tools (Desktop Mode Only)"]
        Claude["Claude Web (isolated browser profile)"]
        GeminiDR["Gemini Deep Research (isolated profile)"]
        Antigravity["Antigravity Editor (win32 / calibrated UI)"]
        Graphify["Graphify AST Mapper (external Apache 2.0)"]
    end

    subgraph Storage["Local Run Artifacts (agent/runs/ and HUSH_HOME)"]
        Project["Workspace / Project Folder"]
        Audit["audit.jsonl + audit.seed (SHA-256 chain)"]
        Checkpoint["Checkpoint State (--resume latest)"]
        Report["Plain-Language Report & replay.html"]
        UsageLedger["usage_daily.json (7-day rolling ledger)"]
    end

    User --> CLI
    User --> Dashboard
    User <--> Overlay
    User <--> Ntfy

    Dashboard --> SecGate --> FastAPI --> Runner
    Runner --> CLI
    CLI --> DesktopEngine
    CLI --> ApiEngine

    DesktopEngine --> Models
    ApiEngine --> Models
    Models --> Gemini
    Models --> Gemma
    Models --> OpenAI

    DesktopEngine --> Shield
    DesktopEngine --> Targets
    Claude --> GeminiDR --> Antigravity --> Graphify

    DesktopEngine --> Safety
    ApiEngine --> CmdSafety
    ApiEngine --> Meter
    ApiEngine --> KillSwitch
    ApiEngine --> LoopGuard

    DesktopEngine --> Project
    ApiEngine --> Project
    Safety --> Audit
    Safety --> Checkpoint
    Meter --> UsageLedger
    CLI --> Report
    CLI -.->|state JSON| Overlay
    Safety -.->|NEEDS_HUMAN| Ntfy
```

## 2. Control Server API Surface (`flowchart`)

`agent/server/app.py` binds to loopback (`127.0.0.1`) without sign-in. Binding off-loopback (Docker, LAN, proxy) requires `HUSH_ACCESS_TOKEN` (`agent/server/security.py`).

```mermaid
flowchart LR
    Client["Dashboard / Script"] --> Check{"Loopback host?"}
    Check -- "Yes" --> Origin["Host & Origin check"]
    Check -- "No" --> Token["HUSH_ACCESS_TOKEN -> HttpOnly session cookie or Bearer"]
    Origin --> RL["RateLimiter (sliding window)"]
    Token --> RL

    RL --> Auth["/api/auth/{status,login,logout}"]
    RL --> Runs["/api/runs, /stop, /pause, /note, /answer, /{id}/events"]
    RL --> Inspect["/api/runs/{id}/{report,replay,verify,artifacts,project,download}"]
    RL --> Frames["/api/runs/{id}/frame.{png,json}"]
    RL --> Config["/api/settings, /secrets, /pipeline, /readiness, /doctor"]
    RL --> Meta["/api/status, /version, /insights, /diagnostics"]
```

## 3. Run Lifecycle and Safety Interrupts (`sequenceDiagram`)

```mermaid
sequenceDiagram
    participant U as User
    participant D as Dashboard / CLI
    participant S as Control Server / Runner
    participant E as Engine (API or Desktop)
    participant G as Safety Gates
    participant M as Model API
    participant A as Audit Chain (audit.jsonl)
    participant N as Overlay / ntfy

    U->>D: Enter idea, set optional --max-calls / --max-tokens
    D->>S: POST /api/runs (or orchestrator.py CLI)
    S->>A: Log run_start (optional genesis seed in audit.seed)

    loop Until finish or exit code 0-9
        E->>G: Check kill switch (Ctrl+Alt+K), failsafe (0,0), pause (Ctrl+Alt+P)
        alt Kill hotkey pressed
            G-->>E: Abort immediately
            E->>A: Log kill
            E-->>D: Exit 3 (EXIT_KILL)
        else Mouse moved to (0,0)
            G-->>E: FailSafeException
            E->>A: Log failsafe_abort
            E-->>D: Exit 2 (EXIT_FAILSAFE)
        else Budget cap at 100%
            G-->>E: UsageMeter limit hit
            E->>A: Log limit
            E-->>D: Exit 9 (EXIT_BUDGET, resumable)
        end

        E->>M: Prompt (+ privacy-shielded screenshot in desktop mode)
        M-->>E: Tool call (default gemini-3.5-flash-lite, fallback gemma-4-26b-a4b-it)
        E->>G: Validate command allowlist / loop breaker (dhash)

        alt Human decision required
            E->>N: Show NEEDS_HUMAN on bar and optional ntfy topic
            N-->>U: Notification with Yes/No or text reply
            U->>N: Reply
            N-->>E: Answer (or timeout -> exit 5)
        end

        E->>A: Append redacted event with prev_hash SHA-256 link
    end

    E->>A: Log finish
    E-->>D: Exit 0 (EXIT_OK) + report + optional replay.html
    U->>D: Click Verify audit (GET /api/runs/{id}/verify)
    D->>A: Recompute SHA-256 chain from genesis hash
    A-->>D: Chain intact / mismatch location
```

## 4. Exit Codes Reference (`agent/core/constants.py`)

| Code | Constant | Trigger |
| --- | --- | --- |
| `0` | `EXIT_OK` | Normal completion |
| `1` | `EXIT_ERROR` | Unhandled error or invalid invocation |
| `2` | `EXIT_FAILSAFE` | Mouse moved to top-left corner `(0, 0)` |
| `3` | `EXIT_KILL` | Global kill hotkey `Ctrl+Alt+K` |
| `4` | `EXIT_MAX_STEPS` | Reached step cap (`MAX_STEPS_DEFAULT = 80`) |
| `5` | `EXIT_MODEL_FAILURE` / `EXIT_HUMAN_TIMEOUT` | Model error or `ask_human()` timed out (`600s` default) |
| `6` | `EXIT_NO_INTERACTIVE_DESKTOP` | No interactive desktop session available |
| `7` | `EXIT_KILLTEST_TIMEOUT` | Kill switch self-test timed out |
| `8` | `EXIT_STUCK` | Loop breaker or progress guard tripped |
| `9` | `EXIT_BUDGET` | `UsageMeter` reached `--max-tokens`, `--max-calls`, or daily cap |

## 5. Honest Architectural Boundaries

- **Operational filter, not an OS sandbox:** `command_safety.py` restricts executables and flags, blocks chaining and sensitive files (`.env`, `.ssh`, `id_rsa`), but allowed tools (`python`, `node`) still execute code with the current user's privileges.
- **Tamper-evident, not tamper-proof:** `audit.jsonl` detects edits via SHA-256 chaining. A local attacker with write access can rewrite the entire chain.
- **Overlay exclusion:** Both overlay windows apply `WDA_EXCLUDEFROMCAPTURE` (`overlay_win32.py`) so the agent does not see or click its own bar on Windows. Helpers degrade to no-ops on non-Windows platforms.
- **Verification state:** Diagrams show the implemented architecture. Physical human-verified desktop runs remain at `0 of 8` (`verification/real_desktop_results.json`).
