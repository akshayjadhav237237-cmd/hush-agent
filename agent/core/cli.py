"""Command line interface and entrypoint orchestration for Hush."""
from __future__ import annotations

import argparse
import os
from collections.abc import Callable
from typing import Any

import core.constants as _constants
from core.constants import (
    DEFAULT_MODEL,
    EXIT_ERROR,
    MAX_STEPS_DEFAULT,
    OPENAI_MODEL,
    PROVIDERS,
    RUNS_DIR,
    resolve_project_dir,
)

EXIT_SUCCESS: int = getattr(_constants, "EXIT_SUCCESS", getattr(_constants, "EXIT_OK", 0))
EXIT_FAILSAFE: int = getattr(_constants, "EXIT_FAILSAFE", 2)
EXIT_KILL: int = getattr(_constants, "EXIT_KILL", 3)
EXIT_MAX_STEPS: int = getattr(_constants, "EXIT_MAX_STEPS", 4)
EXIT_HUMAN_TIMEOUT: int = getattr(_constants, "EXIT_HUMAN_TIMEOUT", getattr(_constants, "EXIT_MODEL_FAILURE", 5))

# Ensure standard exit code aliases exist on core.constants as required by A-018
if not hasattr(_constants, "EXIT_SUCCESS"):
    setattr(_constants, "EXIT_SUCCESS", EXIT_SUCCESS)  # noqa: B010
