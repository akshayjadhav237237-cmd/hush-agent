"""Command line interface and entrypoint orchestration for Hush."""

from __future__ import annotations

import argparse
import inspect
import os
import signal
import threading
from collections.abc import Callable
from typing import Any

import core.constants as _constants
from core.constants import (
    EXIT_ERROR,
    MAX_STEPS_DEFAULT,
    PROVIDERS,
    RUNS_DIR,
    get_configured_model,
    get_configured_provider,
    get_fallback_model,
    resolve_project_dir,
)

EXIT_SUCCESS: int = getattr(_constants, "EXIT_SUCCESS", getattr(_constants, "EXIT_OK", 0))
EXIT_FAILSAFE: int = getattr(_constants, "EXIT_FAILSAFE", 2)
EXIT_KILL: int = getattr(_constants, "EXIT_KILL", 3)
EXIT_MAX_STEPS: int = getattr(_constants, "EXIT_MAX_STEPS", 4)
EXIT_HUMAN_TIMEOUT: int = getattr(_constants, "EXIT_HUMAN_TIMEOUT", getattr(_constants, "EXIT_MODEL_FAILURE", 5))
EXIT_NO_INTERACTIVE_DESKTOP: int = getattr(_constants, "EXIT_NO_INTERACTIVE_DESKTOP", 6)
EXIT_KILLTEST_TIMEOUT: int = getattr(_constants, "EXIT_KILLTEST_TIMEOUT", 7)
SELFTEST_STAGES: tuple[str, ...] = (
    "basic",
    "model",
    "chrome",
    "claude",
    "gemini",
    "antigravity",
    "killtest",
    "all",
)
_VALID_SELFTEST_STAGES: frozenset[str] = frozenset(SELFTEST_STAGES) | {"killtest_gate"}

# Ensure standard exit code aliases exist on core.constants as required by A-018
if not hasattr(_constants, "EXIT_SUCCESS"):
    setattr(_constants, "EXIT_SUCCESS", EXIT_SUCCESS)  # noqa: B010
if not hasattr(_constants, "EXIT_HUMAN_TIMEOUT"):
    setattr(_constants, "EXIT_HUMAN_TIMEOUT", EXIT_HUMAN_TIMEOUT)  # noqa: B010
if not hasattr(_constants, "EXIT_NO_INTERACTIVE_DESKTOP"):
    _constants.EXIT_NO_INTERACTIVE_DESKTOP = EXIT_NO_INTERACTIVE_DESKTOP
if not hasattr(_constants, "EXIT_KILLTEST_TIMEOUT"):
    _constants.EXIT_KILLTEST_TIMEOUT = EXIT_KILLTEST_TIMEOUT


def _require_interactive_desktop(test_mode: bool = False) -> int | None:
    """Refuse to start real-desktop actions unless running on an interactive Default desktop."""
    from core.desktop_session import (
        allow_non_interactive_for_tests,
        get_desktop_session,
        non_interactive_desktop_hint,
    )

    info = get_desktop_session()
    if info.interactive or allow_non_interactive_for_tests(test_mode=test_mode):
        return None
    print(f"Error: {non_interactive_desktop_hint(info.desktop_name)}")
    return EXIT_NO_INTERACTIVE_DESKTOP


_MISSING_KEY_ERRORS: dict[str, str] = {
    "openai": (
        "Error: OPENAI_API_KEY environment variable is required "
        "(even in --demo mode, which simulates the desktop environment while querying the model). "
        "Please set OPENAI_API_KEY and retry."
    ),
    "gemma": (
        "Error: GEMINI_API_KEY environment variable is required "
        "(even in --demo mode, which simulates the desktop environment while querying the model). "
        "Please set GEMINI_API_KEY and retry."
    ),
}
_PROVIDER_KEY_ENV: dict[str, str] = {"openai": "OPENAI_API_KEY", "gemma": "GEMINI_API_KEY"}


def _missing_api_key_error(provider: str) -> str | None:
    """The fixed error text to print when the chosen provider has no API key set (None when it is fine)."""
    env_name = _PROVIDER_KEY_ENV.get(provider)
    if env_name is None or os.getenv(env_name):
        return None
    return _MISSING_KEY_ERRORS[provider]


