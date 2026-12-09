"""
Manager agent - the orchestrator.

The manager never cooks, bills or books itself. Its only tools are:
  * submit_plan      - announce which specialists it will use (fires on_plan_created)
  * ask_<specialist> - delegate a task; the specialist runs its own loop and REPORTS BACK
  * record_complaint - log customer feedback

So "agents reporting to a manager" is literally: specialist.run(task) -> report,
returned to the manager as a tool result.
"""

from __future__ import annotations

from agents.base_agent import BaseAgent, called
from agents.billing_agent import BillingAgent
from agents.chef_agent import ChefAgent
from agents.inventory_agent import InventoryAgent
from agents.reservation_agent import ReservationAgent
from agents.waiter_agent import WaiterAgent
from config import MANAGER_EFFORT
from hooks.hook_manager import (
    BEFORE_DELEGATE, BEFORE_FINAL_RESPONSE, ON_AGENT_REPORT, ON_PLAN_CREATED,
    ON_REQUEST_RECEIVED, ON_SESSION_END, hooks,
)
from tools.parsing import (
    is_complaint, items_text, parse_allergy, parse_items, parse_party, parse_time, section,
)
from tools.restaurant_tools import Tool, _obj, record_complaint

SPECIALISTS = ("waiter", "inventory", "chef", "billing", "reservation")