if not hasattr(_constants, "EXIT_HUMAN_TIMEOUT"):
    setattr(_constants, "EXIT_HUMAN_TIMEOUT", EXIT_HUMAN_TIMEOUT)  # noqa: B010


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
        default="gemma",
        help="Model provider to use for orchestration (default: gemma).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        metavar="MODEL_NAME",
        help="Model name to use for orchestration (defaults to provider default).",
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
        help="Calibrate UI coordinates for Antigravity desktop automation.",
    )
    parser.add_argument(
        "--plan-only",
        action="store_true",
        help="Generate project plan without executing any actions on the desktop.",
    )
    parser.add_argument(
        "--pipeline",
        nargs="?",
        const="default",
        default=None,
        metavar="PATH",
        help="Use a custom stage pipeline JSON (no value = saved config/pipeline.json).",
    )
    parser.add_argument(
        "--selftest",
        nargs="?",
        const="basic",
        default=None,
        metavar="STAGE",
        help="Test real-desktop capabilities one by one: basic, model, chrome, claude, gemini, antigravity, all.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=MAX_STEPS_DEFAULT,
        metavar="N",
        help=f"Maximum orchestrator loop steps before exiting (default: {MAX_STEPS_DEFAULT}).",
    )
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    model_factory: Callable[..., Any] | None = None,
    desktop_factory: Callable[..., Any] | None = None,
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

    model_name = getattr(args, "model", None)
    if not model_name:
        model_name = OPENAI_MODEL if provider == "openai" else DEFAULT_MODEL

    if getattr(args, "doctor", False):
        from core.doctor import run_doctor
        project_dir = resolve_project_dir("real", "")
        repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        verification_dir = os.path.join(repo_root, "verification")
        code, _ = run_doctor(project_dir, verification_dir=verification_dir)
        return int(code)

    if getattr(args, "doctor_ui", False):
        from core.browser_driver import run_doctor_ui
        return int(run_doctor_ui())

    if getattr(args, "calibrate", False):
        from core.antigravity_driver import run_calibration
        return int(run_calibration())

    print(f"PROVIDER: {provider} / {model_name}")

    if getattr(args, "selftest", None):
        from core.selftest import run_selftest
        return int(run_selftest(args.selftest))

    if mode == "real":
        from core.dpi import make_dpi_aware
        print(f"DISPLAY: {make_dpi_aware()}")

    real_workflow = mode == "real" and not getattr(args, "plan_only", False)

    playbook = None
    if mode == "real" and not getattr(args, "pipeline", None):
        args.pipeline = "default"  # real runs always use the browser-driven pipeline
    if getattr(args, "pipeline", None):
        from core.pipeline import PipelineError, build_playbook, load_pipeline, validate_pipeline

        try:
            if args.pipeline == "default":
                pipe = load_pipeline()
            else:
                import json as _json

                with open(args.pipeline, encoding="utf-8") as _f:
                    pipe = validate_pipeline(_json.load(_f))
            playbook = build_playbook(pipe, mode=mode)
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
            f"{playbook or SYSTEM_PLAYBOOK}\n\n"
            f"{build_resume_message(state.idea, arts, state)}"
        )
        audit = AuditLog(
            run_dir, run_id, mode=mode, log_text=args.log_text
        )
        audit.log("resumed", run_id=run_id, step=state.step)
    else:
        idea_text = " ".join(args.idea).strip()
        if not idea_text:
            if args.demo:
                idea_text = "a modern task board application"
            else:
                print("Error: Please provide a project idea or use --resume.")
                return EXIT_ERROR

        from core.audit import AuditLog
        from core.checkpoint import RunState, new_run_id, save_checkpoint
        from core.prompts import build_first_message

        run_id = new_run_id()
        run_dir = os.path.join(RUNS_DIR, run_id)
        os.makedirs(run_dir, exist_ok=True)
        state = RunState(run_id=run_id, idea=idea_text)
        save_checkpoint(run_dir, state)

        if mode == "real":
            from core.artifacts import save_artifact
            from core.prompts import CLAUDE_BOOTSTRAP

            save_artifact(run_dir, "claude_bootstrap", CLAUDE_BOOTSTRAP.format(idea=idea_text))

        first_message = build_first_message(
            idea_text, demo=args.demo, playbook=playbook, browser=(mode == "real")
        )
        audit = AuditLog(
            run_dir, run_id, mode=mode, log_text=args.log_text
        )
        audit.log("run_start", idea=idea_text, mode=mode, provider=provider, model=model_name)

    project_dir = resolve_project_dir(mode, run_dir)

    # Pre-check API keys before initialization when model_factory is not provided
    if model_factory is None:
        if provider == "openai":
            if not os.getenv("OPENAI_API_KEY"):
                print(
                    "Error: OPENAI_API_KEY environment variable is required "
                    "(even in --demo mode, which simulates the desktop environment "
                    "while querying the model). Please set OPENAI_API_KEY and retry."
                )
                return EXIT_ERROR
        elif provider == "gemma":
            if not os.getenv("GEMINI_API_KEY"):
                print(
                    "Error: GEMINI_API_KEY environment variable is required "
                    "(even in --demo mode, which simulates the desktop environment "
                    "while querying the model). Please set GEMINI_API_KEY and retry."
                )
                return EXIT_ERROR

    # Kill Switch
    from core.killswitch import KillSwitch

    kill = KillSwitch()
    if not kill.start():
        audit.log("kill_switch_unavailable")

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
        )

        # Account Switcher
        switcher = None
        if args.account_switch:
            from core.accounts import AccountSwitcher, parse_profiles

            profiles = parse_profiles(os.getenv("HUSH_CHROME_PROFILES"))
            switcher = AccountSwitcher(profiles, audit=audit)
            confirmed = switcher.confirm(
                accepted_flag=args.i_accept_account_switch_terms
            )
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

            desktop = DesktopTools(kill=kill)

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
                model = ModelClient(model_name, tools, audit=audit)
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
            from core.antigravity_driver import AntigravityDriver
            from core.browser_driver import BrowserDriver

            ctx.browser = BrowserDriver(ask_human=notifier.ask_human, audit=audit, kill=kill)
            ctx.antigravity = AntigravityDriver(desktop, ask_human=notifier.ask_human, audit=audit)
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
        return int(exit_code)
    finally:
        kill.stop()
        browser = getattr(ctx, "browser", None) if ctx is not None else None
        if browser:
            try:
                browser.close()
            except Exception:
                pass
