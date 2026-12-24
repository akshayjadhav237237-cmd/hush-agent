"""Dry-run execution planner for ``--plan-only``.

Builds, formats, and optionally saves a structured summary before any click,
browser session, shell command, or project write happens.
"""

from __future__ import annotations

import json
import os
import shlex
from collections.abc import Mapping
from typing import Any

from core.command_safety import ALLOWED_COMMANDS
from core.constants import MAX_STEPS_DEFAULT
from core.pipeline import default_pipeline
from core.usage_meter import _number

API_ENGINE_STEPS: tuple[dict[str, Any], ...] = (
    {
        "id": "plan",
        "title": "Plan the build",
        "agent": "api",
        "enabled": True,
        "description": "Review the idea and write PLAN.md.",
    },
    {
        "id": "implement",
        "title": "Write project files",
        "agent": "api",
        "enabled": True,
        "description": "Create complete source files in the project folder.",
    },
    {
        "id": "verify",
        "title": "Check files and run tests",
        "agent": "api",
        "enabled": True,
        "description": "List files, read key code, and run allowlisted checks.",
    },
    {
        "id": "document",
        "title": "Write README.md",
        "agent": "api",
        "enabled": True,
        "description": "Write setup and run instructions.",
    },
    {
        "id": "finish",
        "title": "Finish run",
        "agent": "api",
        "enabled": True,
        "description": "Validate the project folder and call finish with a summary.",
    },
)

SECRET_ENV_VARS: tuple[str, ...] = (
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "NTFY_TOPIC",
)


def _short_description(text: str, limit: int = 140) -> str:
    """Return a single-line plain summary truncated at a word boundary."""
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    trimmed = clean[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,.;:")
    return f"{trimmed}..."


def _build_steps(
    engine: str,
    mode: str,
    pipeline: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], int]:
    """Return ordered planned steps and max build rounds for the active engine/pipeline."""
    if engine == "api":
        steps = [
            {
                "index": idx,
                "id": item["id"],
                "title": item["title"],
                "agent": item["agent"],
                "enabled": bool(item["enabled"]),
                "description": item["description"],
            }
            for idx, item in enumerate(API_ENGINE_STEPS, start=1)
        ]
        return steps, 1

    active_pipeline = pipeline if isinstance(pipeline, dict) else default_pipeline()
    raw_stages = active_pipeline.get("stages") or []
    rounds = int(active_pipeline.get("max_build_rounds", 3) or 3)
    steps = []
    for idx, stage in enumerate(raw_stages, start=1):
        desc_source = (
            stage.get("demo_instructions")
            if mode == "demo" and stage.get("demo_instructions")
            else stage.get("instructions", "")
        )
        steps.append(
            {
                "index": idx,
                "id": str(stage.get("id", f"step_{idx}")),
                "title": str(stage.get("title", f"Step {idx}")),
                "agent": str(stage.get("agent", "hush")),
                "enabled": bool(stage.get("enabled", True)),
                "description": _short_description(str(desc_source)),
            }
        )
    return steps, rounds


