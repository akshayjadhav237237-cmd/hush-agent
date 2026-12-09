"""Unit tests for system prompts and prompt builders."""
from __future__ import annotations

import re
import pytest

from core.prompts import (
    CLAUDE_BOOTSTRAP,
    DEMO_NOTE,
    PROMPT_TOOLS,
    SYSTEM_PLAYBOOK,
    build_first_message,
)


def test_build_first_message_formats_user_idea_without_unescaped_braces() -> None:
    """Verify build_first_message formats user idea and leaves no unescaped format placeholders."""
    idea = "A portfolio website for a wedding photographer"
    msg = build_first_message(idea)

    # User idea is formatted properly into both bootstrap and starting instructions
    assert f"The user wants to build: {idea}." in msg
    assert f"User idea: {idea}\nStart now. Take a screenshot first." in msg

    # Unescaped {idea} placeholder is replaced
    assert "{idea}" not in msg

    # Ensure no stray format tokens like {foo} remain in the message
    stray_braces = re.findall(r"\{[a-zA-Z0-9_]+\}", msg)
    assert not stray_braces, f"Found stray format braces in prompt: {stray_braces}"


def test_demo_flag_toggles_demo_note() -> None:
    """Verify demo=True includes DEMO_NOTE, while demo=False excludes it."""
    idea = "A retro arcade emulator"

    # Default is demo=False
    msg_default = build_first_message(idea)
    assert DEMO_NOTE not in msg_default

    # Explicit demo=False
    msg_false = build_first_message(idea, demo=False)
    assert DEMO_NOTE not in msg_false

    # Explicit demo=True
    msg_true = build_first_message(idea, demo=True)
    assert DEMO_NOTE in msg_true
    assert msg_true.startswith(DEMO_NOTE)
    assert "[F1]" in msg_true and "[F2]" in msg_true


def test_prompt_instructs_save_and_paste_artifact_rather_than_retyping() -> None:
    """Verify prompt explicitly instructs using save_artifact and paste_artifact rather than re-typing long text."""
    idea = "Task management tool"
    msg = build_first_message(idea)

    assert "rather than re-typing long text" in msg
    assert "save_artifact" in msg
    assert "paste_artifact" in msg

    # Check artifact names referenced in playbook steps
    assert 'save_artifact("research_prompt")' in msg
    assert 'paste_artifact("research_prompt")' in msg
    assert 'save_artifact("research_report")' in msg
    assert 'paste_artifact("research_report")' in msg
    assert 'save_artifact("build_prompt_1")' in msg
    assert 'paste_artifact("build_prompt_1")' in msg


def test_prompt_includes_needs_human_report_limit_and_finish() -> None:
    """Verify prompt includes NEEDS_HUMAN rule, notify_human, report_limit, and finish."""
    idea = "E-commerce checkout flow"
    msg = build_first_message(idea)

    assert "NEEDS_HUMAN:" in msg
    assert "notify_human" in msg
    assert "report_limit" in msg
    assert "service usage or limit messages" in msg
    assert "finish" in msg


def test_prompt_includes_graphify_tools_and_commands() -> None:
    """Verify prompt includes Graphify build, update, inspection tools and max 3 rounds."""
    idea = "Analytics dashboard"
    msg = build_first_message(idea)

    graph_tools = [
        "graph_build",
        "graph_update",
        "graph_report",
        "graph_query",
        "graph_explain",
        "graph_path",
    ]
    for tool in graph_tools:
        assert tool in msg, f"Expected tool '{tool}' in prompt"

    assert "call graph_build first time" in msg
    assert "graph_update after later rounds" in msg
    assert "Maximum 3 build rounds" in msg