def _run_diagnostic_with_kill(action_name: str, fn: Callable[[Any], int]) -> int:
    """Execute a diagnostic routine with an active KillSwitch and clean teardown."""
    from core.killswitch import KillSwitch, is_failsafe, is_killed

    diag_kill = KillSwitch()
    diag_kill.start()
    try:
        code = int(fn(diag_kill))
    except BaseException as exc:
        if is_failsafe(exc):
            print(f"Aborting {action_name}: mouse-corner failsafe triggered.")
            return EXIT_FAILSAFE
        raise
    finally:
        diag_kill.stop()

    if is_killed(diag_kill) or code == EXIT_KILL:
        print(f"Aborting {action_name}: kill switch triggered.")
        return EXIT_KILL if code in (0, EXIT_KILL) else code
    return code


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        prog="orchestrator.py",
        description="Hush: autonomous Windows desktop orchestrator built with Gemma 4.",
    )
    parser.add_argument(
        "idea",
        nargs="*",
        help="Description of the project/app to build autonomously.",
    )
    parser.add_argument(
        "--resume",
        nargs="?",
        const="latest",
        default=None,
        metavar="RUN_ID",
        help="Resume an interrupted run (defaults to latest run if no ID specified).",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Simulate desktop environment; still requires GEMINI_API_KEY for model inference.",
    )
    parser.add_argument(
        "--demo-limit",
        action="store_true",
        help="Trigger a simulated usage limit during demo mode.",
    )
    parser.add_argument(
        "--demo-answer",
        type=str,
        default=None,
        metavar="TEXT",
        help="Pre-configured human answer for NEEDS_HUMAN prompt in demo mode.",
    )
    parser.add_argument(
        "--account-switch",
        action="store_true",
        help="Enable switching between Chrome profiles upon reaching usage limits.",
    )
    parser.add_argument(
        "--i-accept-account-switch-terms",
        action="store_true",
        help="Acknowledge caution terms and risks for automated Chrome account switching.",
    )
    parser.add_argument(
        "--log-text",
        action="store_true",
        help="Include raw paste/clipboard text in audit logs instead of hash/length.",
    )
    parser.add_argument(
        "--provider",
        choices=PROVIDERS,
        default=None,
        help="Model provider to use for orchestration (default: gemma; env: HUSH_PROVIDER).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        metavar="MODEL_NAME",
        help="Model name to use for orchestration (defaults to provider default; env: GEMMA_MODEL / OPENAI_MODEL / HUSH_MODEL).",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        help="Run environment and capability diagnostics for real desktop automation.",
    )
    parser.add_argument(
        "--doctor-ui",
        action="store_true",
        help="Test Claude and Gemini web selectors live in Chrome over CDP.",
    )
    parser.add_argument(
        "--calibrate",
        action="store_true",
        help="Interactively calibrate UI coordinates for Antigravity desktop automation.",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="Generate a dry-run execution plan without executing desktop or browser actions.",
    )
    parser.add_argument(
        "--pipeline",
        nargs="?",
        const="default",
        default=None,
        metavar="PATH",
        help="Use a custom stage pipeline JSON (no value = user config/pipeline.json or default config/pipeline.default.json).",
    )
    parser.add_argument(
        "--selftest",
        nargs="?",
        const="basic",
        default=None,
        choices=SELFTEST_STAGES,
        metavar="STAGE",
        help=(
            "Run opt-in desktop capability self-tests by stage "
            "(basic, model, chrome, claude, gemini, antigravity, killtest [gate], or all; default: basic)."
        ),
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="Run Claude and Gemini in a hidden (headless) browser and minimize Antigravity so you can keep working.",
    )
    parser.add_argument(
        "--login",
        action="store_true",
        help="Open a visible Chrome window to log in to Claude and Gemini once (needed before --background).",
    )
    parser.add_argument(
        "--engine",
        choices=("desktop", "api"),
        default="desktop",
        help="desktop = drive Claude, Gemini and Antigravity; api = build with the official model API only "
        "(no desktop or browser).",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=MAX_STEPS_DEFAULT,
        metavar="N",
        help=f"Maximum orchestrator loop steps before exiting (default: {MAX_STEPS_DEFAULT}).",
    )
    args = parser.parse_args(argv)
    if args.provider is None:
        args.provider = get_configured_provider()
    if getattr(args, "selftest", None) == "killtest" and getattr(args, "idea", None) == ["gate"]:
        args.selftest = "killtest_gate"
        args.idea = []
    return args


