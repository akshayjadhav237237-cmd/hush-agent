"""Constants and configuration paths for the Hush agent."""

import os

AGENT_DIR: str = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Where the program's code lives (above) is separate from where its data lives. By default both are the agent/ folder.
# Set HUSH_HOME to keep runs, settings and the workspace somewhere else, for example a Docker volume mounted at /data.
DATA_DIR: str = os.path.abspath(os.getenv("HUSH_HOME", "").strip() or AGENT_DIR)
RUNS_DIR: str = os.path.join(DATA_DIR, "runs")
WORKSPACE_DIR: str = os.path.join(DATA_DIR, "workspace")

EXIT_OK: int = 0
EXIT_ERROR: int = 1
EXIT_FAILSAFE: int = 2
EXIT_KILL: int = 3
EXIT_MAX_STEPS: int = 4
EXIT_MODEL_FAILURE: int = 5
EXIT_HUMAN_TIMEOUT: int = 5
EXIT_NO_INTERACTIVE_DESKTOP: int = 6
EXIT_KILLTEST_TIMEOUT: int = 7

DEFAULT_PROVIDER: str = "gemma"
DEFAULT_MODEL: str = os.getenv("GEMMA_MODEL", "gemini-3.5-flash-lite")
FALLBACK_MODEL: str = os.getenv("GEMMA_FALLBACK_MODEL", "gemma-4-26b-a4b-it")
OPENAI_MODEL: str = os.getenv("OPENAI_MODEL", "gpt-4o")
PROVIDERS: tuple[str, ...] = ("gemma", "openai")
MAX_STEPS_DEFAULT: int = 80
KEEP_SCREENSHOTS: int = 2
SHOT_WIDTH: int = 1280


def get_configured_provider(explicit: str | None = None) -> str:
    """Resolve provider from explicit argument, HUSH_PROVIDER env var, or DEFAULT_PROVIDER."""
    if explicit is not None and explicit.strip():
        return explicit.strip().lower()
    env_prov = os.getenv("HUSH_PROVIDER", "").strip().lower()
    return env_prov or DEFAULT_PROVIDER


def get_configured_model(provider: str | None = None, explicit: str | None = None) -> str:
    """Resolve active model from explicit argument or runtime env overrides."""
    if explicit is not None and explicit.strip():
        return explicit.strip()
    prov = get_configured_provider(provider)
    if prov == "openai":
        return os.getenv("OPENAI_MODEL", "").strip() or os.getenv("HUSH_MODEL", "").strip() or OPENAI_MODEL
    return os.getenv("GEMMA_MODEL", "").strip() or os.getenv("HUSH_MODEL", "").strip() or DEFAULT_MODEL


def get_fallback_model() -> str:
    """Resolve fallback Gemini/Gemma model from GEMMA_FALLBACK_MODEL or FALLBACK_MODEL."""
    return os.getenv("GEMMA_FALLBACK_MODEL", "").strip() or FALLBACK_MODEL


def resolve_project_dir(mode: str, run_dir: str) -> str:
    """Resolve and ensure the target project directory exists."""
    env_dir = os.getenv("PROJECT_DIR")
    if env_dir:
        target = os.path.abspath(env_dir)
    elif mode == "demo":
        target = os.path.abspath(os.path.join(run_dir, "project"))
    else:
        target = os.path.abspath(os.path.join(WORKSPACE_DIR, "project"))

    os.makedirs(target, exist_ok=True)
    return target


EXIT_STUCK: int = 8
EXIT_BUDGET: int = 9  # a model-usage cap (--max-tokens, --max-calls, daily limits) was reached
