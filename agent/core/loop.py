"""Main execution loop orchestrating model interactions, tools, and safety gates."""

from __future__ import annotations

import inspect
import time
from typing import TYPE_CHECKING, Any

from core import control_files
from core.audit import redact
from core.checkpoint import save_checkpoint
from core.constants import (
    EXIT_BUDGET,
    EXIT_FAILSAFE,
    EXIT_HUMAN_TIMEOUT,
    EXIT_KILL,
    EXIT_MAX_STEPS,
    EXIT_MODEL_FAILURE,
    EXIT_OK,
    EXIT_STUCK,
    KEEP_SCREENSHOTS,
)
from core.frames import save_frame
from core.killswitch import is_failsafe
from core.loopbreaker import action_kind, dhash
from core.model_client import ModelUnavailable
from core.notify import HumanGateHalt, is_aborted_reply, is_denied_or_aborted
from core.progress_guard import PROGRESS_TOOLS, ProgressGuard, Verdict, is_failure, project_signature
from core.retry import is_non_retryable_error, is_retryable_error
from core.vision import png_part, strip_old_images

if TYPE_CHECKING:
    from core.types import Desktop, RunContext, ToolFunc

CONTINUE_NUDGE: str = "Please continue with a tool call or call finish."

DETERMINISTIC_TOOL_ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    FileNotFoundError,
    PermissionError,
    AttributeError,
    NotImplementedError,
    ZeroDivisionError,
)


def is_deterministic_tool_error(exc: BaseException) -> bool:
    """Return True if exception is a deterministic local Python error that must never be retried."""
    if isinstance(exc, DETERMINISTIC_TOOL_ERRORS):
        return True
    return is_non_retryable_error(exc)


def format_tool_error(tool_name: str, exc: BaseException) -> str:
    """Format human-readable tool execution error ending with guidance on what to do next."""
    msg = redact(str(exc))
    hint = "What to do next: "
    lower = msg.lower()
    if "timeout" in lower:
        hint += "Retry the action with a longer wait, or check if the target app is responding."
    elif "not found" in lower or "cannot find" in lower or "no such" in lower:
        hint += "Take a screenshot to locate the target or verify the window/element title."
    elif "permission" in lower or "access denied" in lower:
        hint += "Ask the human operator to grant required permissions."
    else:
        hint += "Take a screenshot to inspect current state and try an alternative approach."
    return f"ERROR in {tool_name}: {msg}. {hint}"


def validate_finish(ctx: RunContext, tool_args: dict[str, Any]) -> tuple[bool, str]:
    """Validate status and preconditions before allowing finish tool to exit."""
    summary = str(tool_args.get("summary", "")).strip()
    if not summary:
        return False, "Finish rejected: 'summary' is required and cannot be empty."

    status = tool_args.get("status")
    if status is not None and str(status).lower() not in (
        "success",
        "ok",
        "completed",
        "done",
        "true",
    ):
        return False, f"Finish rejected: invalid status '{status}'. Expected successful completion."

    validator = getattr(ctx, "finish_validator", None)
    if callable(validator):
        res = validator(ctx, tool_args)
        if isinstance(res, tuple):
            valid, reason = res
            if not valid:
                return False, f"Finish rejected: preconditions not met ({reason})."
        elif res is False:
            return False, "Finish rejected: preconditions not met."

    return True, ""


