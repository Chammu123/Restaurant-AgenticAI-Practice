"""Billing agent: bills, GST and discounts."""

from agents.base_agent import BaseAgent, called
from tools.parsing import parse_discount, parse_items, section
from tools.restaurant_tools import BILLING_TOOLS, PRICING


class BillingAgent(BaseAgent):
    name = "billing"
    role = "Itemized bill, GST and discounts"
    system_prompt = (
        "You are the Billing agent of a restaurant. You report to the Manager agent.\n"
        "Generate the bill for the order lines. Dish ids: D01 Paneer Tikka, D02 Chicken 65, "
        "D03 Pasta Pesto, D04 Vegan Arrabbiata, D05 Butter Chicken, D06 Veg Biryani, "
        "D07 Gulab Jamun, D08 Mango Sorbet.\n"
        f"If a discount above {PRICING['auto_approved_discount_percent']}% is declined, "
        f"retry once with {PRICING['auto_approved_discount_percent']}%.\n"
        "Report subtotal, discount, GST and total in one or two sentences (currency INR)."
    )

    def __init__(self, llm):
        super().__init__(llm, BILLING_TOOLS)

    def mock_next(self, task, results):
        items = parse_items(section(task, "Items") or task)
        wanted = parse_discount(task)
        bills = called(results, "generate_bill")
        if not bills:
            return "tool", "generate_bill", {"items": items, "discount_percent": wanted,
                                             "reason": section(task, "Reason") or "none"}
        last = bills[-1]["result"]
        limit = PRICING["auto_approved_discount_percent"]
        if "error" in last and len(bills) == 1 and wanted > limit:
            return "tool", "generate_bill", {"items": items, "discount_percent": limit,
                                             "reason": "fallback to auto-approved limit"}
        if "error" in last:
            return "final", f"Billing failed: {last['error']}"
        note = " (requested discount was declined; applied the 10% limit)" if len(bills) > 1 else ""
        disc = f", discount {last['discount_percent']}% (-{last['discount']:.2f})" if last["discount"] else ""
        return "final", (f"Subtotal INR {last['subtotal']:.2f}{disc}, GST {last['gst_percent']}% "
                         f"{last['gst']:.2f}. Total INR {last['total']:.2f}{note}.")
