"""Chef agent: cooking, timings and kitchen status."""

from agents.base_agent import BaseAgent, called
from tools.parsing import parse_allergy, parse_items, section
from tools.restaurant_tools import CHEF_TOOLS


class ChefAgent(BaseAgent):
    name = "chef"
    role = "Cooking, prep time and kitchen status"
    system_prompt = (
        "You are the Head Chef agent of a restaurant. You report to the Manager agent.\n"
        "Send orders to the kitchen with any allergy notes, give prep times, or check "
        "the status of an existing order. Dish ids: D01 Paneer Tikka, D02 Chicken 65, "
        "D03 Pasta Pesto, D04 Vegan Arrabbiata, D05 Butter Chicken, D06 Veg Biryani, "
        "D07 Gulab Jamun, D08 Mango Sorbet.\n"
        "If a tool is blocked by a GUARDRAIL, do not retry; repeat the guardrail message "
        "in your report. Keep reports to 1-2 sentences."
    )

    def __init__(self, llm):
        super().__init__(llm, CHEF_TOOLS)

    def mock_next(self, task, results):
        if "status" in task.lower():
            if not called(results, "get_order_status"):
                return "tool", "get_order_status", {"order_ref": "current-table"}
            s = called(results, "get_order_status")[0]["result"]
            return "final", (f"Order is {s['status']}, delayed {s['delay_minutes']} min "
                             f"({s['reason']}). Ready in {s['ready_in_minutes']} min.")

        items = parse_items(section(task, "Items") or task)
        allergy = parse_allergy(task)
        if not called(results, "prepare_order"):
            notes = f"ALLERGY: {allergy}-free" if allergy else ""
            return "tool", "prepare_order", {"items": items, "notes": notes}
        r = called(results, "prepare_order")[0]["result"]
        if "error" in r:
            return "final", f"Could not start cooking. {r['error']}"
        return "final", f"Order is in the kitchen. Ready in about {r['ready_in_minutes']} minutes."
