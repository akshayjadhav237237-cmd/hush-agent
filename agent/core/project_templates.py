"""Built-in project template presets for ``--template`` and ``--list-templates``.

Each preset supplies a stack, folder layout, build prompts, and done criteria.
Template text is appended to run prompts without modifying playbook safety rules.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class TemplateError(ValueError):
    """Raised when a requested project template name is unknown."""


@dataclass(frozen=True)
class ProjectTemplate:
    """Definition of a single project template preset."""

    id: str
    name: str
    description: str
    stack: tuple[str, ...]
    folder_layout: tuple[str, ...]
    build_prompts: tuple[str, ...]
    done_criteria: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable copy of this template."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "stack": list(self.stack),
            "folder_layout": list(self.folder_layout),
            "build_prompts": list(self.build_prompts),
            "done_criteria": list(self.done_criteria),
        }


PROJECT_TEMPLATES: dict[str, ProjectTemplate] = {
    "web-app": ProjectTemplate(
        id="web-app",
        name="Web App",
        description="Interactive browser application with client state, views, and local storage.",
        stack=(
            "HTML5",
            "CSS3",
            "Vanilla JavaScript (ES modules)",
            "localStorage for persistence",
        ),
        folder_layout=(
            "index.html",
            "css/styles.css",
            "js/app.js",
            "js/state.js",
            "js/views.js",
            "README.md",
        ),
        build_prompts=(
            "Build the app shell in index.html with semantic landmarks and clear navigation.",
            "Keep state updates in js/state.js with create, edit, filter, and delete actions.",
            "Render UI views in js/views.js without inline event handlers or placeholder data.",
            "Style responsive desktop and mobile layouts in css/styles.css with keyboard focus states.",
        ),
        done_criteria=(
            "Opening index.html loads the app with zero console errors.",
            "Core user actions update the DOM and persist across page reloads.",
            "All local script, stylesheet, and asset references exist.",
            "README.md explains how to open and use the app.",
        ),
    ),
    "cli-tool": ProjectTemplate(
        id="cli-tool",
        name="CLI Tool",
        description="Python command-line utility using argparse, clean exit codes, and unit tests.",
        stack=(
            "Python 3.12 standard library",
            "argparse for subcommands and flags",
            "unittest for automated checks",
        ),
        folder_layout=(
            "src/cli.py",
            "src/core.py",
            "tests/test_cli.py",
            "README.md",
        ),
        build_prompts=(
            "Put core logic in src/core.py as small, testable functions with explicit types.",
            "Build the argparse interface in src/cli.py with --help text and non-zero exit codes on errors.",
            "Support machine-readable --json output where appropriate.",
            "Add unittest cases in tests/test_cli.py covering normal inputs, flags, and error paths.",
        ),
        done_criteria=(
            "python -m unittest passes all tests.",
            "--help prints clear usage and exits with code 0.",
            "Invalid arguments print a clear error message and exit non-zero.",
            "README.md documents installation, flags, and example commands.",
        ),
    ),
    "api-service": ProjectTemplate(
        id="api-service",
        name="API Service",
        description="Lightweight JSON HTTP service with routing, input validation, and smoke tests.",
        stack=(
            "Python 3.12 standard library (http.server, json)",
            "In-memory or JSON file store",
            "unittest for endpoint checks",
        ),
        folder_layout=(
            "src/server.py",
            "src/handlers.py",
            "src/store.py",
            "tests/test_api.py",
            "README.md",
        ),
        build_prompts=(
            "Implement data storage and validation helpers in src/store.py.",
            "Define JSON request and response handlers in src/handlers.py with proper HTTP status codes.",
            "Wire routes including /health and resource endpoints in src/server.py.",
            "Write tests in tests/test_api.py covering health, valid CRUD calls, malformed JSON, and 404 cases.",
        ),
        done_criteria=(
            "GET /health returns HTTP 200 with a JSON status body.",
            "Invalid payloads return HTTP 400 and unknown routes return HTTP 404.",
            "python -m unittest passes without external network access.",
            "README.md lists all endpoints, request shapes, and run instructions.",
        ),
    ),
    "pwa": ProjectTemplate(
        id="pwa",
        name="Progressive Web App",
        description="Installable web app with web manifest, service worker cache, and offline fallback.",
        stack=(
            "HTML5",
            "CSS3",
            "Vanilla JavaScript",
            "Web App Manifest (manifest.webmanifest)",
            "Service Worker (sw.js)",
        ),
        folder_layout=(
            "index.html",
            "offline.html",
            "manifest.webmanifest",
            "sw.js",
            "css/styles.css",
            "js/app.js",
            "icons/",
            "README.md",
        ),
        build_prompts=(
            "Create manifest.webmanifest with name, short_name, start_url, display, theme_color, and icons.",
            "Implement sw.js to cache the app shell, prune old cache versions, and serve offline.html on failed navigations.",
            "Register sw.js safely in js/app.js and handle offline status in the UI.",
            "Add responsive styles in css/styles.css with touch-friendly tap targets.",
        ),
        done_criteria=(
            "manifest.webmanifest is valid JSON and linked from index.html.",
            "sw.js defines install, activate, and fetch handlers with explicit cache versioning.",
            "All files listed in the precache array exist in the project.",
            "README.md explains how to serve the app locally over HTTP for service worker support.",
        ),
    ),
    "landing-page": ProjectTemplate(
        id="landing-page",
        name="Landing Page",
        description="Static single-page marketing site with plain copy, clear sections, and responsive layout.",
        stack=(
            "HTML5",
            "CSS3 (custom properties, Grid, Flexbox)",
            "Minimal Vanilla JavaScript for progressive interaction",
        ),
        folder_layout=(
            "index.html",
            "css/styles.css",
            "js/main.js",
            "assets/",
            "README.md",
        ),
        build_prompts=(
            "Structure index.html with header navigation, hero, features, how-it-works, FAQ, and footer sections.",
            "Write plain, specific copy in short sentences with clear primary and secondary actions.",
            "Style mobile-first layouts, type scale, spacing, and contrast in css/styles.css.",
            "Add only needed progressive behavior (such as mobile menu toggle or FAQ disclosure) in js/main.js.",
        ),
        done_criteria=(
            "index.html renders cleanly on both desktop and mobile viewports without horizontal overflow.",
            "Interactive controls work with keyboard navigation and visible focus rings.",
            "All local links, stylesheets, scripts, and assets resolve to existing files.",
            "README.md explains how to preview and edit the page.",
        ),
    ),
}

TEMPLATE_IDS: tuple[str, ...] = tuple(PROJECT_TEMPLATES.keys())


def list_templates() -> list[ProjectTemplate]:
    """Return all built-in templates in display order."""
    return list(PROJECT_TEMPLATES.values())


def get_template(template_id: str) -> ProjectTemplate:
    """Resolve a template ID or raise ``TemplateError`` listing valid choices."""
    raw = str(template_id or "").strip()
    key = raw.lower()
    template = PROJECT_TEMPLATES.get(key)
    if template is None:
        valid = ", ".join(TEMPLATE_IDS)
        raise TemplateError(f"Unknown template '{raw}'. Choose from: {valid}")
    return template


def format_template_list() -> str:
    """Format all built-in templates as plain text for ``--list-templates``."""
    lines = ["Available project templates:"]
    for tpl in PROJECT_TEMPLATES.values():
        lines.append(f"  {tpl.id:<14} {tpl.name} - {tpl.description}")
    lines.append("")
    lines.append("Usage: orchestrator.py --template <name> \"<your idea>\"")
    return "\n".join(lines)


def format_template_context(template: ProjectTemplate) -> str:
    """Format a selected template into a prompt section safe to append to run prompts."""
    stack_lines = "\n".join(f"- {item}" for item in template.stack)
    layout_lines = "\n".join(f"- {item}" for item in template.folder_layout)
    prompt_lines = "\n".join(f"{idx}. {item}" for idx, item in enumerate(template.build_prompts, start=1))
    criteria_lines = "\n".join(f"- {item}" for item in template.done_criteria)
    return (
        f"PROJECT TEMPLATE: {template.name} ({template.id})\n"
        f"{template.description}\n\n"
        f"Preferred stack:\n{stack_lines}\n\n"
        f"Suggested folder layout:\n{layout_lines}\n\n"
        f"Build steps:\n{prompt_lines}\n\n"
        f"Done criteria:\n{criteria_lines}"
    )


def inject_template_prompt(base_prompt: str, template: ProjectTemplate | None) -> str:
    """Attach template guidance to ``base_prompt`` without altering existing safety rules."""
    if template is None:
        return base_prompt
    context = format_template_context(template)
    marker = "\nStart now."
    if marker in base_prompt:
        head, tail = base_prompt.rsplit(marker, 1)
        return f"{head}\n\n{context}\n{marker}{tail}"
    return f"{base_prompt}\n\n{context}"
