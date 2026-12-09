"""Hooks that BLOCK or MODIFY: safety rules enforced outside the agents."""

from hooks.hook_manager import (
    ALLERGY_DETECTED, BEFORE_FINAL_RESPONSE, BEFORE_TOOL_CALL,
    ON_REQUEST_RECEIVED, HookResult, hooks,
)

GUARDED_TOOLS = {"prepare_order", "generate_bill", "reserve_ingredients"}


@hooks.on(ON_REQUEST_RECEIVED)
def validate_input(e):
    msg = e["message"].strip()
    if not msg:
        return HookResult(allow=False, reason="Empty request")
    if len(msg) > 2000:
        return HookResult(allow=False, reason="Request too long")
    # Remember the allergy from the guest's own words, independent of any agent.
    from tools.parsing import parse_allergy
    allergy = parse_allergy(msg)
    if allergy:
        hooks.context.setdefault("allergies", set()).add(allergy)


@hooks.on(ALLERGY_DETECTED)
def remember_allergy(e):
    hooks.context.setdefault("allergies", set()).add(e["allergen"])


@hooks.on(BEFORE_TOOL_CALL)
def block_allergen_dishes(e):
    """Even if an agent 'forgets', an unsafe dish can't reach the kitchen or bill."""
    if e["tool"] not in GUARDED_TOOLS:
        return None
    from tools.restaurant_tools import DISHES
    allergies = hooks.context.get("allergies", set())
    bad = [line["dish_id"] for line in e["input"].get("items", [])
           if allergies & set(DISHES.get(line["dish_id"], {}).get("allergens", []))]
    if bad:
        return HookResult(allow=False, reason=(
            f"GUARDRAIL: dishes {bad} contain {sorted(hooks.context['allergies'])} "
            "which the customer is allergic to. Replace them first."))


@hooks.on(BEFORE_TOOL_CALL)
def validate_quantities(e):
    for line in e["input"].get("items", []) or []:
        if line.get("qty", 0) <= 0:
            return HookResult(allow=False, reason=f"Invalid quantity in {line}")


@hooks.on(BEFORE_FINAL_RESPONSE)
def add_allergy_note(e):
    allergies = hooks.context.get("allergies")
    if allergies:
        note = (f"\n\nAllergy note: the kitchen has been told about your "
                f"{', '.join(sorted(allergies))} allergy.")
        return HookResult(data={**e, "response": e["response"] + note})
