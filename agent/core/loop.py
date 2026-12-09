"""Main execution loop orchestrating model interactions, tools, and safety gates."""
from __future__ import annotations

import inspect
import os
import time
from typing import TYPE_CHECKING, Any, Optional

from core.audit import redact
from core.checkpoint import save_checkpoint
from core.constants import (
    EXIT_FAILSAFE,
    EXIT_HUMAN_TIMEOUT,
    EXIT_KILL,
    EXIT_MAX_STEPS,
    EXIT_MODEL_FAILURE,
    EXIT_OK,
    KEEP_SCREENSHOTS,
)
from core.killswitch import is_failsafe
from core.loopbreaker import action_kind, dhash
from core.model_client import ModelUnavailable
from core.notify import HumanGateHalt, is_aborted_reply, is_denied_or_aborted
from core.retry import is_non_retryable_error, is_retryable_error
from core.vision import png_part, strip_old_images

if TYPE_CHECKING:
    from core.types import Desktop, RunContext, ToolFunc

CONTINUE_NUDGE: str = "Please continue with a tool call or call finish."
_PASSIVE_WAIT_TOOLS: frozenset[str] = frozenset({
    "screenshot",
    "wait",
    "browser_wait_done",
    "antigravity_wait_done",
})


def _is_long_wait_stage_active(
    ctx: RunContext,
    tool_history: list[tuple[str, str]],
) -> bool:
    """Return True when the run is in a long-wait stage such as Gemini Deep Research or build wait."""
    browser = getattr(ctx, "browser", None)
    active_modes = getattr(browser, "_active_mode", None)
    awaiting = getattr(browser, "_awaiting_reply", None)
    if isinstance(active_modes, dict) and any(
        isinstance(m, str) and "deep" in m.lower() for m in active_modes.values()
    ):
        return True
    if isinstance(awaiting, dict) and any(bool(v) for v in awaiting.values()):
        return True
    state_phase = getattr(getattr(ctx, "state", None), "phase", None)
    if state_phase in ("research", "build"):
        return True
    for t_name, t_args in reversed(tool_history):
        if t_name == "browser_select_mode" and "deep" in t_args.lower():
            return True
        if t_name in ("browser_get_reply", "save_artifact") and "research_report" in t_args.lower():
            return False
    return False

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


def _infer_phase(tool_name: str, tool_args: dict[str, Any]) -> Optional[str]:
    """Infer high-level workflow phase ('research', 'plan', 'build') from a tool call."""
    artifact_name = str(
        tool_args.get("artifact_name") or tool_args.get("name") or ""
    ).lower()

    if tool_name in (
        "antigravity_open_workspace",
        "antigravity_send_artifact",
        "antigravity_wait_done",
        "snapshot_project",
        "run_cmd",
        "paste_text",
        "graph_build",
        "graph_update",
        "graph_report",
        "graph_query",
        "graph_explain",
        "graph_path",
    ):
        return "build"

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


