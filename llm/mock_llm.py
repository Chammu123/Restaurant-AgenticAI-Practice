"""
Offline stand-in for Claude.

It returns objects shaped like a real Messages API response (content blocks of
type 'text' / 'tool_use', a stop_reason and usage), so the agent loop, tools and
hooks run exactly the same code path as with Claude. The *decision* of what to do
next comes from each agent's rule-based `mock_next()` method.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

_ids = itertools.count(1)


@dataclass
class Block:
    type: str
    text: str = ""
    id: str = ""
    name: str = ""
    input: dict = field(default_factory=dict)


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class Response:
    content: list
    stop_reason: str
    usage: Usage = field(default_factory=Usage)


class MockLLM:
    mode = "mock"

    def create(self, agent, messages: list, results: list) -> Response:
        task = messages[0]["content"]
        kind, *rest = agent.mock_next(task, results)
        if kind == "tool":
            name, tool_input = rest
            return Response([Block("tool_use", id=f"mock_{next(_ids)}", name=name, input=tool_input)],
                            "tool_use")
        return Response([Block("text", text=rest[0])], "end_turn")