class ManagerAgent(BaseAgent):
    name = "manager"
    role = "Plans, delegates, resolves conflicts, replies to the guest"
    effort = MANAGER_EFFORT
    system_prompt = (
        "You are the Restaurant Manager agent. You coordinate a team of specialist agents "
        "and NEVER do their work yourself:\n"
        "- waiter: menu, allergens, substitutions\n"
        "- inventory: stock checks and ingredient reservation\n"
        "- chef: cooking, prep time, order status\n"
        "- billing: bill, GST, discounts (above 10% needs human approval)\n"
        "- reservation: tables and time slots\n\n"
        "Process:\n"
        "1. First call submit_plan with the steps you intend to take.\n"
        "2. Delegate with the ask_* tools. In every food-related task include a line "
        "'Items: <Dish Name> x<qty>, ...' and, if relevant, 'Allergy: <allergen>'.\n"
        "3. Read each report. Resolve conflicts: allergy -> ask waiter to swap first; "
        "out of stock -> ask waiter for a substitute ('Substitute for: <Dish>') then "
        "re-check inventory; GUARDRAIL message -> fix the order and retry.\n"
        "4. Only send food to the chef after inventory reserved it, and bill last.\n"
        "5. For complaints: record_complaint, ask chef for order status, offer an apology "
        "discount via billing.\n"
        "Finish with a warm, concise reply to the guest summarising table, dishes "
        "(mention any swaps and why), ready time and bill total."
    )

    def __init__(self, llm, careless: bool = False):
        self.team = {a.name: a for a in (WaiterAgent(llm), InventoryAgent(llm), ChefAgent(llm),
                                          BillingAgent(llm), ReservationAgent(llm))}
        self.careless = careless  # mock only: skip the allergy check to demo the guardrail
        tools = [
            Tool("submit_plan", "Announce your plan before delegating.",
                 _obj({"steps": {"type": "array", "items": _obj({
                     "agent": {"type": "string", "enum": [*SPECIALISTS, "manager"]},
                     "task": {"type": "string"}})}}),
                 self._submit_plan),
            Tool("record_complaint", "Record a customer complaint for follow-up.",
                 _obj({"summary": {"type": "string"}}), record_complaint),
        ]
        for agent in self.team.values():
            tools.append(Tool(f"ask_{agent.name}",
                              f"Delegate a task to the {agent.name} agent ({agent.role}). "
                              "Returns its report.",
                              _obj({"task": {"type": "string"}}), self._delegator(agent)))
        super().__init__(llm, tools)

    # ------------------------------------------------------------------ #
    @staticmethod
    def _submit_plan(steps: list[dict]) -> dict:
        hooks.emit(ON_PLAN_CREATED, {"steps": steps})
        return {"accepted": True}

    @staticmethod
    def _delegator(agent: BaseAgent):
        def delegate(task: str) -> dict:
            gate = hooks.emit(BEFORE_DELEGATE, {"agent": agent.name, "task": task})
            if not gate.allow:
                return {"error": f"Delegation blocked: {gate.reason}"}
            report = agent.run(gate.data["task"])
            hooks.emit(ON_AGENT_REPORT, {"agent": agent.name, "task": task, "report": report})
            return {"agent": agent.name, "report": report}
        return delegate

    # ------------------------------------------------------------------ #
    def handle(self, message: str, approval: str = "ask") -> str:
        """Entry point for one customer request."""
        hooks.reset_context()
        hooks.context["approval"] = approval
        gate = hooks.emit(ON_REQUEST_RECEIVED, {"message": message})
        if not gate.allow:
            return f"Sorry, I can't process that: {gate.reason}"

        reply = self.run(message)

        final = hooks.emit(BEFORE_FINAL_RESPONSE, {"response": reply})
        reply = final.data["response"] if final.allow else f"(Response withheld: {final.reason})"
        hooks.emit(ON_SESSION_END, {"mode": self.llm.mode, "response": reply})
        return reply

    # ------------------------------------------------------------------ #
    # Offline brain: a rule-based manager that follows the same process.
    # ------------------------------------------------------------------ #
    def mock_next(self, task, results):
        items = parse_items(task)
        allergy = parse_allergy(task)
        party, time = parse_party(task), parse_time(task)
        complaint = is_complaint(task)
        food = lambda its: f"Items: {items_text(its)}" + (f"\nAllergy: {allergy}" if allergy else "")

        if not called(results, "submit_plan"):
            return "tool", "submit_plan", {"steps": self._mock_plan(items, allergy and not self.careless,
                                                                          party, time, complaint)}

        reports = {a: [r["result"].get("report", r["result"].get("error", ""))
                       for r in called(results, f"ask_{a}")] for a in SPECIALISTS}

        # ---- complaint flow ------------------------------------------------
        if complaint:
            if not called(results, "record_complaint"):
                return "tool", "record_complaint", {"summary": task[:300]}
            if not reports["chef"]:
                return "tool", "ask_chef", {"task": "Check the status of the current order."}
            if not reports["billing"]:
                return "tool", "ask_billing", {"task": "Apply a 15% apology discount for the delay.\n"
                                                       f"Reason: late order\n{food(items)}"}
            return "final", ("I'm truly sorry for the wait. " + reports["chef"][-1] + " "
                             "As an apology: " + reports["billing"][-1])

        # ---- order / booking flow: replay reports to find current state ----
        state = {"items": items, "need_waiter": bool(allergy) and not self.careless,
                 "oos": [], "inventory_ok": False, "chef_ok": False}
        for r in results:
            rep = r["result"].get("report", "")
            if r["tool"] == "ask_waiter":
                confirmed = parse_items(section(rep, "Confirmed items"))
                state.update(items=confirmed or state["items"], need_waiter=False, oos=[])
            elif r["tool"] == "ask_inventory":
                if "GUARDRAIL" in rep or "Out of stock" in rep:
                    state.update(need_waiter=True, oos=parse_items(section(rep, "Out of stock")))
                else:
                    state["inventory_ok"] = True
            elif r["tool"] == "ask_chef":
                if "GUARDRAIL" in rep:
                    state.update(need_waiter=True, inventory_ok=False)
                else:
                    state["chef_ok"] = True
        its = state["items"]

        if time and not reports["reservation"]:
            return "tool", "ask_reservation", {"task": f"Book a table for {party or 2} at {time}."}
        if its and state["need_waiter"] and len(reports["waiter"]) < 3:
            sub = f"\nSubstitute for: {items_text(state['oos'])}" if state["oos"] else ""
            return "tool", "ask_waiter", {"task": "Check these dishes for the guest and swap any "
                                                  f"unsafe or unavailable ones.{sub}\n{food(its)}"}
        if its and not state["inventory_ok"] and len(reports["inventory"]) < 4:
            return "tool", "ask_inventory", {"task": f"Check stock and reserve ingredients.\n{food(its)}"}
        if its and state["inventory_ok"] and not state["chef_ok"] and len(reports["chef"]) < 3:
            return "tool", "ask_chef", {"task": f"Prepare this order.\n{food(its)}"}
        if its and state["chef_ok"] and not reports["billing"]:
            return "tool", "ask_billing", {"task": f"Generate the bill, no discount.\n{food(its)}"}

        lines = ["Thank you! Here's everything arranged for you:"]
        if reports["reservation"]:
            lines.append(f"- Table: {reports['reservation'][-1]}")
        swaps = [w.split("\nConfirmed items")[0] for w in reports["waiter"]
                 if not w.startswith("All dishes are fine")]
        if its:
            lines.append(f"- Your order: {items_text(its)}." + (f" {' '.join(swaps)}" if swaps else ""))
        if reports["chef"]:
            lines.append(f"- Kitchen: {reports['chef'][-1]}")
        if reports["billing"]:
            lines.append(f"- Bill: {reports['billing'][-1]}")
        if len(lines) == 1:
            lines = ["Welcome! Tell me the dishes you'd like, your party size and time, "
                     "and any allergies, and my team will take care of the rest."]
        return "final", "\n".join(lines)

    @staticmethod
    def _mock_plan(items, allergy, party, time, complaint):
        if complaint:
            return [{"agent": "manager", "task": "Record the complaint"},
                    {"agent": "chef", "task": "Check order status"},
                    {"agent": "billing", "task": "Apply an apology discount"}]
        steps = []
        if time:
            steps.append({"agent": "reservation", "task": f"Book table for {party or 2} at {time}"})
        if items and allergy:
            steps.append({"agent": "waiter", "task": f"Check dishes for {allergy} allergy"})
        if items:
            steps += [{"agent": "inventory", "task": "Check stock and reserve ingredients"},
                      {"agent": "chef", "task": "Prepare the order"},
                      {"agent": "billing", "task": "Generate the bill"}]
        return steps or [{"agent": "manager", "task": "Ask the guest for details"}]
