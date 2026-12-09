"""Project settings."""

import os

MODEL = os.getenv("RESTAURANT_MODEL", "claude-opus-5-5")
MANAGER_EFFORT = "medium"     # the manager plans and reasons
SPECIALIST_EFFORT = "low"     # specialists do narrow, simple jobs
MAX_AGENT_STEPS = 10          # safety cap on each agent's tool loop


def resolve_mode(requested: str = "auto") -> str:
    """'mock' (offline, no key) or 'claude' (real LLM)."""
    if requested in ("mock", "claude"):
        return requested
    has_creds = os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")
    return "claude" if has_creds else "mock"