def _infer_phase(tool_name: str, tool_args: dict[str, Any]) -> str | None:
    """Infer high-level workflow phase ('research', 'plan', 'build') from a tool call."""
    artifact_name = str(tool_args.get("artifact_name") or tool_args.get("name") or "").lower()

    if tool_name in (
        "antigravity_open_workspace",
        "antigravity_send_artifact",
        "antigravity_wait_done",
        "snapshot_project",
        "run_cmd",
        "graph_build",
        "graph_update",
        "graph_report",
        "graph_query",
        "graph_explain",
        "graph_path",
    ):
        return "build"

    if tool_name == "paste_text":
        text_low = str(tool_args.get("text") or "").lower()
        if (
            "plan" in artifact_name
            or "build prompt" in text_low
            or "research report" in text_low
            or "plan" in text_low
        ):
            return "plan"
        if (
            "claude_bootstrap" in artifact_name
            or "research_prompt" in artifact_name
            or "bootstrap" in text_low
            or "research" in text_low
        ):
            return "research"
        if "build" in artifact_name or "build" in text_low:
            return "build"
        return None

    if tool_name == "browser_select_mode":
        mode = str(tool_args.get("mode", "")).lower()
        if "deep" in mode or "research" in mode:
            return "research"
        return None

    if tool_name in (
        "save_artifact",
        "paste_artifact",
        "browser_send_artifact",
        "browser_get_reply",
    ):
        if "claude_bootstrap" in artifact_name or "research_prompt" in artifact_name:
            return "research"
        if "research_report" in artifact_name or "research" in artifact_name:
            if tool_name in ("paste_artifact", "browser_send_artifact"):
                return "plan"
            return "research"
        if "plan" in artifact_name:
            return "plan"
        if "build_prompt" in artifact_name:
            if tool_name in ("save_artifact", "browser_get_reply"):
                return "plan"
            return "build"
        if "build_report" in artifact_name:
            if tool_name in ("paste_artifact", "browser_send_artifact"):
                return "plan"
            return "build"
        if "build" in artifact_name:
            return "build"
        return None

    if tool_name == "browser_send_prompt":
        app = str(tool_args.get("app", "")).lower()
        prompt_low = str(tool_args.get("prompt", "")).lower()
        if app == "gemini" or "research" in prompt_low or "bootstrap" in prompt_low:
            return "research"
        if "build prompt" in prompt_low or "plan" in prompt_low:
            return "plan"
        if "build" in prompt_low:
            return "build"
        return None

    if tool_name == "open_url" and "research" in artifact_name:
        return "research"

    return None


MAX_AUTO_RECOVERIES = 4
_POLLING_TOOLS = frozenset({"screenshot", "wait"})


def _auto_loop_recovery(
    ctx: RunContext,
    desktop: Any,
    reason: str,
    response_parts: list[Any],
    types: Any,
    *,
    with_screenshot: bool,
) -> bool:
    """Answer a loop-breaker alert without bothering the person: attach a fresh screenshot and a nudge.

    Returns False once the automatic answers for this stretch are used up, so the caller asks the person.
    """
    used = getattr(ctx.breaker, "auto_recoveries", 0)
    if not isinstance(used, int) or used >= MAX_AUTO_RECOVERIES:
        return False
    ctx.breaker.auto_recoveries = used + 1
    if ctx.audit:
        ctx.audit.log("loop_auto_recovery", reason=reason[:200], attempt=used + 1)
    print(f"  [auto] Repeating steps detected; taking a fresh screenshot and trying something else ({used + 1}).")
    if with_screenshot:
        try:
            response_parts.append(png_part(desktop.screenshot_png()))
        except Exception as exc:
            if is_failsafe(exc):
                raise
    response_parts.append(
        types.Part.from_text(
            text=(
                f"AUTOMATIC NOTE (nobody was asked): you are repeating yourself ({reason}) A fresh screenshot is "
                "attached; look at it before acting. Do NOT repeat the same action. If you are waiting for a long "
                "task (Gemini Deep Research can take 20-40 minutes), do not poll with wait and screenshot: call "
                "browser_wait_done, which waits, clicks 'Start research' and reloads a stuck tab by itself. If a "
                "button such as 'Start research' is visible, click it. Otherwise pick a different action, and call "
                "notify_human only if the task truly needs the person."
            )
        )
    )
    ctx.breaker.reset()
    return True


def _handle_guard(ctx: RunContext, verdict: Verdict, step: int, contents: list[Any], types: Any) -> int | None:
    """Act on a ProgressGuard verdict: ask the human for help, or stop the run.

    Returns an exit code when the run must end, otherwise ``None``.
    """
    if verdict.ok:
        return None
    if ctx.audit:
        ctx.audit.log("gate", trigger="progress_guard", action=verdict.action, reason=verdict.reason[:200])
    if verdict.action == "abort":
        if ctx.audit:
            ctx.audit.log("stuck", step=step, reason=verdict.reason[:200])
        print(f"STOPPED: the agent is stuck. {verdict.reason}")
        return EXIT_STUCK
    reply = ctx.notifier.ask_human(f"The agent seems stuck: {verdict.reason} How should I proceed?")
    if is_denied_or_aborted(reply):
        aborted = is_aborted_reply(reply)
        if ctx.audit:
            ctx.audit.log("gate_halt", step=step, tool="progress_guard", reason=reply[:200], aborted=aborted)
        return EXIT_KILL if aborted else EXIT_HUMAN_TIMEOUT
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=f"Human note: {reply}")]))
    return None