def run_loop(
    ctx: RunContext,
    desktop: Desktop,
    registry: dict[str, ToolFunc],
    model: Any,
    first_message: str,
    start_step: int = 0,
) -> int:
    """Execute the orchestrator loop, managing steps, safety, and dispatching."""
    from google.genai import types

    contents: list[Any] = [
        types.Content(role="user", parts=[types.Part.from_text(text=first_message)])
    ]
    previous_tool: str = ""
    tool_history: list[tuple[str, str]] = []

    for step in range(start_step, ctx.max_steps):
        # 1. Responsive kill switch check before step starts
        if ctx.kill.is_set():
            if ctx.audit:
                ctx.audit.log("kill", step=step)
            return EXIT_KILL

        # 2. Model generation with ModelUnavailable escalation
        content = None
        try:
            content = model.generate(contents)
        except ModelUnavailable as exc:
            save_checkpoint(ctx.run_dir, ctx.state)
            if is_non_retryable_error(exc):
                notify_fn = registry.get("notify_human", ctx.notifier.ask_human)
                notify_reply: Optional[str] = None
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
                reply = ctx.notifier.ask_human(
                    f"Model generation failed: {exc}. Press Enter to retry or advise."
                )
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
        text_parts = [
            p.text for p in getattr(content, "parts", []) if getattr(p, "text", None)
        ]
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

        # 4. Extract function calls
        calls = [
            p.function_call
            for p in getattr(content, "parts", [])
            if getattr(p, "function_call", None) is not None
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
                        print(
                            "FailSafe aborted by user moving mouse to corner."
                        )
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
                h = dhash(png)
                reason = ctx.breaker.observe(h, action_kind(previous_tool))
                if reason:
                    if ctx.audit:
                        ctx.audit.log(
                            "gate", trigger="loop_breaker", reason=reason
                        )
                    reply = ctx.notifier.ask_human(
                        f"Loop breaker alert: {reason} How should I proceed?"
                    )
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
                    response_parts.append(
                        types.Part.from_text(
                            text=f"Human note on screen: {reply}"
                        )
                    )

                response_parts.append(png_part(png))
                if isinstance(png, (bytes, bytearray)) and len(png) > 0 and getattr(ctx, "run_dir", None):
                    try:
                        shots_dir = os.path.join(ctx.run_dir, "artifacts")
                        os.makedirs(shots_dir, exist_ok=True)
                        shot_tmp = os.path.join(shots_dir, "latest_screenshot.png.tmp")
                        shot_dst = os.path.join(shots_dir, "latest_screenshot.png")
                        with open(shot_tmp, "wb") as f:
                            f.write(png)
                        os.replace(shot_tmp, shot_dst)
                    except OSError:
                        pass
                if ctx.audit:
                    ctx.audit.log("screenshot", dhash=h)

            else:
                # Observe non-screenshot tool execution and detect alternating loops
                tool_hash = (
                    hash(
                        (
                            tool_name,
                            tuple(
                                sorted(
                                    (str(k), str(v)) for k, v in tool_args.items()
                                )
                            ),
                        )
                    )
                    & 0xFFFFFFFFFFFFFFFF
                )
                breaker_reason = ctx.breaker.observe(tool_hash, action_kind(tool_name))
                tool_history.append((tool_name, str(sorted(tool_args.items()))))
                if len(tool_history) > 60:
                    tool_history = tool_history[-60:]

                wait_limit = max(3, int(getattr(ctx.breaker, "wait_threshold", 15)))
                seq_reason = None
                for period in (1, 2, 3):
                    base_reps = 3 if period == 1 else 2
                    min_steps = period * base_reps
                    if len(tool_history) < min_steps:
                        continue
                    recent_base = tool_history[-min_steps:]
                    pattern = recent_base[:period]
                    if all(item[0] in _PASSIVE_WAIT_TOOLS for item in pattern):
                        if _is_long_wait_stage_active(ctx, tool_history):
                            continue
                        wait_steps = period * max(base_reps, wait_limit)
                        if len(tool_history) < wait_steps:
                            continue
                        recent_wait = tool_history[-wait_steps:]
                        if recent_wait == pattern * (len(recent_wait) // period):
                            seq_reason = (
                                f"Alternating/repeating wait tool sequence detected after {wait_limit} cycles "
                                f"(period {period}: {[p[0] for p in pattern]})."
                            )
                            break
                    elif recent_base == pattern * (len(recent_base) // period):
                        seq_reason = (
                            f"Alternating/repeating non-screenshot tool sequence detected "
                            f"(period {period}: {[p[0] for p in pattern]})."
                        )
                        break

                effective_reason = breaker_reason or seq_reason
                if effective_reason:
                    if ctx.audit:
                        ctx.audit.log(
                            "gate", trigger="loop_breaker", reason=effective_reason
                        )
                    reply = ctx.notifier.ask_human(
                        f"Loop breaker alert: {effective_reason} How should I proceed?"
                    )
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
                    response_parts.append(
                        types.Part.from_text(
                            text=f"Human note on screen: {reply}"
                        )
                    )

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
                                print(
                                    "FailSafe aborted by user moving mouse to corner."
                                )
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
                            if (
                                attempt < retries
                                and not is_deterministic_tool_error(exc)
                                and is_retryable_error(exc)
                            ):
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
                    extra_audit: dict[str, Any] = {}
                    if tool_name in ("paste_text", "paste_artifact"):
                        meta = getattr(desktop, "last_paste_meta", None)
                        if isinstance(meta, dict):
                            for key in ("sent_len", "clipboard_len", "verified"):
                                if key in meta and meta[key] is not None:
                                    extra_audit[key] = meta[key]
                        elif tool_name == "paste_text" and isinstance(tool_args.get("text"), str):
                            extra_audit["sent_len"] = len(tool_args["text"])
                    ctx.audit.log(
                        "tool_result", tool=tool_name, result=res_str, **extra_audit
                    )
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

    # 7. Max steps exhausted
    if ctx.audit:
        ctx.audit.log("max_steps", step=ctx.max_steps)
    return EXIT_MAX_STEPS
