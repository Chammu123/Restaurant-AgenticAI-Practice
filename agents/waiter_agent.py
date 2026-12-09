"""Waiter / Menu agent: knows the menu, allergens and substitutes."""

from agents.base_agent import BaseAgent, called
from tools.parsing import items_text, parse_allergy, parse_items, section
from tools.restaurant_tools import DISHES, WAITER_TOOLS


class WaiterAgent(BaseAgent):
    name = "waiter"
    role = "Menu, diets, allergens and substitutions"
    system_prompt = (
        "You are the Waiter agent of a restaurant. You report to the Manager agent.\n"
        "Use your tools to check dishes against allergies and to find substitutes for "
        "unsafe or out-of-stock dishes. Never invent dishes that are not on the menu.\n"
        "Finish with a short report for the Manager. Its last line must be exactly:\n"
        "Confirmed items: <Dish Name> x<qty>, <Dish Name> x<qty>"
    )

    def __init__(self, llm):
        super().__init__(llm, WAITER_TOOLS)

    def mock_next(self, task, results):
        items = parse_items(section(task, "Items") or task)
        allergy = parse_allergy(task)
        ids = [i["dish_id"] for i in items]

        if allergy and not called(results, "check_allergens"):
            return "tool", "check_allergens", {"dish_ids": ids, "allergy": allergy}

        unsafe = [u["dish_id"] for r in called(results, "check_allergens")
                  for u in r["result"].get("unsafe", [])]
        out_of_stock = [i["dish_id"] for i in parse_items(section(task, "Substitute for"))]
        to_replace = list(dict.fromkeys(unsafe + out_of_stock))

        asked = {r["input"]["dish_id"] for r in called(results, "suggest_alternatives")}
        for dish_id in to_replace:
            if dish_id not in asked:
                return "tool", "suggest_alternatives", {"dish_id": dish_id, "avoid_allergen": allergy}

        # Build the final, safe order.
        swaps, notes = {}, []
        for r in called(results, "suggest_alternatives"):
            old = r["input"]["dish_id"]
            alts = r["result"].get("alternatives", [])
            why = f"contains {allergy}" if old in unsafe else "out of stock"
            if alts:
                swaps[old] = alts[0]["dish_id"]
                notes.append(f"Swapped {DISHES[old]['name']} -> {alts[0]['name']} ({why}).")
            else:
                swaps[old] = None
                notes.append(f"Removed {DISHES[old]['name']} ({why}, no safe substitute).")
        final: dict[str, int] = {}
        for line in items:
            new_id = swaps.get(line["dish_id"], line["dish_id"])
            if new_id:
                final[new_id] = final.get(new_id, 0) + line["qty"]
        confirmed = [{"dish_id": k, "qty": v} for k, v in final.items()]
        summary = " ".join(notes) or "All dishes are fine for this guest."
        return "final", f"{summary}\nConfirmed items: {items_text(confirmed)}"
