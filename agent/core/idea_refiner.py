"""Turn a rough idea into a clear, buildable brief with one model call."""

from __future__ import annotations

from typing import Any

MAX_IDEA_CHARS = 4000
MAX_BRIEF_CHARS = 2500

INSTRUCTION = """Rewrite the user's rough idea as a short, concrete build brief for a software agent.
Rules:
- Plain text only, no markdown, no headings, at most 140 words.
- Say what it is, who uses it, the 4 to 6 most important features, and the look and feel.
- Keep the user's intent. Do not add features that change the idea. Choose sensible defaults for anything unstated.
- Prefer something that works by opening index.html (plain HTML, CSS, JavaScript) unless the idea needs more.
- Output only the brief."""


def make_client(api_key: str) -> Any:
    from google import genai

    return genai.Client(api_key=api_key)


def refine_idea(idea: str, api_key: str, model: str, client: Any | None = None) -> str:
    """Return an improved brief. Raises ValueError for empty input and RuntimeError if the model gives nothing."""
    idea = " ".join(idea.split())[:MAX_IDEA_CHARS]
    if not idea:
        raise ValueError("Type a rough idea first.")
    client = client or make_client(api_key)
    resp = client.models.generate_content(model=model, contents=f"{INSTRUCTION}\n\nRough idea: {idea}")
    text = " ".join((getattr(resp, "text", "") or "").split())
    if not text:
        raise RuntimeError("The model returned nothing. Try again in a moment.")
    return text[:MAX_BRIEF_CHARS]