def _publish(ctx: RunContext, method: str, *args: Any, **kwargs: Any) -> None:
    """Tell the overlay what is happening. A view must never change how a run behaves, so errors are dropped."""
    status = getattr(ctx, "status", None)
    if status is None:
        return
    try:
        getattr(status, method)(*args, **kwargs)
    except Exception:  # noqa: BLE001
        pass


def _honour_controls(ctx: RunContext, step: int, contents: list[Any], types: Any) -> int | None:
    """Pause while the human asked for it, then deliver queued notes. Returns an exit code only on kill."""
    if control_files.is_paused(ctx.run_dir):
        if ctx.audit:
            ctx.audit.log("paused", step=step)
        _publish(ctx, "update", status="Paused. You are in control.", tool="", kind="paused", paused=True)
        while control_files.is_paused(ctx.run_dir):
            if ctx.kill.is_set():
                if ctx.audit:
                    ctx.audit.log("kill", step=step)
                return EXIT_KILL
            time.sleep(0.5)
        if ctx.audit:
            ctx.audit.log("resumed_from_pause", step=step)
        _publish(ctx, "update", status="Back to work", kind="move", paused=False)
        contents.append(
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text=(
                            "The human paused you and may have used the mouse and keyboard. Windows, tabs and "
                            "focus may have changed. Take a fresh screenshot and check the screen before acting."
                        )
                    )
                ],
            )
        )
    for note in control_files.pop_notes(ctx.run_dir):
        if ctx.audit:
            ctx.audit.log("human_note", step=step, text=note)
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=f"Human note (follow it unless it is unsafe): {note}")],
            )
        )
    return None


def run_loop(
    ctx: RunContext,
    desktop: Desktop,
    registry: dict[str, ToolFunc],
    model: Any,
    first_message: str,
    start_step: int = 0,
) -> int:
    """Execute the orchestrator loop, managing steps, safety, and dispatching.

    A mouse-corner fail-safe can fire anywhere (while asking the human, while waiting, between tool calls), so it is
    turned into exit code 2 here, in one place, instead of escaping as a crash.
    """
    try:
        return _run_loop(ctx, desktop, registry, model, first_message, start_step)
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)) or not is_failsafe(exc):
            raise
        if ctx.audit:
            ctx.audit.log("failsafe_abort")
        print("FailSafe aborted by user moving mouse to corner.")
        return EXIT_FAILSAFE


