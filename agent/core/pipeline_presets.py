"""Built-in library of validated Hush pipeline presets.

Each preset is built from :func:`core.pipeline.default_pipeline` and validated
through :func:`core.pipeline.validate_pipeline`. All public helpers return deep
copies so callers may mutate results without affecting subsequent calls.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from core.pipeline import default_pipeline, validate_pipeline


def _find_stage(pipeline: dict[str, Any], stage_id: str) -> dict[str, Any]:
    for stage in pipeline["stages"]:
        if stage["id"] == stage_id:
            return stage
    raise KeyError(f"Unknown stage id '{stage_id}' in default pipeline.")


def _build_full_research() -> dict[str, Any]:
    return validate_pipeline(default_pipeline())


def _build_quick_prototype() -> dict[str, Any]:
    pipe = default_pipeline()
    pipe["max_build_rounds"] = 1

    deep_research = _find_stage(pipe, "deep_research")
    deep_research["enabled"] = False

    build_spec = _find_stage(pipe, "build_spec")
    build_spec["instructions"] = (
        'browser_send_artifact(app="claude", artifact_name="research_prompt", preface="Skipping deep '
        "research for a quick prototype. Using this brief, write build prompt 1 for the Antigravity "
        'coding agent: minimal working slice, exact files, and acceptance criteria."). Then '
        'browser_wait_done(app="claude") and browser_get_reply(app="claude", artifact_name="build_prompt_1").'
    )
    build_spec["demo_instructions"] = (
        'Return to the Claude chat. Paste the brief via paste_artifact("research_prompt"), ask for a '
        "minimal prototype build prompt 1 for Antigravity, wait until the reply finishes, copy the "
        'reply, and call save_artifact("build_prompt_1").'
    )
    return validate_pipeline(pipe)


def _build_test_driven() -> dict[str, Any]:
    pipe = default_pipeline()
    pipe["max_build_rounds"] = 2

    build_spec = _find_stage(pipe, "build_spec")
    build_spec["instructions"] = (
        build_spec["instructions"]
        + " Specify unit and integration tests first, define clear test acceptance criteria, and require "
        "all tests to pass before finishing."
    )
    build_spec["demo_instructions"] = (
        build_spec["demo_instructions"]
        + " Require a test-first plan and passing automated tests before completion."
    )

    build = _find_stage(pipe, "build")
    build["instructions"] = (
        build["instructions"]
        + " Write automated tests alongside or before implementation and verify the full test suite passes "
        "with zero failures before concluding this stage."
    )
    build["demo_instructions"] = (
        build["demo_instructions"]
        + " Ensure automated tests are written and run to passing status before finishing."
    )

    graph_review = _find_stage(pipe, "graph_review")
    graph_review["instructions"] = (
        graph_review["instructions"]
        + " Only reply DONE when the test suite is present and passing; otherwise request fixes and tests "
        "in build prompt N+1."
    )
    return validate_pipeline(pipe)


def _build_docs_first() -> dict[str, Any]:
    pipe = default_pipeline()
    pipe["max_build_rounds"] = 1

    build_spec = _find_stage(pipe, "build_spec")
    build_spec["instructions"] = (
        build_spec["instructions"]
        + " Start by specifying documentation deliverables (README updates, usage examples, API/module "
        "docstrings, and setup steps) before or alongside implementation files."
    )
    build_spec["demo_instructions"] = (
        build_spec["demo_instructions"]
        + " Include explicit documentation deliverables (README, docstrings, usage examples)."
    )

    build = _find_stage(pipe, "build")
    build["instructions"] = (
        build["instructions"]
        + " Write or update documentation (README, module/function docstrings, and usage examples) first "
        "and keep implementation aligned with the documented behavior."
    )
    build["demo_instructions"] = (
        build["demo_instructions"]
        + " Draft or update README, docstrings, and usage examples before completing the build."
    )
    return validate_pipeline(pipe)


_PRESET_SPECS: tuple[tuple[str, str, str, Callable[[], dict[str, Any]]], ...] = (
    (
        "full-research",
        "Full Research",
        "Full default pipeline with research brief, Gemini deep research, architecture spec, build, and code graph review.",
        _build_full_research,
    ),
    (
        "quick-prototype",
        "Quick Prototype",
        "Skips Deep Research for a faster single-round build loop from the brief directly to spec and prototype.",
        _build_quick_prototype,
    ),
    (
        "test-driven",
        "Test-Driven",
        "Emphasizes writing and passing automated tests before finishing each build round.",
        _build_test_driven,
    ),
    (
        "docs-first",
        "Docs-First",
        "Adds explicit documentation instructions to the build stages for a single focused round.",
        _build_docs_first,
    ),
)

_PRESETS: dict[str, dict[str, Any]] = {
    preset_id: {
        "id": preset_id,
        "name": name,
        "description": description,
        "pipeline": builder(),
    }
    for preset_id, name, description, builder in _PRESET_SPECS
}


def list_presets() -> list[dict[str, Any]]:
    """Return summary metadata for all built-in pipeline presets."""
    return [
        {
            "id": entry["id"],
            "name": entry["name"],
            "description": entry["description"],
            "max_build_rounds": entry["pipeline"]["max_build_rounds"],
            "enabled_stages": [stage["id"] for stage in entry["pipeline"]["stages"] if stage["enabled"]],
        }
        for entry in _PRESETS.values()
    ]


def get_preset(preset_id: str) -> dict[str, Any]:
    """Return a deep copy of a built-in preset by id.

    Raises:
        KeyError: If ``preset_id`` does not match any built-in preset.
    """
    entry = _PRESETS[preset_id]
    return copy.deepcopy(entry)
