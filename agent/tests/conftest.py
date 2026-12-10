"""Pytest configuration and sys.path setup."""

import os
import sys

import pytest

# Ensure agent/ root is on sys.path so `import core...` works universally.
AGENT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if AGENT_DIR not in sys.path:
    sys.path.insert(0, AGENT_DIR)


@pytest.fixture(autouse=True)
def _allow_non_interactive_desktop_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Allow mocked real-mode CLI tests to run when pytest executes inside an isolated desktop."""
    monkeypatch.setenv("HUSH_ALLOW_NON_INTERACTIVE", "1")
