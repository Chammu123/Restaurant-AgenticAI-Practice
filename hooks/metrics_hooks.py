"""Observe-only hooks: time, LLM calls and tokens per agent."""

import time

from hooks.hook_manager import (
    AFTER_LLM_CALL, BEFORE_DELEGATE, ON_AGENT_REPORT, ON_REQUEST_RECEIVED,
    ON_SESSION_END, hooks,
)


def _m():
    return hooks.context.setdefault("metrics", {})


@hooks.on(ON_REQUEST_RECEIVED)
def start_clock(e):
    hooks.context["t0"] = time.perf_counter()


@hooks.on(BEFORE_DELEGATE)
def start_agent_timer(e):
    hooks.context.setdefault("timers", {})[e["agent"]] = time.perf_counter()


@hooks.on(ON_AGENT_REPORT)
def stop_agent_timer(e):
    t0 = hooks.context.get("timers", {}).pop(e["agent"], None)
    if t0 is not None:
        stats = _m().setdefault(e["agent"], {"calls": 0, "llm_calls": 0, "in": 0, "out": 0, "secs": 0.0})
        stats["calls"] += 1
        stats["secs"] += time.perf_counter() - t0


@hooks.on(AFTER_LLM_CALL)
def count_tokens(e):
    stats = _m().setdefault(e["agent"], {"calls": 0, "llm_calls": 0, "in": 0, "out": 0, "secs": 0.0})
    stats["llm_calls"] += 1
    stats["in"] += e.get("input_tokens", 0)
    stats["out"] += e.get("output_tokens", 0)


@hooks.on(ON_SESSION_END)
def print_summary(e):
    from hooks.logging_hooks import QUIET
    if QUIET["on"]:
        return
    total = time.perf_counter() - hooks.context.get("t0", time.perf_counter())
    print("\n\033[90m--- Session metrics " + "-" * 44)
    print(f"{'agent':<12}{'tasks':>6}{'LLM calls':>11}{'in tok':>9}{'out tok':>9}{'secs':>8}")
    for agent, s in _m().items():
        print(f"{agent:<12}{s['calls']:>6}{s['llm_calls']:>11}{s['in']:>9}{s['out']:>9}{s['secs']:>8.2f}")
    print(f"total time: {total:.2f}s   mode: {e.get('mode')}\033[0m")
