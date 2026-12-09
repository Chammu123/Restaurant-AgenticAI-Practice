"""Real Claude backend (needs ANTHROPIC_API_KEY or an `ant auth login` profile)."""

from __future__ import annotations

import anthropic

from config import MODEL


class ClaudeLLM:
    mode = "claude"

    def __init__(self, api_key: str | None = None):
        # No key given -> the SDK reads ANTHROPIC_API_KEY / an `ant auth login` profile.
        self.client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()

    def create(self, agent, messages: list, results: list):
        # Beta endpoint only for server-side refusal fallbacks: if the model
        # declines, the API retries on a fallback model inside the same call.
        return self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=agent.system_prompt,
            tools=agent.tool_schemas(),
            messages=messages,
            output_config={"effort": agent.effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