def _run_loop(
    ctx: RunContext,
    desktop: Desktop,
    registry: dict[str, ToolFunc],
    model: Any,
    first_message: str,
    start_step: int = 0,
) -> int:
    from google.genai import types

    contents: list[Any] = [types.Content(role="user", parts=[types.Part.from_text(text=first_message)])]
    previous_tool: str = ""
    tool_history: list[tuple[str, str]] = []
    guard = ProgressGuard()

    for step in range(start_step, ctx.max_steps):
        # 1. Responsive kill switch check before step starts
        if ctx.kill.is_set():
            if ctx.audit:
                ctx.audit.log("kill", step=step)
            return EXIT_KILL

        # 1b. Dashboard controls: wait while paused, then pass on anything the human typed
        stop = _honour_controls(ctx, step, contents, types)
        if stop is not None:
            return stop

        # 2. Model generation with ModelUnavailable escalation
        _publish(ctx, "update", status="Thinking about the next step", tool="", kind="think", step=step)
        content = None
        try:
            content = model.generate(contents)
        except ModelUnavailable as exc:
            save_checkpoint(ctx.run_dir, ctx.state)
            if is_non_retryable_error(exc):
                notify_fn = registry.get("notify_human", ctx.notifier.ask_human)
                notify_reply: str | None = None
                try:
                    notify_reply = notify_fn(f"Non-retryable model error: {exc}")
                except HumanGateHalt as gate_exc:
                    if ctx.audit:
                        ctx.audit.log(
                            "gate_halt",
                            step=step,
                            reason=gate_exc.reply[:200],
                            aborted=gate_exc.aborted,
                        )
                    if gate_exc.aborted:
                        return EXIT_KILL
                if is_aborted_reply(notify_reply):
                    return EXIT_KILL
                if ctx.audit:
                    ctx.audit.log("model_failure", step=step, error=str(exc))
                return EXIT_MODEL_FAILURE

            recovered = False
            for _ in range(3):
                reply = ctx.notifier.ask_human(f"Model generation failed: {exc}. Press Enter to retry or advise.")
                if is_denied_or_aborted(reply):
                    aborted = is_aborted_reply(reply)
                    if ctx.audit:
                        ctx.audit.log(
                            "gate_halt",
                            step=step,
                            reason=reply[:200],
                            aborted=aborted,
                        )
                    return EXIT_KILL if aborted else EXIT_HUMAN_TIMEOUT
                try:
                    content = model.generate(contents)
                    recovered = True
                    break
                except ModelUnavailable:
                    continue

            if not recovered or content is None:
                if ctx.audit:
                    ctx.audit.log("model_failure", step=step, error=str(exc))
                return EXIT_MODEL_FAILURE

        contents.append(content)

        # 3. Audit text parts emitted by model with usage fields
        usage = getattr(model, "last_usage", None)
        text_parts = [p.text for p in getattr(content, "parts", []) if getattr(p, "text", None)]
        if text_parts:
            for idx, text in enumerate(text_parts):
                log_kwargs: dict[str, Any] = {"text": text}
                if idx == 0 and usage:
                    if "prompt_tokens" in usage:
                        log_kwargs["prompt_tokens"] = usage["prompt_tokens"]
                    if "completion_tokens" in usage:
                        log_kwargs["completion_tokens"] = usage["completion_tokens"]
                if ctx.audit:
                    ctx.audit.log("model_text", **log_kwargs)
        elif usage and ctx.audit:
            log_kwargs = {"text": ""}
            if "prompt_tokens" in usage:
                log_kwargs["prompt_tokens"] = usage["prompt_tokens"]
            if "completion_tokens" in usage:
                log_kwargs["completion_tokens"] = usage["completion_tokens"]
            ctx.audit.log("model_text", **log_kwargs)

        # 3b. Count the call against the usage meter: show it, warn near a cap, stop cleanly at the cap
        meter = ctx.usage
        if meter is not None:
            meter.record(usage)
            _publish(ctx, "set_usage", meter.snapshot())
            heads_up = meter.warning()
            if heads_up:
                print(heads_up)
                if ctx.audit:
                    ctx.audit.log("budget_warning", step=step, message=heads_up)
            over = meter.exceeded()
            if over:
                print(f"STOPPED: {over} Resume later with --resume latest.")
                if ctx.audit:
                    ctx.audit.log("budget_exceeded", step=step, reason=over)
                return EXIT_BUDGET

        # 4. Extract function calls
        calls = [
            p.function_call for p in getattr(content, "parts", []) if getattr(p, "function_call", None) is not None
        ]

        if not calls:
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=CONTINUE_NUDGE)],
                )
            )
            ctx.state.step = step + 1
            save_checkpoint(ctx.run_dir, ctx.state)
            if ctx.audit:
                ctx.audit.log("checkpoint", step=ctx.state.step)
            strip_old_images(contents, keep=KEEP_SCREENSHOTS)
            stop = _handle_guard(ctx, guard.idle_turn(), step, contents, types)
            if stop is not None:
                return stop
            continue

        # Check plan_only dry-run mode
        if getattr(ctx, "plan_only", False):
            print("\n--- PLAN-ONLY DRY RUN ---")
            for t in text_parts:
                print(t)
            if calls:
                print("\nIntended tool calls:")
                for c in calls:
                    print(f"- {getattr(c, 'name', '')}({getattr(c, 'args', {})})")
            print("-------------------------\n")
            if ctx.audit:
                ctx.audit.log("plan_only_complete", plan="\n".join(text_parts))
            return EXIT_OK

        # 5. Dispatch function calls
        response_parts: list[Any] = []
        for call in calls:
            tool_name = getattr(call, "name", "")
            raw_args = getattr(call, "args", {}) or {}
            tool_args = dict(raw_args)

            # Update phase state machine based on tools invoked
            if hasattr(ctx, "state") and ctx.state:
                new_phase = _infer_phase(tool_name, tool_args)
                if new_phase is not None:
                    ctx.state.phase = new_phase

            # Kill switch check before every tool execution
            if ctx.kill.is_set():
                if ctx.audit:
                    ctx.audit.log("kill", step=step, tool=tool_name)
                return EXIT_KILL

            if ctx.audit:
                ctx.audit.log("tool_call", tool=tool_name, args=tool_args)
            _publish(ctx, "action", tool_name, tool_args, step=step)

            # Special tool: finish (with validation of status and preconditions)
            if tool_name == "finish":
                valid, reason = validate_finish(ctx, tool_args)
                if not valid:
                    if ctx.audit:
                        ctx.audit.log("finish_rejected", reason=reason, args=tool_args)
                    response_parts.append(
                        types.Part.from_function_response(
                            name=tool_name,
                            response={"result": f"ERROR: {reason}"},
                        )
                    )
                    previous_tool = tool_name
                    continue

                if hasattr(ctx, "state") and ctx.state:
                    ctx.state.phase = "done"
                summary = str(tool_args.get("summary", "")).strip()
                if ctx.audit:
                    ctx.audit.log("finish", summary=summary)
                ctx.state.step = step + 1
                save_checkpoint(ctx.run_dir, ctx.state)
                return EXIT_OK

            # Special tool: screenshot (wrapped in failsafe and error handling)
            if tool_name == "screenshot":
                try:
                    png = desktop.screenshot_png()
                except BaseException as exc:
                    if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                        raise
                    if is_failsafe(exc):
                        if ctx.audit:
                            ctx.audit.log("failsafe_abort")
                        print("FailSafe aborted by user moving mouse to corner.")
                        return EXIT_FAILSAFE
                    res_str = format_tool_error(tool_name, exc)
                    if ctx.audit:
                        ctx.audit.log("tool_result", tool=tool_name, result=res_str)
                    response_parts.append(
                        types.Part.from_function_response(
                            name=tool_name,
                            response={"result": res_str},
                        )
                    )
                    previous_tool = tool_name
                    continue

                # Responsive kill switch check immediately after tool execution
                if ctx.kill.is_set():
                    if ctx.audit:
                        ctx.audit.log("kill", step=step)
                    return EXIT_KILL

                tool_history.append(("screenshot", ""))
                save_frame(ctx.run_dir, png, label="desktop screenshot", source="desktop", step=step)
                h = dhash(png)
                reason = ctx.breaker.observe(h, action_kind(previous_tool))
                if reason and _auto_loop_recovery(ctx, desktop, reason, response_parts, types, with_screenshot=False):
                    tool_history.clear()
                elif reason:
                    if ctx.audit:
                        ctx.audit.log("gate", trigger="loop_breaker", reason=reason)
                    reply = ctx.notifier.ask_human(f"Loop breaker alert: {reason} How should I proceed?")
                    if is_denied_or_aborted(reply):
                        aborted = is_aborted_reply(reply)
                        if ctx.audit:
                            ctx.audit.log(
                                "gate_halt",
                                step=step,
                                tool=tool_name,
                                reason=reply[:200],
                                aborted=aborted,
                            )
                        return EXIT_KILL if aborted else EXIT_HUMAN_TIMEOUT
                    ctx.breaker.reset()
                    tool_history.clear()
                    response_parts.append(types.Part.from_text(text=f"Human note on screen: {reply}"))
                    stop = _handle_guard(ctx, guard.loop_alert(), step, contents, types)
                    if stop is not None:
                        return stop

                response_parts.append(png_part(png))
                if ctx.audit:
                    ctx.audit.log("screenshot", dhash=h)

            else:
                # Observe non-screenshot tool execution and detect alternating loops
                tool_hash = (
                    hash(
                        (
                            tool_name,
                            tuple(sorted((str(k), str(v)) for k, v in tool_args.items())),
                        )
                    )
                    & 0xFFFFFFFFFFFFFFFF
                )
                breaker_reason = ctx.breaker.observe(tool_hash, action_kind(tool_name))
                tool_history.append((tool_name, str(sorted(tool_args.items()))))
                if len(tool_history) > 60:
                    tool_history = tool_history[-60:]

                seq_reason = None
                for period in (1, 2, 3):
                    min_steps = period * (3 if period == 1 else 2)
                    if len(tool_history) >= min_steps:
                        recent = tool_history[-min_steps:]
                        pattern = recent[:period]
                        if recent == pattern * (len(recent) // period):
                            pattern_names = [p[0] for p in pattern]
                            if set(pattern_names) <= _POLLING_TOOLS:
                                # Waiting and looking is not a loop by itself; the screen-hash check catches a
                                # screen that never changes.
                                continue
                            seq_label = (
                                "tool sequence"
                                if "screenshot" in pattern_names
                                else "non-screenshot tool sequence"
                            )
                            seq_reason = (
                                f"Alternating/repeating {seq_label} detected "
                                f"(period {period}: {pattern_names})."
                            )
                            break

                effective_reason = breaker_reason or seq_reason
                if effective_reason and _auto_loop_recovery(
                    ctx, desktop, effective_reason, response_parts, types, with_screenshot=True
                ):
                    tool_history.clear()
                elif effective_reason:
                    if ctx.audit:
                        ctx.audit.log("gate", trigger="loop_breaker", reason=effective_reason)
                    reply = ctx.notifier.ask_human(f"Loop breaker alert: {effective_reason} How should I proceed?")
                    if is_denied_or_aborted(reply):
                        aborted = is_aborted_reply(reply)
                        if ctx.audit:
                            ctx.audit.log(
                                "gate_halt",
                                step=step,
                                tool=tool_name,
                                reason=reply[:200],
                                aborted=aborted,
                            )
                        return EXIT_KILL if aborted else EXIT_HUMAN_TIMEOUT
                    ctx.breaker.reset()
                    tool_history.clear()
                    response_parts.append(types.Part.from_text(text=f"Human note on screen: {reply}"))
                    stop = _handle_guard(ctx, guard.loop_alert(), step, contents, types)
                    if stop is not None:
                        return stop

                # General tool registry dispatch with bounded retries & backoff
                fn = registry.get(tool_name)
                if fn is None:
                    res_str = f"Unknown tool: {tool_name}. What to do next: Check available tools in schema."
                else:
                    # Support tools that accept cooperative cancellation check
                    call_kwargs = dict(tool_args)
                    try:
                        sig = inspect.signature(fn)
                        for param_name in (
                            "cancel_check",
                            "is_cancelled",
                            "kill_check",
                            "kill",
                        ):
                            if param_name in sig.parameters:
                                if param_name == "kill":
                                    call_kwargs[param_name] = ctx.kill
                                else:
                                    call_kwargs[param_name] = ctx.kill.is_set
                                break
                    except (ValueError, TypeError):
                        pass

                    retries = 2
                    delay = 0.1
                    for attempt in range(retries + 1):
                        try:
                            res_str = str(fn(**call_kwargs))
                            break
                        except BaseException as exc:
                            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                                raise
                            if is_failsafe(exc):
                                if ctx.audit:
                                    ctx.audit.log("failsafe_abort")
                                print("FailSafe aborted by user moving mouse to corner.")
                                return EXIT_FAILSAFE
                            if isinstance(exc, HumanGateHalt):
                                failure_msg = f"FAILED: {exc.reply}"
                                if ctx.audit:
                                    ctx.audit.log(
                                        "tool_result",
                                        tool=tool_name,
                                        result=failure_msg,
                                    )
                                    ctx.audit.log(
                                        "gate_halt",
                                        step=step,
                                        tool=tool_name,
                                        reason=exc.reply[:200],
                                        aborted=exc.aborted,
                                    )
                                return EXIT_KILL if exc.aborted else EXIT_HUMAN_TIMEOUT
                            if attempt < retries and not is_deterministic_tool_error(exc) and is_retryable_error(exc):
                                time.sleep(delay)
                                delay *= 2
                                continue
                            res_str = format_tool_error(tool_name, exc)
                            break

                # Responsive kill switch check immediately after tool execution
                if ctx.kill.is_set():
                    if ctx.audit:
                        ctx.audit.log("kill", step=step)
                    return EXIT_KILL

                if ctx.audit:
                    ctx.audit.log("tool_result", tool=tool_name, result=res_str)
                if tool_name in PROGRESS_TOOLS and not is_failure(res_str):
                    ctx.breaker.auto_recoveries = 0
                stop = _handle_guard(ctx, guard.tool_result(tool_name, res_str), step, contents, types)
                if stop is not None:
                    return stop
                response_parts.append(
                    types.Part.from_function_response(
                        name=tool_name,
                        response={"result": res_str},
                    )
                )

            previous_tool = tool_name

        contents.append(types.Content(role="user", parts=response_parts))

        # 6. Step post-processing
        ctx.state.step = step + 1
        save_checkpoint(ctx.run_dir, ctx.state)
        if ctx.audit:
            ctx.audit.log("checkpoint", step=ctx.state.step)
        strip_old_images(contents, keep=KEEP_SCREENSHOTS)
        stop = _handle_guard(ctx, guard.step_done(project_signature(ctx.project_dir)), step, contents, types)
        if stop is not None:
            return stop

    # 7. Max steps exhausted
    if ctx.audit:
        ctx.audit.log("max_steps", step=ctx.max_steps)
    return EXIT_MAX_STEPS