def main(
    argv: list[str] | None = None,
    *,
    model_factory: Callable[..., Any] | None = None,
    desktop_factory: Callable[..., Any] | None = None,
    test_mode: bool = False,
) -> int:
    """Execute Hush orchestrator with parsed CLI arguments and dependency factories."""
    try:
        args = parse_args(argv)
    except SystemExit as exc:
        if exc.code == 0:
            raise
        return EXIT_ERROR

    mode = "demo" if args.demo else "real"
    provider = getattr(args, "provider", "gemma")

    if provider not in PROVIDERS:
        print(f"Error: Unknown provider '{provider}'. Supported providers: {', '.join(PROVIDERS)}")
        return EXIT_ERROR

    selftest_stage = getattr(args, "selftest", None)
    if selftest_stage == "killtest" and getattr(args, "idea", None):
        if len(args.idea) > 1 or args.idea[0] != "gate":
            print(
                f"Error: Unknown --selftest killtest subcommand '{' '.join(args.idea)}'. "
                "Use '--selftest killtest' or '--selftest killtest gate'."
            )
            return EXIT_ERROR
    if selftest_stage is not None and selftest_stage not in _VALID_SELFTEST_STAGES:
        print(f"Error: Unknown --selftest stage '{selftest_stage}'. Choose from: {', '.join(SELFTEST_STAGES)}")
        return EXIT_ERROR

    diag_flags = [
        name
        for name, active in (
            ("--doctor", bool(getattr(args, "doctor", False))),
            ("--doctor-ui", bool(getattr(args, "doctor_ui", False))),
            ("--calibrate", bool(getattr(args, "calibrate", False))),
            ("--login", bool(getattr(args, "login", False))),
            ("--selftest", selftest_stage is not None),
        )
        if active
    ]
    if len(diag_flags) > 1:
        print(f"Error: Conflicting diagnostic flags cannot be combined: {', '.join(diag_flags)}")
        return EXIT_ERROR

    if diag_flags:
        conflicts = [
            name
            for name, active in (
                ("--demo", bool(getattr(args, "demo", False))),
                ("--resume", getattr(args, "resume", None) is not None),
                ("--plan-only", bool(getattr(args, "plan_only", False))),
                ("--account-switch", bool(getattr(args, "account_switch", False))),
            )
            if active
        ]
        if conflicts:
            print(f"Error: {diag_flags[0]} cannot be combined with {', '.join(conflicts)}.")
            return EXIT_ERROR

    max_steps = getattr(args, "max_steps", MAX_STEPS_DEFAULT)
    if not isinstance(max_steps, int) or isinstance(max_steps, bool) or max_steps <= 0:
        print("Error: --max-steps must be a positive integer.")
        return EXIT_ERROR

    plan_only = bool(getattr(args, "plan_only", False))
    real_workflow = mode == "real" and not plan_only

    if getattr(args, "account_switch", False) and real_workflow:
        print(
            "Error: --account-switch cannot be combined with a real CDP browser session; "
            "use --demo or --plan-only, or manage accounts inside the dedicated Hush Chrome window."
        )
        return EXIT_ERROR

    model_name = get_configured_model(provider, getattr(args, "model", None))

    if getattr(args, "doctor", False):
        from core.doctor import run_doctor
        from core.dpi import make_dpi_aware

        print(f"DISPLAY: {make_dpi_aware()}")
        project_dir = resolve_project_dir("real", "")
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        verification_dir = os.path.join(repo_root, "verification")
        doc_kwargs: dict[str, Any] = {"verification_dir": verification_dir}
        try:
            doc_params = inspect.signature(run_doctor).parameters
            if "provider" in doc_params:
                doc_kwargs["provider"] = provider
            if "model_name" in doc_params:
                doc_kwargs["model_name"] = model_name
        except (TypeError, ValueError):
            pass
        code, _ = run_doctor(project_dir, **doc_kwargs)
        return int(code)

    if getattr(args, "doctor_ui", False):
        from core.browser_driver import run_doctor_ui
        from core.dpi import make_dpi_aware

        print(f"DISPLAY: {make_dpi_aware()}")
        return int(run_doctor_ui())

    if getattr(args, "login", False):
        from core.browser_driver import run_login

        return int(run_login())

    if getattr(args, "calibrate", False):
        blocked = _require_interactive_desktop(test_mode=test_mode)
        if blocked is not None:
            return blocked

        from core.antigravity_driver import run_calibration
        from core.dpi import make_dpi_aware

        print(f"DISPLAY: {make_dpi_aware()}")
        return _run_diagnostic_with_kill("calibration", lambda k: run_calibration(kill=k))

    print(f"PROVIDER: {provider} / {model_name}")

    if selftest_stage is not None:
        if selftest_stage not in ("basic", "model"):
            blocked = _require_interactive_desktop(test_mode=test_mode)
            if blocked is not None:
                return blocked

        from core.dpi import make_dpi_aware
        from core.selftest import run_selftest

        print(f"DISPLAY: {make_dpi_aware()}")
        st_kwargs: dict[str, Any] = {}
        try:
            if "model_name" in inspect.signature(run_selftest).parameters and getattr(args, "model", None):
                st_kwargs["model_name"] = model_name
        except (TypeError, ValueError):
            pass
        return _run_diagnostic_with_kill("self-test", lambda k: run_selftest(selftest_stage, kill=k, **st_kwargs))

    if getattr(args, "engine", "desktop") == "api":
        if args.demo or getattr(args, "background", False) or getattr(args, "pipeline", None):
            print("Note: --demo, --background and --pipeline do not apply to --engine api and are ignored.")
        from core.api_engine import run_api_engine

        return run_api_engine(args, provider, model_name, model_factory)

    if real_workflow:
        blocked = _require_interactive_desktop(test_mode=test_mode)
        if blocked is not None:
            return blocked

    if mode == "real":
        from core.dpi import make_dpi_aware

        print(f"DISPLAY: {make_dpi_aware()}")

    playbook = None
    if real_workflow and not getattr(args, "pipeline", None):
        args.pipeline = "default"  # real browser workflows use the browser-driven pipeline
    if getattr(args, "pipeline", None):
        from core.pipeline import PipelineError, build_playbook, load_pipeline

        try:
            pipe = load_pipeline() if args.pipeline == "default" else load_pipeline(args.pipeline)
            playbook_mode = "real" if real_workflow else "demo"
            from core.pipeline import PIPELINE_PATH, pipeline_notices

            for note in pipeline_notices(pipe, real_workflow, os.path.lexists(PIPELINE_PATH)):
                print(note)
            playbook = build_playbook(pipe, mode=playbook_mode)
        except (PipelineError, OSError, ValueError) as exc:
            print(f"Error: invalid pipeline: {exc}")
            return EXIT_ERROR

    if args.resume:
        from core.artifacts import build_resume_message, list_artifacts
        from core.audit import AuditLog
        from core.checkpoint import latest_run, load_checkpoint
        from core.prompts import SYSTEM_PLAYBOOK

        target = args.resume
        run_id = latest_run(RUNS_DIR) if target == "latest" else target
        if not run_id:
            print("Error: No saved run found to resume.")
            return EXIT_ERROR

        run_dir = os.path.join(RUNS_DIR, run_id)
        state = load_checkpoint(run_dir)
        if not state:
            print(f"Error: Checkpoint missing for run {run_id}")
            return EXIT_ERROR

        arts = list_artifacts(run_dir)
        first_message = (
            f"{playbook or SYSTEM_PLAYBOOK}\n\n{build_resume_message(state.idea, arts, state, browser=real_workflow)}"
        )
        audit = AuditLog(run_dir, run_id, mode=mode, log_text=args.log_text)
        audit.log("resumed", run_id=run_id, step=state.step)
    else:
        idea_text = " ".join(args.idea).strip()
        if not idea_text:
            if args.demo:
                idea_text = "a modern task board application"
            else:
                print("Error: Please provide a project idea or use --resume.")
                return EXIT_ERROR

        # Check the key before anything is written, so a missing key does not leave an empty run folder behind.
        if model_factory is None:
            key_error = _missing_api_key_error(provider)
            if key_error:
                print(key_error)
                return EXIT_ERROR

        from core.audit import AuditLog, generate_genesis_seed
        from core.checkpoint import RunState, new_run_id, save_checkpoint
        from core.prompts import build_first_message

        run_id = new_run_id()
        run_dir = os.path.join(RUNS_DIR, run_id)
        os.makedirs(run_dir, exist_ok=True)
        state = RunState(run_id=run_id, idea=idea_text)
        save_checkpoint(run_dir, state)

        if real_workflow:
            from core.artifacts import save_artifact
            from core.prompts import CLAUDE_BOOTSTRAP

            save_artifact(run_dir, "claude_bootstrap", CLAUDE_BOOTSTRAP.format(idea=idea_text))

        first_message = build_first_message(idea_text, demo=args.demo, playbook=playbook, browser=real_workflow)
        genesis_seed = generate_genesis_seed()
        audit = AuditLog(
            run_dir,
            run_id,
            mode=mode,
            log_text=args.log_text,
            genesis_seed=genesis_seed,
        )
        audit.log("run_start", idea=idea_text, mode=mode, provider=provider, model=model_name)

    project_dir = resolve_project_dir(mode, run_dir)

    # Pre-check API keys before initialization when model_factory is not provided
    if model_factory is None:
        key_error = _missing_api_key_error(provider)
        if key_error:
            print(key_error)
            return EXIT_ERROR

    # Kill Switch
    from core.killswitch import KillSwitch

    kill = KillSwitch()
    if not kill.start():
        audit.log("kill_switch_unavailable")

    prev_sig_handlers: list[tuple[int, Any]] = []
    if threading.current_thread() is threading.main_thread():

        def _on_stop_signal(_signum: int, _frame: Any) -> None:
            kill.trigger()

        for sig_name in ("SIGBREAK", "SIGTERM"):
            sig_num = getattr(signal, sig_name, None)
            if sig_num is not None:
                try:
                    prev = signal.getsignal(sig_num)
                    signal.signal(sig_num, _on_stop_signal)
                    prev_sig_handlers.append((sig_num, prev))
                except (ValueError, OSError):
                    pass

    ctx = None
    try:
        # Loop Breaker
        from core.loopbreaker import LoopBreaker

        breaker = LoopBreaker()

        # Notifier
        from core.notify import Notifier

        auto_answer = args.demo_answer if args.demo else None
        notifier = Notifier(
            topic=os.getenv("NTFY_TOPIC"),
            auto_answer=auto_answer,
            audit=audit,
            kill=kill,
        )

        # Account Switcher
        switcher = None
        if args.account_switch:
            from core.accounts import AccountSwitcher, parse_profiles

            profiles = parse_profiles(os.getenv("HUSH_CHROME_PROFILES"))
            switcher = AccountSwitcher(profiles, audit=audit)
            confirmed = switcher.confirm(accepted_flag=args.i_accept_account_switch_terms)
            if not confirmed:
                print("Account switching terms declined.")
                return EXIT_ERROR
            can_sw, reason = switcher.can_switch()
            if not can_sw:
                print(f"Account switching unavailable: {reason}")
                return EXIT_ERROR

        # Desktop
        if desktop_factory:
            desktop = desktop_factory(project_dir=project_dir)
        elif args.demo:
            print(f"DEMO MODE: simulated desktop, real {provider} calls")
            from core.demo.world import DemoWorld

            desktop = DemoWorld(
                project_dir=project_dir,
                limit_scenario=args.demo_limit,
                human_answer=args.demo_answer,
            )
        else:
            from core.desktop_tools import DesktopTools

            desktop = DesktopTools(kill=kill, enforce_escalation=real_workflow)

        # Tools Schema & Model
        from core.tool_schema import build_tools

        tools = build_tools(switch_enabled=(switcher is not None), browser_enabled=real_workflow)

        if model_factory:
            try:
                model = model_factory(provider=provider, model=model_name, tools=tools, audit=audit)
            except TypeError:
                model = model_factory(tools=tools, audit=audit)
        elif provider == "openai":
            from core.openai_client import OpenAIModelClient

            try:
                model = OpenAIModelClient(model_name, tools, audit=audit)
            except ValueError:
                print(
                    "Error: OPENAI_API_KEY environment variable is required "
                    "(even in --demo mode, which simulates the desktop environment "
                    "while querying the model). Please set OPENAI_API_KEY and retry."
                )
                return EXIT_ERROR
        elif provider == "gemma":
            from core.model_client import ModelClient

            try:
                model = ModelClient(model_name, tools, audit=audit, fallback_model=get_fallback_model())
            except ValueError:
                print(
                    "Error: GEMINI_API_KEY environment variable is required "
                    "(even in --demo mode, which simulates the desktop environment "
                    "while querying the model). Please set GEMINI_API_KEY and retry."
                )
                return EXIT_ERROR
        else:
            print(f"Error: Unknown provider '{provider}'. Supported providers: {', '.join(PROVIDERS)}")
            return EXIT_ERROR

        # Context & Registry
        from core.tool_registry import build_registry
        from core.types import RunContext

        ctx = RunContext(
            run_id=run_id,
            run_dir=run_dir,
            project_dir=project_dir,
            mode=mode,
            audit=audit,
            kill=kill,
            breaker=breaker,
            notifier=notifier,
            switcher=switcher,
            state=state,
            max_steps=args.max_steps,
            log_text=args.log_text,
            plan_only=getattr(args, "plan_only", False),
        )
        if real_workflow:
            import inspect as _inspect

            from core.antigravity_driver import AntigravityDriver
            from core.browser_driver import BrowserDriver

            ctx.browser = BrowserDriver(
                ask_human=notifier.ask_human,
                audit=audit,
                kill=kill,
                background=bool(getattr(args, "background", False)),
                frame_dir=run_dir,
            )
            ag_kwargs: dict[str, Any] = {
                "ask_human": notifier.ask_human,
                "audit": audit,
            }
            try:
                sig = _inspect.signature(AntigravityDriver)
                takes_any = any(p.kind == _inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
                if "kill" in sig.parameters or takes_any:
                    ag_kwargs["kill"] = kill
                if "background" in sig.parameters or takes_any:
                    ag_kwargs["background"] = bool(getattr(args, "background", False))
            except (ValueError, TypeError):
                ag_kwargs["kill"] = kill
            ctx.antigravity = AntigravityDriver(desktop, **ag_kwargs)
        registry = build_registry(ctx, desktop)

        # Run loop
        from core.loop import run_loop

        exit_code = run_loop(
            ctx,
            desktop,
            registry,
            model,
            first_message,
            start_step=state.step,
        )
        from core.run_report import write_report

        report_path = write_report(run_dir, int(exit_code), idea=getattr(state, "idea", ""))
        if report_path:
            print(f"Run report: {report_path}")
        return int(exit_code)
    finally:
        for sig_num, prev in prev_sig_handlers:
            try:
                signal.signal(sig_num, prev)
            except (ValueError, OSError):
                pass
        kill.stop()
        browser = getattr(ctx, "browser", None) if ctx is not None else None
        if browser:
            try:
                browser.close()
            except Exception:
                pass
        ag_driver = getattr(ctx, "antigravity", None) if ctx is not None else None
        if ag_driver is not None and hasattr(ag_driver, "close"):
            try:
                ag_driver.close()
            except Exception:
                pass
