"""Human-in-the-loop: a real person approves large discounts."""

import sys

from hooks.hook_manager import DISCOUNT_REQUESTED, HookResult, hooks
from tools.restaurant_tools import PRICING


@hooks.on(DISCOUNT_REQUESTED)
def approve_discount(e):
    limit = PRICING["auto_approved_discount_percent"]
    if e["percent"] <= limit:
        return None  # small discounts are auto-approved
    mode = hooks.context.get("approval", "ask")
    if mode == "yes":
        answer = "y"
    elif mode == "no" or not sys.stdin.isatty():
        answer = "n"
    else:
        answer = input(f"\n\033[1m  HUMAN APPROVAL: allow {e['percent']}% discount "
                       f"({e['reason']})? [y/N] \033[0m").strip().lower()
    from hooks.logging_hooks import _print
    _print(f"[33m   * human approval for {e['percent']}%: {'APPROVED' if answer == 'y' else 'DECLINED'}[0m")
    hooks.context.setdefault("approvals", []).append({"percent": e["percent"], "approved": answer == "y"})
    if answer != "y":
        return HookResult(allow=False, reason=f"Human manager declined {e['percent']}%; "
                                              f"max auto-approved is {limit}%")
