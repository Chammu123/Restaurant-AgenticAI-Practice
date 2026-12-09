"""
HookManager - a tiny event bus.

Agents call `hooks.emit(event, data)` at every important step.
Hooks registered with `@hooks.on(event)` can:
  * observe  -> return None
  * modify   -> return HookResult(data=new_data)
  * block    -> return HookResult(allow=False, reason="why")

The agents never import the individual hooks; they only emit events.
That separation is the whole point: logging, safety and business rules
live outside the agents' reasoning code.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

# ---- Lifecycle events (how the agents run) ---------------------------------
ON_REQUEST_RECEIVED = "on_request_received"
ON_PLAN_CREATED = "on_plan_created"
BEFORE_DELEGATE = "before_delegate"
ON_AGENT_REPORT = "on_agent_report"
BEFORE_TOOL_CALL = "before_tool_call"
AFTER_TOOL_CALL = "after_tool_call"
AFTER_LLM_CALL = "after_llm_call"
ON_CONFLICT = "on_conflict"
ON_ERROR = "on_error"
BEFORE_FINAL_RESPONSE = "before_final_response"
ON_SESSION_END = "on_session_end"

# ---- Restaurant (business) events ------------------------------------------
ALLERGY_DETECTED = "allergy_detected"
LOW_STOCK = "low_stock"
OUT_OF_STOCK = "out_of_stock"
RESERVATION_FULL = "reservation_full"
DISCOUNT_REQUESTED = "discount_requested"
BILL_GENERATED = "bill_generated"
COMPLAINT_RECEIVED = "complaint_received"


@dataclass
class HookResult:
    allow: bool = True
    data: Any = None
    reason: str = ""


@dataclass
class HookManager:
    _hooks: dict[str, list[Callable]] = field(default_factory=dict)
    # Shared, per-request scratchpad hooks can read/write
    # (e.g. detected allergies, timers, token counts).
    context: dict[str, Any] = field(default_factory=dict)

    def on(self, event: str):
        """Decorator: register `fn` to run whenever `event` is emitted."""
        def register(fn: Callable):
            self._hooks.setdefault(event, []).append(fn)
            return fn
        return register

    def emit(self, event: str, data: dict | None = None) -> HookResult:
        """Run every hook for `event` in registration order.

        The first hook that blocks stops the chain. Hooks that return
        modified data pass it on to the next hook.
        """
        data = dict(data or {})
        data.setdefault("event", event)
        for fn in self._hooks.get(event, []):
            try:
                result = fn(data)
            except Exception as exc:  # a broken hook must never crash the restaurant
                print(f"[hook error] {fn.__name__} on {event}: {exc}")
                continue
            if result is None:
                continue
            if not result.allow:
                return result
            if result.data is not None:
                data = result.data
        return HookResult(allow=True, data=data)

    def reset_context(self) -> None:
        self.context.clear()


hooks = HookManager()
