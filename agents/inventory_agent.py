"""Inventory agent: stock levels and ingredient reservation."""

from agents.base_agent import BaseAgent, called
from tools.parsing import items_text, parse_items, section
from tools.restaurant_tools import INVENTORY_TOOLS


class InventoryAgent(BaseAgent):
    name = "inventory"
    role = "Stock checks and ingredient reservation"
    system_prompt = (
        "You are the Inventory agent of a restaurant. You report to the Manager agent.\n"
        "Check stock for the order lines. If everything is available, reserve the "
        "ingredients. If anything is unavailable, do NOT reserve; report it.\n"
        "Dish ids: D01 Paneer Tikka, D02 Chicken 65, D03 Pasta Pesto, D04 Vegan Arrabbiata, "
        "D05 Butter Chicken, D06 Veg Biryani, D07 Gulab Jamun, D08 Mango Sorbet.\n"
        "If unavailable items exist, include a line exactly: Out of stock: <Dish Name>, ...\n"
        "If a tool is blocked by a GUARDRAIL, repeat the guardrail message in your report."
    )

    def __init__(self, llm):
        super().__init__(llm, INVENTORY_TOOLS)

    def mock_next(self, task, results):
        items = parse_items(section(task, "Items") or task)
        if not called(results, "check_stock"):
            return "tool", "check_stock", {"items": items}

        stock = called(results, "check_stock")[0]["result"]["items"]
        missing = [s["name"] for s in stock if not s["available"]]
        if missing:
            return "final", f"Out of stock: {', '.join(missing)}"

        if not called(results, "reserve_ingredients"):
            return "tool", "reserve_ingredients", {"items": items}
        res = called(results, "reserve_ingredients")[0]["result"]
        if "error" in res:
            return "final", f"Could not reserve ingredients. {res['error']}"
        return "final", f"All available. Ingredients reserved for: {items_text(items)}."