def _estimate_usage(
    *,
    engine: str,
    steps: list[dict[str, Any]],
    max_build_rounds: int,
    max_steps: int,
    max_tokens: int | None,
    max_calls: int | None,
    env: Mapping[str, str],
) -> dict[str, Any]:
    """Estimate model call range, token range, and cost range from env pricing."""
    enabled_count = max(1, sum(1 for s in steps if s.get("enabled")))
    effective_max_steps = max(1, int(max_steps))

    if engine == "api":
        calls_low = min(effective_max_steps, 6)
        calls_high = min(effective_max_steps, 25)
        in_per_call_low, in_per_call_high = 2500, 6000
        out_per_call_low, out_per_call_high = 400, 1500
        basis = "API engine heuristic (file reads/writes and test checks; no screenshots)."
    else:
        calls_low = min(effective_max_steps, enabled_count * 2)
        calls_high = min(effective_max_steps, max(calls_low, enabled_count * 4 + max_build_rounds * 6))
        in_per_call_low, in_per_call_high = 1800, 5000
        out_per_call_low, out_per_call_high = 150, 600
        basis = (
            f"Desktop heuristic for {enabled_count} enabled stage(s) and up to "
            f"{max_build_rounds} build round(s) (includes screenshot context)."
        )

    call_cap_raw = max_calls if max_calls else _number(env.get("HUSH_CALL_LIMIT"))
    if call_cap_raw is not None:
        call_cap = max(1, int(call_cap_raw))
        calls_low = min(calls_low, call_cap)
        calls_high = min(calls_high, call_cap)

    in_low = calls_low * in_per_call_low
    in_high = calls_high * in_per_call_high
    out_low = calls_low * out_per_call_low
    out_high = calls_high * out_per_call_high
    total_low = in_low + out_low
    total_high = in_high + out_high

    token_cap_raw = max_tokens if max_tokens else _number(env.get("HUSH_TOKEN_LIMIT"))
    if token_cap_raw is not None:
        token_cap = max(1, int(token_cap_raw))
        if total_high > token_cap and total_high > 0:
            ratio = token_cap / total_high
            in_high = int(round(in_high * ratio))
            out_high = max(0, token_cap - in_high)
            total_high = token_cap
        if total_low > token_cap and total_low > 0:
            ratio = token_cap / total_low
            in_low = int(round(in_low * ratio))
            out_low = max(0, token_cap - in_low)
            total_low = token_cap

    price_in = _number(env.get("HUSH_PRICE_IN_PER_M"))
    price_out = _number(env.get("HUSH_PRICE_OUT_PER_M"))
    if price_in is not None or price_out is not None:
        p_in = price_in or 0.0
        p_out = price_out or 0.0
        cost_low = round((in_low * p_in + out_low * p_out) / 1e6, 4)
        cost_high = round((in_high * p_in + out_high * p_out) / 1e6, 4)
        cost: dict[str, Any] = {
            "configured": True,
            "low": cost_low,
            "high": cost_high,
            "price_in_per_m": price_in,
            "price_out_per_m": price_out,
        }
    else:
        cost = {
            "configured": False,
            "low": None,
            "high": None,
            "price_in_per_m": None,
            "price_out_per_m": None,
            "note": "no price configured",
        }

    assumptions = [
        basis,
        f"Calls capped by --max-steps {effective_max_steps}"
        + (f" and call limit {int(call_cap_raw)}." if call_cap_raw is not None else "."),
    ]
    if token_cap_raw is not None:
        assumptions.append(f"Token estimate capped by token limit {int(token_cap_raw)}.")
    if cost["configured"]:
        assumptions.append(
            f"Cost uses HUSH_PRICE_IN_PER_M={price_in or 0.0} and "
            f"HUSH_PRICE_OUT_PER_M={price_out or 0.0} per 1M tokens."
        )
    else:
        assumptions.append("Set HUSH_PRICE_IN_PER_M and HUSH_PRICE_OUT_PER_M to show a cost range.")

    return {
        "model_calls": {"low": calls_low, "high": calls_high},
        "tokens": {
            "low": total_low,
            "high": total_high,
            "input_low": in_low,
            "input_high": in_high,
            "output_low": out_low,
            "output_high": out_high,
        },
        "cost": cost,
        "assumptions": assumptions,
    }


def _build_permissions(
    *,
    engine: str,
    mode: str,
    provider: str,
    project_dir: str,
    run_dir: str,
    background: bool,
    browser: str | None,
    env: Mapping[str, str],
) -> dict[str, Any]:
    """Describe required access and secret presence booleans without exposing secret values."""
    if engine == "api":
        browser_or_screen = "none"
        network = f"model API ({provider}) only"
    elif mode == "demo":
        browser_or_screen = "simulated (no real clicks or browser)"
        network = f"model API ({provider}); optional ntfy notifications"
    else:
        browser_label = browser or "chromium"
        visibility = "headless " if background else ""
        browser_or_screen = f"desktop screen and {visibility}{browser_label} browser (CDP)"
        network = f"model API ({provider}), claude.ai, gemini.google.com; optional ntfy notifications"

    write_dirs = [p for p in (project_dir, run_dir) if p]
    required_key = "OPENAI_API_KEY" if provider == "openai" else "GEMINI_API_KEY"
    secrets = {name: bool(env.get(name)) for name in SECRET_ENV_VARS}

    return {
        "browser_or_screen": browser_or_screen,
        "network": network,
        "file_write_dirs": write_dirs,
        "allowlisted_commands": sorted(ALLOWED_COMMANDS),
        "secrets": secrets,
        "required_key": required_key,
        "required_key_present": bool(env.get(required_key)),
    }


