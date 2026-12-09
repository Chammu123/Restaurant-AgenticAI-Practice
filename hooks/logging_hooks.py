"""Observe-only hooks: print a colored trace of every handoff."""

import os

from hooks.hook_manager import *  # noqa: F401,F403  (event names)
from hooks.hook_manager import hooks

os.system("")  # enables ANSI colors in the Windows console

C = {"manager": "\033[95m", "waiter": "\033[94m", "chef": "\033[93m",
     "inventory": "\033[92m", "billing": "\033[96m", "reservation": "\033[91m",
     "hook": "\033[90m", "biz": "\033[33m", "end": "\033[0m", "bold": "\033[1m"}


def _c(name: str, text: str) -> str:
    return f"{C.get(name, '')}{text}{C['end']}"


def _short(text: str, n: int = 160) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 3] + "..."


QUIET = {"on": False}  # the web UI turns console printing off


def _print(*a):
    if not QUIET["on"]:
        print(*a)


@hooks.on(ON_REQUEST_RECEIVED)
def log_request(e):
    _print(_c("bold", f"\n Customer: {e['message']}\n"))


@hooks.on(ON_PLAN_CREATED)
def log_plan(e):
    _print(_c("manager", "[Manager] Plan:"))
    for i, step in enumerate(e["steps"], 1):
        _print(_c("manager", f"   {i}. {step['agent']:<12} -> {step['task']}"))


@hooks.on(BEFORE_DELEGATE)
def log_delegate(e):
    _print(_c(e["agent"], f"[Manager -> {e['agent'].title()}] {_short(e['task'])}"))


@hooks.on(BEFORE_TOOL_CALL)
def log_tool(e):
    if e["agent"] == "manager" and e["tool"] != "record_complaint":
        return  # delegations are already shown as handoffs
    _print(_c(e["agent"], f"     . {e['agent']} uses {e['tool']}({_short(e['input'], 110)})"))


@hooks.on(ON_AGENT_REPORT)
def log_report(e):
    _print(_c(e["agent"], f"[{e['agent'].title()} -> Manager] {_short(e['report'], 220)}"))


@hooks.on(ON_CONFLICT)
def log_conflict(e):
    _print(_c("biz", f"   ! CONFLICT: {e['detail']}"))


@hooks.on(ON_ERROR)
def log_error(e):
    _print(_c("reservation", f"   x ERROR in {e.get('agent')}: {e['error']}"))


def _biz(label):
    def fn(e):
        detail = {k: v for k, v in e.items() if k != "event"}
        _print(_c("biz", f"   * event {label}: {_short(detail, 140)}"))
    fn.__name__ = f"log_{label}"
    return fn


for _ev in (ALLERGY_DETECTED, LOW_STOCK, OUT_OF_STOCK, RESERVATION_FULL,
            DISCOUNT_REQUESTED, BILL_GENERATED, COMPLAINT_RECEIVED):
    hooks.on(_ev)(_biz(_ev))


# --------------------------------------------------------------------------- #
# Trace collector: records every event so the web UI can draw the timeline.
# --------------------------------------------------------------------------- #
def _collect(e):
    hooks.context.setdefault("trace", []).append(dict(e))


for _ev in (ON_REQUEST_RECEIVED, ON_PLAN_CREATED, BEFORE_DELEGATE, BEFORE_TOOL_CALL,
            AFTER_TOOL_CALL, ON_AGENT_REPORT, ON_CONFLICT, ON_ERROR, BEFORE_FINAL_RESPONSE,
            ALLERGY_DETECTED, LOW_STOCK, OUT_OF_STOCK, RESERVATION_FULL,
            DISCOUNT_REQUESTED, BILL_GENERATED, COMPLAINT_RECEIVED):
    hooks.on(_ev)(_collect)
