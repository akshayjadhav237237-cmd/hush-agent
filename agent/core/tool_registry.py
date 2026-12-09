"""Tool registry constructing function dispatcher for Hush orchestrator."""
from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

from core.artifacts import load_artifact, save_artifact
from core.audit import redact
from core.graph_tools import GraphTools
from core.notify import raise_if_denied_or_aborted
from core.shell_tool import make_run_cmd
from core.tool_schema import LOOP_HANDLED_TOOL_NAMES

if TYPE_CHECKING:
    from core.types import Desktop, RunContext, ToolFunc

NO_ARTIFACT_MSG: str = "No such artifact"
LIMIT_NOTED_MSG: str = "Limit noted. Call switch_account"
WAIT_OVER_MSG: str = "Wait over. Take a screenshot and retry."


def build_registry(ctx: RunContext, desktop: Desktop) -> dict[str, ToolFunc]:
    """Build and return mapping of tool names to callable execution functions."""
    registry: dict[str, ToolFunc] = {}

    # 1. Desktop tools from Desktop protocol
    registry.update(desktop.funcs())

    # Ensure loop-handled tools are excluded even if Desktop exposes them
    for loop_tool in LOOP_HANDLED_TOOL_NAMES:
        registry.pop(loop_tool, None)

    # 2. Shell tool confined to project_dir
    registry["run_cmd"] = make_run_cmd(ctx.project_dir)

    # 3. Graph tools (Graphify)
    graph = GraphTools(
        project_dir=ctx.project_dir,
        notifier=ctx.notifier,
        audit=ctx.audit,
        state=ctx.state,
    )
    registry.update(graph.funcs())

    # 4. Human notification
    def _notify_human(message: str) -> str:
        return raise_if_denied_or_aborted(ctx.notifier.ask_human(message))

    registry["notify_human"] = _notify_human

    # 5. Artifact persistence and transfer
    def _save_artifact(name: str) -> str:
        from core.artifacts import (
            MIN_REPLY_ARTIFACT_CHARS,
            is_reply_artifact,
            validate_reply_artifact,
        )

        content = desktop.clipboard_full()
        if is_reply_artifact(name):
            if getattr(desktop, "pending_reply_wait", False):
                if ctx.audit:
                    ctx.audit.log(
                        "artifact_rejected",
                        artifact=name,
                        chars=len(content.strip()),
                        reason="wait_done_not_completed_after_paste",
                    )
                return (
                    f"ERROR: Wait for the reply to finish (call wait or browser_wait_done) "
                    f"before saving reply artifact '{name}'."
                )
            browser_obj = getattr(ctx, "browser", None)
            awaiting_map = getattr(browser_obj, "_awaiting_reply", None)
            completed_map = getattr(browser_obj, "_completed_wait", None)
            if isinstance(awaiting_map, dict) and isinstance(completed_map, dict):
                pending_apps = [
                    k for k, awaiting in awaiting_map.items() if awaiting and not completed_map.get(k)
                ]
                if pending_apps:
                    if ctx.audit:
                        ctx.audit.log(
                            "artifact_rejected",
                            artifact=name,
                            chars=len(content.strip()),
                            reason=f"browser_wait_done_pending:{','.join(pending_apps)}",
                        )
                    return (
                        f"ERROR: Call browser_wait_done(app='{pending_apps[0]}') "
                        f"before saving reply artifact '{name}'."
                    )
            sent_prompts: list[str] = []
            last_pasted = getattr(desktop, "last_pasted_text", None)
            if isinstance(last_pasted, str) and last_pasted.strip():
                sent_prompts.append(last_pasted)
            last_prompt_map = getattr(browser_obj, "_last_prompt", None)
            if isinstance(last_prompt_map, dict):
                sent_prompts.extend(
                    p for p in last_prompt_map.values() if isinstance(p, str) and p.strip()
                )
            strict_min = (
                MIN_REPLY_ARTIFACT_CHARS
                if (getattr(ctx, "mode", "demo") == "real" and hasattr(desktop, "pyautogui"))
                else 0
            )
            err = validate_reply_artifact(
                ctx.run_dir,
                name,
                content,
                sent_prompts=sent_prompts,
                min_chars=strict_min,
            )
            if err:
                if ctx.audit:
                    ctx.audit.log(
                        "artifact_rejected",
                        artifact=name,
                        chars=len(content.strip()),
                        reason=redact(err, limit=200),
                    )
                return err
        return save_artifact(ctx.run_dir, name, content)

    def _paste_artifact(name: str, press_enter: bool = False) -> str:
        text = load_artifact(ctx.run_dir, name)
        if text is None:
            return NO_ARTIFACT_MSG
        if getattr(desktop, "enforce_escalation", False):
            from core.desktop_tools import request_escalation_approval

            ask_human = (
                ctx.notifier.ask_human
                if getattr(ctx, "notifier", None) is not None
                else None
            )
            allowed, gate_msg = request_escalation_approval(
                text,
                target=f"paste_artifact:{name}",
                ask_human=ask_human,
                kill=ctx.kill,
                audit=ctx.audit,
                pyautogui_mod=(
                    desktop._active_pyautogui()
                    if hasattr(desktop, "_active_pyautogui")
                    else None
                ),
            )
            if not allowed:
                return gate_msg or "BLOCKED: Action requires human escalation."
        return desktop.paste_any(text, press_enter=press_enter)

    registry["save_artifact"] = _save_artifact
    registry["paste_artifact"] = _paste_artifact

    # 6. Service limit handling
    def _report_limit(app: str, minutes_until_reset: Optional[int] = None) -> str:
        mins = int(minutes_until_reset) if minutes_until_reset is not None else 0
        if ctx.audit:
            ctx.audit.log("limit", app=app, minutes=mins)

        if ctx.switcher is not None:
            can_switch, _ = ctx.switcher.can_switch()
            if can_switch:
                return LIMIT_NOTED_MSG

        if mins <= 0:
            return raise_if_denied_or_aborted(
                ctx.notifier.ask_human(
                    f"Usage limit reached for {app}. How long should I wait?"
                )
            )

        from core.limits import wait_for_reset

        ctx.notifier.push(f"Limit reached for {app}. Waiting {mins} minutes...")
        wait_for_reset(mins, notify=ctx.notifier.push, kill=ctx.kill)
        if ctx.state:
            ctx.state.limit_waits += 1
        return WAIT_OVER_MSG

    registry["report_limit"] = _report_limit

    # 7. Account switching (only registered if switcher exists)
    if ctx.switcher is not None:

        def _switch_account(app: str) -> str:
            if ctx.audit:
                ctx.audit.log("switch", app=app)
            res = ctx.switcher.switch(app)
            if ctx.state:
                ctx.state.switches_used += 1
            return res

        registry["switch_account"] = _switch_account

    # 8. Browser automation tools (only registered if browser is provided)
    if getattr(ctx, "browser", None) is not None:
        browser_inst = ctx.browser

        def _browser_send_prompt(app: str, prompt: str) -> str:
            return browser_inst.send_prompt(app, prompt)

        def _browser_wait_done(app: str, timeout_seconds: Optional[int] = None) -> str:
            done = browser_inst.wait_done(app, timeout_seconds=timeout_seconds)
            if done and hasattr(desktop, "pending_reply_wait"):
                desktop.pending_reply_wait = False
            return "Generation completed." if done else "Timed out waiting for completion."

        def _browser_get_reply(app: str, artifact_name: str) -> str:
            summary, _path = browser_inst.get_reply(app, ctx.run_dir, artifact_name)
            text = load_artifact(ctx.run_dir, artifact_name) or ""
            # Code-enforced escalation: Claude asked for a human decision.
            if text.lstrip().upper().startswith("NEEDS_HUMAN"):
                question = redact(text.strip(), limit=500)
                reply = raise_if_denied_or_aborted(
                    ctx.notifier.ask_human(f"Claude needs a human decision: {question}")
                )
                return f"{summary} Claude flagged NEEDS_HUMAN. {reply}"
            preview = redact(text.strip().replace("\n", " "), limit=300)
            return f"{summary} Starts with: {preview}"

        def _browser_select_mode(app: str, mode: str) -> str:
            return browser_inst.select_mode(app, mode)

        def _browser_send_artifact(app: str, artifact_name: str, preface: str = "") -> str:
            text = load_artifact(ctx.run_dir, artifact_name)
            if text is None:
                return NO_ARTIFACT_MSG
            payload = f"{preface.strip()}\n\n{text}" if preface and preface.strip() else text
            return browser_inst.send_prompt(app, payload)

        registry["browser_send_artifact"] = _browser_send_artifact
        registry["browser_send_prompt"] = _browser_send_prompt
        registry["browser_wait_done"] = _browser_wait_done
        registry["browser_get_reply"] = _browser_get_reply
        registry["browser_select_mode"] = _browser_select_mode

    # 9. Antigravity IDE tools and project snapshots (real workflow)
    ag = getattr(ctx, "antigravity", None)
    if ag is not None:

        def _ag_open() -> str:
            return ag.open_workspace(ctx.project_dir)

        def _ag_send(artifact_name: str) -> str:
            text = load_artifact(ctx.run_dir, artifact_name)
            if text is None:
                return NO_ARTIFACT_MSG
            return ag.submit_prompt(text)

        def _ag_wait(timeout_seconds: Optional[int] = None) -> str:
            done = ag.wait_completion(
                ctx.project_dir,
                stable_seconds=25,
                timeout_seconds=int(timeout_seconds) if timeout_seconds else 900,
            )
            return (
                "Antigravity stopped changing files. Take a screenshot to check for "
                "approval dialogs or errors before continuing."
                if done
                else "Timed out waiting for Antigravity."
            )

        registry["antigravity_open_workspace"] = _ag_open
        registry["antigravity_send_artifact"] = _ag_send
        registry["antigravity_wait_done"] = _ag_wait

    def _snapshot_project(round: int) -> str:  # noqa: A002 - matches tool schema
        from core.artifacts import snapshot_text

        name = f"build_report_{int(round)}"
        report = graph.graph_report()
        text = snapshot_text(ctx.project_dir, report)
        return save_artifact(ctx.run_dir, name, text)

    if getattr(ctx, "browser", None) is not None or ag is not None:
        registry["snapshot_project"] = _snapshot_project

    return registry