def _build_next_command(
    *,
    idea: str,
    engine: str,
    mode: str,
    provider: str,
    model: str,
    max_steps: int,
    pipeline_path: str | None,
    background: bool,
    browser: str | None,
    account_switch: bool,
    privacy_shield: bool,
    quick_research: bool,
    no_self_heal: bool,
    max_tokens: int | None,
    max_calls: int | None,
) -> str:
    """Build the command to execute this run for real (without --plan-only)."""
    parts = ["python", "orchestrator.py"]
    if engine != "desktop":
        parts.extend(["--engine", engine])
    if mode == "demo":
        parts.append("--demo")
    if provider:
        parts.extend(["--provider", provider])
    if model:
        parts.extend(["--model", model])
    if max_steps != MAX_STEPS_DEFAULT:
        parts.extend(["--max-steps", str(max_steps)])
    if engine == "desktop" and pipeline_path:
        if pipeline_path == "default":
            parts.append("--pipeline")
        else:
            parts.extend(["--pipeline", pipeline_path])
    if engine == "desktop" and background:
        parts.append("--background")
    if engine == "desktop" and browser:
        parts.extend(["--browser", browser])
    if engine == "desktop" and account_switch:
        parts.append("--account-switch")
    if engine == "desktop" and privacy_shield:
        parts.append("--privacy-shield")
    if engine == "desktop" and quick_research:
        parts.append("--quick-research")
    if engine == "desktop" and no_self_heal:
        parts.append("--no-self-heal")
    if max_tokens is not None:
        parts.extend(["--max-tokens", str(max_tokens)])
    if max_calls is not None:
        parts.extend(["--max-calls", str(max_calls)])
    if idea:
        parts.append(idea)
    return " ".join(shlex.quote(p) for p in parts)