def test_referenced_tool_names_match_tool_schema() -> None:
    """Verify PROMPT_TOOLS and mode-specific prompt tool sets match core.tool_schema without drift."""
    from core.pipeline import default_pipeline
    from core.prompts import prompt_tools_for_mode
    from core.tool_schema import ALL_TOOL_NAMES, TOOL_NAMES

    declared = set(ALL_TOOL_NAMES)
    assert PROMPT_TOOLS == declared

    expected_modes = (
        (False, False, 22),  # default / --plan-only / --demo
        (True, False, 23),   # --account-switch
        (False, True, 31),   # real browser workflow
    )
    for switch_enabled, browser_enabled, expected_count in expected_modes:
        schema_tools = set(
            TOOL_NAMES(switch_enabled=switch_enabled, browser_enabled=browser_enabled)
        )
        mode_prompt_tools = prompt_tools_for_mode(
            switch_enabled=switch_enabled,
            browser_enabled=browser_enabled,
        )
        assert len(schema_tools) == expected_count
        assert mode_prompt_tools == schema_tools
        assert schema_tools <= PROMPT_TOOLS

    # Every default pipeline instruction referencing browser/antigravity/snapshot tools stays within real mode.
    real_tools = set(TOOL_NAMES(switch_enabled=False, browser_enabled=True))
    pipe = default_pipeline()
    joined_instructions = "\n".join(s["instructions"] for s in pipe["stages"])
    for tool_name in (
        "browser_send_artifact",
        "browser_select_mode",
        "browser_wait_done",
        "browser_get_reply",
        "antigravity_open_workspace",
        "antigravity_send_artifact",
        "antigravity_wait_done",
        "graph_build",
        "graph_update",
        "snapshot_project",
        "notify_human",
    ):
        assert tool_name in joined_instructions
        assert tool_name in real_tools
        assert tool_name in PROMPT_TOOLS


def test_claude_bootstrap_architect_role_and_constraints() -> None:
    """Verify CLAUDE_BOOTSTRAP defines architect role, Antigravity builder, and negative constraints."""
    assert "architect and prompt-writer" in CLAUDE_BOOTSTRAP
    assert "Antigravity" in CLAUDE_BOOTSTRAP
    assert "You do NOT write or run code yourself" in CLAUDE_BOOTSTRAP
    assert "State what NOT to do" in CLAUDE_BOOTSTRAP
    assert "no placeholder code" in CLAUDE_BOOTSTRAP
    assert "{idea}" in CLAUDE_BOOTSTRAP

    formatted = CLAUDE_BOOTSTRAP.format(idea="My Cool App")
    assert "The user wants to build: My Cool App." in formatted
    assert "{idea}" not in formatted


def test_starting_instructions_structure() -> None:
    """Verify starting instructions format and sequence in build_first_message."""
    idea = "Data visualization toolkit"
    msg = build_first_message(idea)

    expected_suffix = f"User idea: {idea}\nStart now. Take a screenshot first."
    assert msg.endswith(expected_suffix)


def test_mandatory_escalation_rules_and_safety_guardrails() -> None:
    """Verify prompt mandates escalation for login, credentials, and destructive actions (I-007)."""
    from core.prompts import SYSTEM_PLAYBOOK, requires_human_escalation

    assert "MANDATORY ESCALATION" in SYSTEM_PLAYBOOK
    assert "Login, authentication, CAPTCHA, MFA, password, or credentials" in SYSTEM_PLAYBOOK
    assert "destructive action" in SYSTEM_PLAYBOOK

    assert requires_human_escalation("Please enter your password to continue") is True
    assert requires_human_escalation("Solve this captcha image") is True
    assert requires_human_escalation("Claude reply: NEEDS_HUMAN: approval needed") is True
    assert requires_human_escalation("run command: rm -rf /") is True
    assert requires_human_escalation("Normal status message: build complete") is False


def test_prompt_tools_and_mode_schemas_never_diverge() -> None:
    """PROMPT_TOOLS and prompt_tools_for_mode() stay synced with active schemas across 22 / 23 / 31 modes."""
    from core.prompts import prompt_tools_for_mode
    from core.tool_schema import get_tool_counts, TOOL_NAMES

    counts_default = get_tool_counts(account_switch=False, browser_enabled=False)
    counts_switch = get_tool_counts(account_switch=True, browser_enabled=False)
    counts_browser = get_tool_counts(account_switch=False, browser_enabled=True)

    assert len(prompt_tools_for_mode(False, False)) == counts_default["active_schema"] == 22
    assert len(prompt_tools_for_mode(True, False)) == counts_switch["active_schema"] == 23
    assert len(prompt_tools_for_mode(False, True)) == counts_browser["active_schema"] == 31
    assert len(PROMPT_TOOLS) == counts_browser["total_declared"] == 32
    assert PROMPT_TOOLS == (
        set(TOOL_NAMES(False, False))
        | set(TOOL_NAMES(True, False))
        | set(TOOL_NAMES(False, True))
    )

