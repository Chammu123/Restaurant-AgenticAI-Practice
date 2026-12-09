"""
BaseAgent - the shared agent loop.

    task -> LLM decides -> (tool call -> hooks -> tool -> result)* -> final report

The same loop runs with the real Claude backend or the offline mock backend.
Every tool call goes through `before_tool_call` / `after_tool_call` hooks,
so guardrails can block it and loggers can observe it.
"""

from __future__ import annotations

import json

from config import MAX_AGENT_STEPS, SPECIALIST_EFFORT
from hooks.hook_manager import (
    AFTER_LLM_CALL, AFTER_TOOL_CALL, BEFORE_TOOL_CALL, ON_CONFLICT, ON_ERROR, hooks,
)
from tools.restaurant_tools import Tool


class BaseAgent:
    name: str = "agent"
    role: str = ""
    system_prompt: str = ""
    effort: str = SPECIALIST_EFFORT

    def __init__(self, llm, tools: list[Tool] | None = None):
        self.llm = llm
        self.tools: dict[str, Tool] = {t.name: t for t in (tools or [])}

    # ------------------------------------------------------------------ #
    def tool_schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    def mock_next(self, task: str, results: list[dict]):
        """Offline brain. Return ('tool', name, input) or ('final', text).

        `results` holds every tool call made so far for this task:
        [{'tool': name, 'input': {...}, 'result': {...}}, ...]
        """
        raise NotImplementedError

    # ------------------------------------------------------------------ #
    def run(self, task: str) -> str:
        messages: list[dict] = [{"role": "user", "content": task}]
        results: list[dict] = []

        for _ in range(MAX_AGENT_STEPS):
            try:
                response = self.llm.create(self, messages, results)
            except Exception as exc:
                hooks.emit(ON_ERROR, {"agent": self.name, "error": repr(exc)})
                return f"{self.name} could not complete the task: {exc}"

            usage = getattr(response, "usage", None)
            hooks.emit(AFTER_LLM_CALL, {
                "agent": self.name,
                "input_tokens": getattr(usage, "input_tokens", 0) or 0,
                "output_tokens": getattr(usage, "output_tokens", 0) or 0,
            })

            if response.stop_reason == "refusal":
                return f"{self.name} declined this task."

            tool_uses = [b for b in response.content if b.type == "tool_use"]
            if not tool_uses:  # end_turn / max_tokens -> final report
                return "".join(b.text for b in response.content if b.type == "text").strip()

            # Keep the full assistant content (thinking blocks included).
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for tu in tool_uses:
                output, is_error = self._execute(tu.name, tu.input)
                results.append({"tool": tu.name, "input": tu.input, "result": output})
                tool_results.append({"type": "tool_result", "tool_use_id": tu.id,
                                     "content": json.dumps(output), "is_error": is_error})
            # All results of one turn go back in a single user message.
            messages.append({"role": "user", "content": tool_results})

        return f"{self.name} stopped after {MAX_AGENT_STEPS} steps."

    def _execute(self, name: str, tool_input: dict) -> tuple[dict, bool]:
        tool = self.tools.get(name)
        if tool is None:
            return {"error": f"Unknown tool {name}"}, True

        gate = hooks.emit(BEFORE_TOOL_CALL, {"agent": self.name, "tool": name, "input": tool_input})
        if not gate.allow:
            hooks.emit(ON_CONFLICT, {"agent": self.name, "detail": f"BLOCKED {name}: {gate.reason}"})
            return {"error": gate.reason, "blocked_by_hook": True}, True
        tool_input = gate.data.get("input", tool_input)  # hooks may modify input

        try:
            output = tool.fn(**tool_input)
        except Exception as exc:
            hooks.emit(ON_ERROR, {"agent": self.name, "error": f"{name}: {exc!r}"})
            return {"error": f"{name} failed: {exc}"}, True

        hooks.emit(AFTER_TOOL_CALL, {"agent": self.name, "tool": name, "output": output})
        return output, "error" in output


def called(results: list[dict], tool: str) -> list[dict]:
    """Helper for mock brains: all previous calls of `tool`."""
    return [r for r in results if r["tool"] == tool]