def build_dry_run_plan(
    *,
    idea: str,
    engine: str = "desktop",
    mode: str = "real",
    provider: str = "gemma",
    model: str = "",
    max_steps: int = MAX_STEPS_DEFAULT,
    project_dir: str = "",
    run_dir: str = "",
    pipeline: dict[str, Any] | None = None,
    pipeline_path: str | None = None,
    background: bool = False,
    browser: str | None = None,
    account_switch: bool = False,
    privacy_shield: bool = False,
    quick_research: bool = False,
    no_self_heal: bool = False,
    max_tokens: int | None = None,
    max_calls: int | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return a JSON-serializable dry-run execution plan without side effects."""
    values: Mapping[str, str] = os.environ if env is None else env
    steps, rounds = _build_steps(engine, mode, pipeline)
    estimate = _estimate_usage(
        engine=engine,
        steps=steps,
        max_build_rounds=rounds,
        max_steps=max_steps,
        max_tokens=max_tokens,
        max_calls=max_calls,
        env=values,
    )
    permissions = _build_permissions(
        engine=engine,
        mode=mode,
        provider=provider,
        project_dir=project_dir,
        run_dir=run_dir,
        background=background,
        browser=browser,
        env=values,
    )
    next_command = _build_next_command(
        idea=idea,
        engine=engine,
        mode=mode,
        provider=provider,
        model=model,
        max_steps=max_steps,
        pipeline_path=pipeline_path,
        background=background,
        browser=browser,
        account_switch=account_switch,
        privacy_shield=privacy_shield,
        quick_research=quick_research,
        no_self_heal=no_self_heal,
        max_tokens=max_tokens,
        max_calls=max_calls,
    )
    return {
        "version": 1,
        "idea": idea,
        "engine": engine,
        "mode": mode,
        "provider": provider,
        "model": model,
        "max_steps": max_steps,
        "max_build_rounds": rounds,
        "steps": steps,
        "estimate": estimate,
        "permissions": permissions,
        "next_command": next_command,
    }


def _cost_text(cost: dict[str, Any]) -> str:
    if cost.get("configured"):
        return f"{cost['low']:.4f} - {cost['high']:.4f} (at configured prices)"
    return "no price configured"


def format_dry_run_plan(plan: dict[str, Any]) -> str:
    """Format a dry-run plan as plain terminal text."""
    est = plan["estimate"]
    perms = plan["permissions"]
    calls = est["model_calls"]
    tokens = est["tokens"]

    lines = [
        "=== DRY-RUN PLAN (--plan-only) ===",
        f"Idea: {plan['idea'] or '(none)'}",
        f"Engine: {plan['engine']} | Mode: {plan['mode']} | Provider: {plan['provider']} | Model: {plan['model'] or '(default)'}",
        f"Max steps: {plan['max_steps']}",
        "",
        "Planned steps:",
    ]
    for step in plan["steps"]:
        state = "enabled" if step["enabled"] else "disabled"
        lines.append(f"  {step['index']}. {step['title']} [{step['agent']}, {state}]")
        if step["description"]:
            lines.append(f"     {step['description']}")

    lines.extend(
        [
            "",
            "Estimated usage:",
            f"  Model calls: {calls['low']} - {calls['high']}",
            f"  Tokens: {tokens['low']:,} - {tokens['high']:,} "
            f"(in: {tokens['input_low']:,} - {tokens['input_high']:,}, "
            f"out: {tokens['output_low']:,} - {tokens['output_high']:,})",
            f"  Cost: {_cost_text(est['cost'])}",
            "  Assumptions:",
        ]
    )
    for note in est["assumptions"]:
        lines.append(f"    - {note}")

    lines.extend(
        [
            "",
            "Permissions and access:",
            f"  Browser / screen: {perms['browser_or_screen']}",
            f"  Network: {perms['network']}",
            "  File write dirs: " + (", ".join(perms["file_write_dirs"]) or "(not created in dry run)"),
            "  Allowlisted commands: " + ", ".join(perms["allowlisted_commands"]),
            "  Secrets:",
        ]
    )
    for name, present in perms["secrets"].items():
        status = "present" if present else "missing"
        req = " (required)" if name == perms["required_key"] else ""
        lines.append(f"    - {name}: {status}{req}")

    lines.extend(
        [
            "",
            "Next command:",
            f"  {plan['next_command']}",
            "==================================",
        ]
    )
    return "\n".join(lines)


def format_dry_run_markdown(plan: dict[str, Any]) -> str:
    """Format a dry-run plan as Markdown."""
    est = plan["estimate"]
    perms = plan["permissions"]
    calls = est["model_calls"]
    tokens = est["tokens"]

    lines = [
        "# Dry-Run Plan",
        "",
        f"- Idea: {plan['idea'] or '(none)'}",
        f"- Engine: `{plan['engine']}`",
        f"- Mode: `{plan['mode']}`",
        f"- Provider: `{plan['provider']}`",
        f"- Model: `{plan['model'] or '(default)'}`",
        f"- Max steps: `{plan['max_steps']}`",
        "",
        "## Planned Steps",
        "",
    ]
    for step in plan["steps"]:
        state = "enabled" if step["enabled"] else "disabled"
        desc = f" — {step['description']}" if step["description"] else ""
        lines.append(f"{step['index']}. **{step['title']}** (`{step['agent']}`, {state}){desc}")

    lines.extend(
        [
            "",
            "## Estimated Usage",
            "",
            f"- Model calls: {calls['low']} - {calls['high']}",
            f"- Tokens: {tokens['low']:,} - {tokens['high']:,} "
            f"(in: {tokens['input_low']:,} - {tokens['input_high']:,}, "
            f"out: {tokens['output_low']:,} - {tokens['output_high']:,})",
            f"- Cost: {_cost_text(est['cost'])}",
            "",
            "Assumptions:",
            "",
        ]
    )
    for note in est["assumptions"]:
        lines.append(f"- {note}")

    lines.extend(
        [
            "",
            "## Permissions and Access",
            "",
            f"- Browser / screen: {perms['browser_or_screen']}",
            f"- Network: {perms['network']}",
            "- File write dirs: "
            + (", ".join(f"`{p}`" for p in perms["file_write_dirs"]) or "(not created in dry run)"),
            "- Allowlisted commands: " + ", ".join(f"`{c}`" for c in perms["allowlisted_commands"]),
            "- Secrets:",
        ]
    )
    for name, present in perms["secrets"].items():
        status = "present" if present else "missing"
        req = " (required)" if name == perms["required_key"] else ""
        lines.append(f"  - `{name}`: {status}{req}")

    lines.extend(
        [
            "",
            "## Next Command",
            "",
            "```sh",
            plan["next_command"],
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def save_dry_run_plan(plan: dict[str, Any], path: str, fmt: str | None = None) -> str:
    """Write a dry-run plan to disk as JSON or Markdown and return the absolute path."""
    abs_path = os.path.abspath(path)
    chosen = (fmt or "").strip().lower()
    if not chosen:
        ext = os.path.splitext(abs_path)[1].lower()
        chosen = "md" if ext in (".md", ".markdown") else "json"

    parent = os.path.dirname(abs_path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    if chosen == "md":
        content = format_dry_run_markdown(plan)
    elif chosen == "json":
        content = json.dumps(plan, indent=2) + "\n"
    else:
        raise ValueError(f"Unsupported plan output format '{chosen}'. Use 'json' or 'md'.")

    with open(abs_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    return abs_path
