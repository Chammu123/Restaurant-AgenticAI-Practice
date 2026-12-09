# 📘 Learning Guide: Multi-Agent Systems with a Manager Agent

This guide explains the ideas behind the **Agentic Restaurant** project and how the code puts them into practice.
Read it top to bottom once, then use it as a reference while you explore the code.

- **Live demo:** https://agentic-restaurant.streamlit.app/
- **Code:** https://github.com/Chammu123/Restaurant-AgenticAI-Practice

---

## Table of contents
1. [The big idea in one minute](#1-the-big-idea-in-one-minute)
2. [Key terms](#2-key-terms)
3. [Why use multiple agents?](#3-why-use-multiple-agents)
4. [The team](#4-the-team)
5. [How one agent works: the agent loop](#5-how-one-agent-works-the-agent-loop)
6. [How the manager works: delegation and reports](#6-how-the-manager-works-delegation-and-reports)
7. [Hooks: the event system](#7-hooks-the-event-system)
8. [Guardrails and the careless manager](#8-guardrails-and-the-careless-manager)
9. [Human-in-the-loop](#9-human-in-the-loop)
10. [The two brains: Mock vs Claude](#10-the-two-brains-mock-vs-claude)
11. [Full walkthrough: one request, start to finish](#11-full-walkthrough-one-request-start-to-finish)
12. [The five demo scenarios](#12-the-five-demo-scenarios)
13. [Code map](#13-code-map)
14. [Design decisions and trade-offs](#14-design-decisions-and-trade-offs)
15. [Limitations](#15-limitations)
16. [Exercises](#16-exercises)
17. [Questions to test yourself](#17-questions-to-test-yourself)

---

## 1. The big idea in one minute

A guest makes a request:

> "Table for 4 at 8pm. We want 2 Paneer Tikka and 1 Pasta Pesto. One of us is allergic to nuts."

The **Manager agent** doesn't do the work itself. It:

1. **Plans:** decides which specialists are needed and in what order.
2. **Delegates:** gives each specialist a clear, small task.
3. **Collects reports:** each specialist does its job with its own tools and **reports back**.
4. **Resolves conflicts:** "8pm is full", "Pasta Pesto contains nuts" → it re-plans.
5. **Replies:** combines all the reports into one answer for the guest.

Running alongside all of this, **hooks** watch every step. They log it, measure it, **block** unsafe actions,
and **ask a human** before risky decisions.

```
                     ┌──────────────────────┐
   Guest  ─────────▶ │    Manager agent     │ ─────────▶  Reply
                     │ plan · delegate ·    │
                     │ resolve · combine    │
                     └──────────┬───────────┘
        task ↓  ↑ report        │
   ┌──────────┬──────────┬──────┴─────┬──────────┬─────────────┐
   │ Waiter   │Inventory │   Chef     │ Billing  │ Reservation │
   └──────────┴──────────┴────────────┴──────────┴─────────────┘
                  ⇣ every step emits events ⇣
        ┌──────────────────────────────────────────────┐
        │  HookManager: log · measure · block · ask human │
        └──────────────────────────────────────────────┘
```

---

## 2. Key terms

| Term | Meaning in this project |
|---|---|
| **Agent** | A "worker" with a role, instructions (system prompt), tools, and a brain that decides what to do next. |
| **Tool** | A normal Python function an agent can call, e.g. `check_stock(items)`. It is described with a JSON schema so an LLM knows how to call it. |
| **Agent loop** | Repeat: *brain decides → call a tool → read the result* until the brain gives a final answer. |
| **Orchestrator / Manager** | An agent whose tools are **other agents**. It coordinates and never does the specialists' work. |
| **Delegation** | The manager calling a specialist with a task (`ask_chef("Prepare this order...")`). |
| **Report** | The specialist's final answer, returned to the manager as the result of that tool call. |
| **Event** | A named moment in the run, e.g. `before_tool_call`, `low_stock`. |
| **Hook** | A function that runs when an event happens. It can **observe**, **modify**, or **block**. |
| **Guardrail** | A hook that enforces a safety rule (e.g. no allergens) whatever the agent decided. |
| **Human-in-the-loop (HITL)** | A real person approves or declines a risky action (e.g. a big discount). |
| **Brain / backend** | What makes decisions: an offline rule-based **Mock**, or **Claude** (a real LLM). |

---

## 3. Why use multiple agents?

You *could* write one giant agent that books tables, checks allergies, cooks and bills. It tends to go wrong:

| One big agent | Manager + specialists |
|---|---|
| Huge prompt with every rule mixed together | Each agent has a short prompt about **one job** |
| Many tools → more wrong tool choices | Each agent has only **2–3 relevant tools** |
| Hard to test or debug | Test each specialist on its own |
| One change can break everything | Change the Billing agent without touching the Chef |
| Hard to see *why* something happened | The trace shows exactly **who decided what** |

**The analogy:** a real restaurant works the same way. The manager doesn't cook; the chef doesn't do accounts.
Each person is good at one thing, and the manager coordinates.

**When *not* to use multiple agents:** if one simple LLM call or a fixed script can do the job,
multi-agent adds cost, latency and complexity. Use it when the work naturally splits into roles and
needs judgement and re-planning.

---

## 4. The team

| Agent | Role | Tools | Data it uses |
|---|---|---|---|
| 🧑‍💼 **Manager** | Plan, delegate, resolve conflicts, reply | `submit_plan`, `ask_waiter`, `ask_inventory`, `ask_chef`, `ask_billing`, `ask_reservation`, `record_complaint` | none directly |
| 🧾 **Waiter** | Menu, allergens, substitutes | `search_menu`, `check_allergens`, `suggest_alternatives` | `data/menu.json` |
| 📦 **Inventory** | Stock checks, reserving ingredients | `check_stock`, `reserve_ingredients` | `data/inventory.json` |
| 👨‍🍳 **Chef** | Cooking, prep time, order status | `estimate_prep_time`, `prepare_order`, `get_order_status` | `data/recipes.json` |
| 💳 **Billing** | Bill, GST, discounts | `generate_bill` | `data/pricing.json` |
| 📅 **Reservation** | Tables and time slots | `check_availability`, `book_table` | `data/tables.json` |

Notice: **the manager's tools are the other agents.** That single idea is what makes it hierarchical.

---

## 5. How one agent works: the agent loop

Every agent shares the same loop in [`agents/base_agent.py`](../agents/base_agent.py):

```
messages = [task]
repeat (max 10 times):
    response = brain.decide(messages)          → emits after_llm_call
    if response has no tool calls:
        return the text  ← this is the REPORT
    for each tool call:
        before_tool_call hook  (may BLOCK)
        result = tool(**input)
        after_tool_call hook
    add the results to messages and loop again
```

The simplified real code:

```python
def run(self, task: str) -> str:
    messages = [{"role": "user", "content": task}]
    for _ in range(MAX_AGENT_STEPS):
        response = self.llm.create(self, messages, results)
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            return final_text(response)            # the report
        messages.append({"role": "assistant", "content": response.content})
        tool_results = [self._execute(tu) for tu in tool_uses]
        messages.append({"role": "user", "content": tool_results})
```

Important details:
- **`MAX_AGENT_STEPS = 10`** (in `config.py`): a safety cap so an agent can never loop forever.
- **All tool results of one turn go back in one message.** This is how the Claude API expects them.
- **Errors become tool results**, not crashes: `{"error": "..."}` with `is_error: True`, so the brain can react.

---

## 6. How the manager works: delegation and reports

In [`agents/manager_agent.py`](../agents/manager_agent.py), each specialist is wrapped as a tool:

```python
def _delegator(agent):
    def delegate(task: str) -> dict:
        gate = hooks.emit("before_delegate", {"agent": agent.name, "task": task})
        if not gate.allow:
            return {"error": f"Delegation blocked: {gate.reason}"}
        report = agent.run(task)                        # specialist runs ITS OWN loop
        hooks.emit("on_agent_report", {"agent": agent.name, "report": report})
        return {"agent": agent.name, "report": report}  # ← reporting to the manager
    return delegate
```

So **"agents reporting to a manager" is literally**: the manager calls a tool → that tool runs a whole agent
→ the agent's final text comes back as the tool's result.

### The manager's process
1. `submit_plan(steps)`: announce the plan (fires `on_plan_created`).
2. Delegate in a sensible order: **reservation → waiter (allergy) → inventory → chef → billing**.
3. Read every report and **re-plan when something goes wrong**:

| Report says | Manager does |
|---|---|
| "20:00 was full…" | Accepts the nearest slot and tells the guest |
| "Swapped X → Y (contains nuts)" | Uses the new item list from `Confirmed items:` |
| "Out of stock: Gulab Jamun" | Asks the Waiter for a substitute, then **re-checks inventory** |
| "GUARDRAIL: … contains nuts" | Asks the Waiter to fix the order, then retries |

4. Food goes to the chef **only after** inventory reserved it, and billing is **last**.
5. Final reply → passes through `before_final_response` hooks → guest.

### A contract between agents
Specialists end their report with a **fixed line format**, for example:

```
Swapped Pasta Pesto -> Vegan Arrabbiata (contains nuts).
Confirmed items: Paneer Tikka x2, Vegan Arrabbiata x1
```

A predictable report format is the "API" between agents. It lets the manager reliably pull out the facts it needs.
In bigger systems this is often a **structured output** (JSON) instead of a text line.

---

## 7. Hooks: the event system

### The core idea
Agents only **emit events**. They never know which hooks are listening.
This keeps **reasoning** (agents) separate from **policy** (logging, safety, business rules).

[`hooks/hook_manager.py`](../hooks/hook_manager.py) is a tiny event bus:

```python
@hooks.on("low_stock")                 # register
def reorder_alert(e):
    write_log(f"REORDER {e['ingredient']}")

hooks.emit("low_stock", {"ingredient": "paneer", "left_after_order": 0})   # fire
```

### The three powers of a hook

| Hook returns | Effect | Example |
|---|---|---|
| `None` | **Observe** only | Print the trace, count tokens |
| `HookResult(data=new_data)` | **Modify** the data | Add an allergy note to the final reply |
| `HookResult(allow=False, reason=...)` | **Block** the action | Stop an allergen dish reaching the kitchen |

Rules of `emit()`:
- Hooks run **in registration order**.
- The **first block stops the chain**, and the reason is returned to the agent.
- A hook that crashes is **caught and skipped**. A broken logger must never break the restaurant.
- **Loggers are registered first** (`hooks/__init__.py`), so they still see events that a later hook blocks.

### Lifecycle events (how the agents run)

| Event | When | Hooks attached |
|---|---|---|
| `on_request_received` | Guest message arrives | Validate input, **detect the allergy from the guest's words**, start clock |
| `on_plan_created` | Manager submits the plan | Show the plan |
| `before_delegate` | Manager → specialist | Trace the handoff, start the agent timer *(can block)* |
| `on_agent_report` | Specialist → manager | Trace the report, stop the timer |
| `before_tool_call` | Any tool is about to run | **Allergen guardrail**, quantity check *(can block)* |
| `after_tool_call` | Tool finished | Observe |
| `after_llm_call` | The brain answered | Count tokens per agent |
| `on_conflict` | Something needs resolving | Shown in the trace / UI |
| `on_error` | Exception | Shown in the trace / UI |
| `before_final_response` | Before replying to the guest | **Append the allergy note** *(modifies)* |
| `on_session_end` | Done | Print the metrics table |

### Business events (restaurant rules)

| Event | Raised by | Hook reaction |
|---|---|---|
| `allergy_detected` | Waiter `check_allergens` | Remember the allergen; raise a conflict |
| `low_stock` | Inventory `check_stock` | Write `REORDER …` to `logs/alerts.log` |
| `out_of_stock` | Inventory `check_stock` | Raise a conflict → substitute needed |
| `reservation_full` | Reservation `check_availability` | Raise a conflict → another slot |
| `discount_requested` | Billing `generate_bill` | **Human approval** above 10% *(can block)* |
| `bill_generated` | Billing `generate_bill` | Save the order to `data/orders.json` |
| `complaint_received` | Manager `record_complaint` | Write to `logs/feedback.log` |

### Where the hooks live

| File | Purpose |
|---|---|
| `hooks/logging_hooks.py` | Colored console trace + collects the trace for the web UI |
| `hooks/metrics_hooks.py` | Time, brain calls and tokens per agent |
| `hooks/guardrails.py` | Input validation, allergen block, quantity check, allergy note |
| `hooks/approval_hooks.py` | Human-in-the-loop discount approval |
| `hooks/business_hooks.py` | Alerts, saved orders, complaints, conflicts |

---

## 8. Guardrails and the careless manager

**The problem:** agents (especially LLMs) can make mistakes. If allergy safety depends only on the manager
*remembering* to call the Waiter, one slip could hurt a guest.

**The solution:** a guardrail hook that runs **before** `reserve_ingredients`, `prepare_order` and `generate_bill`:

```python
@hooks.on("before_tool_call")
def block_allergen_dishes(e):
    if e["tool"] not in {"prepare_order", "generate_bill", "reserve_ingredients"}:
        return None
    allergies = hooks.context.get("allergies", set())    # read from the GUEST's message
    bad = [i["dish_id"] for i in e["input"]["items"]
           if allergies & set(DISHES[i["dish_id"]]["allergens"])]
    if bad:
        return HookResult(allow=False, reason=f"GUARDRAIL: dishes {bad} contain {allergies}...")
```

Key point: the allergy is read from the **guest's own words** at `on_request_received`, **not** from any
agent. So the rule holds even if every agent forgets.

### The "Careless manager" switch
It makes the mock manager **deliberately skip the Waiter's allergy check**, to show the guardrail working:

```
[Manager -> Inventory] Check stock and reserve... Items: Butter Chicken x1, Veg Biryani x1
   ! CONFLICT: BLOCKED reserve_ingredients: GUARDRAIL: dishes ['D05'] contain ['nuts']
[Inventory -> Manager] Could not reserve ingredients. GUARDRAIL: ...
[Manager -> Waiter] ...swap any unsafe ones...                ← manager recovers
[Waiter -> Manager] Swapped Butter Chicken -> Vegan Arrabbiata (contains nuts).
[Manager -> Inventory] ... reserved                            ← safe order continues
```

**Lesson:** *defense in depth*. The agent tries to be safe; the hook **guarantees** it.

---

## 9. Human-in-the-loop

Some decisions should not be fully automatic. Here, **discounts above 10%** need a person:

```python
@hooks.on("discount_requested")
def approve_discount(e):
    if e["percent"] <= 10:
        return None                         # small: auto-approved
    if human_says_no:
        return HookResult(allow=False, reason="Human manager declined 15%")
```

Then the agent **adapts**: the Billing agent retries once at the 10% limit and says so in its report.

| Where | How the human answers |
|---|---|
| Terminal | Prompt `allow 15% discount? [y/N]`, or `--approve yes/no` |
| Web UI | Switch **"Human approves discounts > 10%"** |

**Lesson:** HITL is just another **blocking hook**. The agent code doesn't change at all.

---

## 10. The two brains: Mock vs Claude

The agents, tools and hooks are identical. Only the **decision-maker** changes.

| | 🧩 Mock (default) | 🤖 Claude |
|---|---|---|
| Needs an API key | No | Yes (`ANTHROPIC_API_KEY`) |
| Cost | Free | Pay per token |
| How it decides | Each agent's `mock_next()` rules | Reads the system prompt + tool schemas and decides |
| Deterministic | Yes, same input → same output | No, it can phrase and plan differently |
| Understands free-form text | Only patterns it was written for | Any natural wording |
| Files | `llm/mock_llm.py` + `mock_next()` in each agent | `llm/claude_llm.py` |

**How Mock fits in without changing the loop:** `MockLLM` returns objects **shaped exactly like a Claude API
response** (`content` blocks of type `text` / `tool_use`, a `stop_reason`, `usage`). The agent loop can't tell
the difference. This is called a **test double** or **fake backend**.

**Claude settings used** (`config.py`, `llm/claude_llm.py`):
- Model `claude-opus-5-5`; effort **`medium`** for the manager (planning) and **`low`** for specialists (simple jobs).
- Tools are sent with **`strict: True`** schemas, so tool inputs always match the schema.
- **Server-side refusal fallbacks** (`fallbacks="default"`): if the model declines, the API retries on a fallback model.

**Mode selection:** `auto` → Claude if a key is found, otherwise Mock. In the web UI, choosing Claude without a key
shows a warning and stays in Mock mode.

---

## 11. Full walkthrough: one request, start to finish

Request (scenario 2): *"Table for 4 at 8pm. We want 2 Paneer Tikka and 1 Pasta Pesto. One of us is allergic to nuts."*

| # | What happens | Event / hook |
|---|---|---|
| 1 | Guest message arrives; guardrail stores allergy = **nuts** | `on_request_received` |
| 2 | Manager submits a 5-step plan | `on_plan_created` |
| 3 | Manager → Reservation: "Book a table for 4 at 20:00" | `before_delegate` |
| 4 | `check_availability` → 20:00 full | `reservation_full` → `on_conflict` |
| 5 | `book_table` at **19:30** (nearest slot) → report | `on_agent_report` |
| 6 | Manager → Waiter: check items for nuts | `before_delegate` |
| 7 | `check_allergens` → Pasta Pesto contains nuts | `allergy_detected` → `on_conflict` |
| 8 | `suggest_alternatives` → **Vegan Arrabbiata**; report with `Confirmed items:` | `on_agent_report` |
| 9 | Manager → Inventory with the **new** items | `before_delegate` |
| 10 | `check_stock` → paneer will hit 0 | `low_stock` → `logs/alerts.log` |
| 11 | `reserve_ingredients` (guardrail checks it, passes) | `before_tool_call` |
| 12 | Manager → Chef: `prepare_order` with note "ALLERGY: nuts-free" → 16 min | `before_tool_call` |
| 13 | Manager → Billing: `generate_bill` → **INR 1071.00** | `bill_generated` → `data/orders.json` |
| 14 | Manager writes the reply; hook appends the allergy note | `before_final_response` |
| 15 | Metrics printed / shown in the UI | `on_session_end` |

Final reply:
```
Thank you! Here's everything arranged for you:
- Table: 20:00 was full, so I booked the nearest slot. Booked table T3 (4 seats) for 4 at 19:30.
- Your order: Paneer Tikka x2, Vegan Arrabbiata x1. Swapped Pasta Pesto -> Vegan Arrabbiata (contains nuts).
- Kitchen: Order is in the kitchen. Ready in about 16 minutes.
- Bill: Subtotal INR 1020.00, GST 5% 51.00. Total INR 1071.00.

Allergy note: the kitchen has been told about your nuts allergy.
```

---

## 12. The five demo scenarios

| # | Scenario | Concept it teaches | Expected result |
|---|---|---|---|
| 1 | Happy path | Plan → delegate → reports → combine | Table at 19:30, total **INR 903.00** |
| 2 | Allergy + full booking | Two conflicts and re-planning | 19:30 instead of 20:00, Pesto → Arrabbiata, **INR 1071.00** |
| 3 | Out of stock | Feedback loop between agents | Gulab Jamun → Mango Sorbet, inventory re-checked |
| 4 | Guardrail hook | A hook blocks an agent's mistake | "BLOCKED … GUARDRAIL", then a safe swap |
| 5 | Complaint + human approval | Business hook + HITL | 15% declined → 10% applied (or 15% if approved) |

Run them:
- **Web:** https://agentic-restaurant.streamlit.app/ → sidebar buttons (or `?scenario=2` in the URL).
- **Terminal:** `python main.py --all --approve no`

---

## 13. Code map

```
app.py                     Web UI (Streamlit): chat, agent-flow graph, timeline, hooks, metrics, state
main.py                    Terminal demo: --scenario N, --all, --mode, --approve
scenarios.py               The 5 preset requests
config.py                  Model, effort levels, step cap, mode selection

agents/base_agent.py       The shared agent loop + hook calls around every tool
agents/manager_agent.py    Orchestrator: plan, delegate (ask_*), resolve, reply, mock brain
agents/*_agent.py          The 5 specialists: system prompt, tools, mock brain

hooks/hook_manager.py      Event bus: on(), emit(), HookResult, event names
hooks/*.py                 Logging, metrics, guardrails, approval, business rules

llm/claude_llm.py          Real Claude backend (Anthropic SDK)
llm/mock_llm.py            Offline backend with the same response shape

tools/restaurant_tools.py  Tool functions + JSON schemas + in-memory restaurant state
tools/parsing.py           Simple text parsing for the mock brains and guardrail

data/*.json                Menu, inventory, recipes, tables, pricing
```

**Suggested reading order:** `hooks/hook_manager.py` → `agents/base_agent.py` → `agents/waiter_agent.py`
→ `agents/manager_agent.py` → `hooks/guardrails.py` → `app.py`.

---

## 14. Design decisions and trade-offs

| Decision | Why | Trade-off |
|---|---|---|
| Built **from scratch**, no agent framework | Every step is visible; good for learning | More code than LangGraph / CrewAI / Managed Agents |
| Specialists exposed as **tools** of the manager | Uses the normal tool-calling mechanism; easy to add agents | The manager waits for each specialist in turn (sequential) |
| **Hooks** instead of `if` checks inside agents | Policy is separate from reasoning; easy to add or remove | Flow is less obvious from reading one file |
| Allergy taken from the **guest's words**, not an agent | The guardrail can't be bypassed by an agent's mistake | Simple regex parsing; could miss unusual phrasing |
| **Mock brain** with the same response shape | Free, offline, deterministic demos and tests | Only handles phrasing it was written for |
| Text report contract (`Confirmed items:`) | Simple and readable | Less robust than structured (JSON) output |
| **Step cap** of 10 per agent | No infinite loops or runaway costs | A very complex task could be cut short |
| Different **effort** per agent | Manager reasons more; specialists are cheap and fast | Needs tuning per workload |

---

## 15. Limitations

- **Shared state:** stock, tables and the hook context are global in the process. On the public demo,
  two visitors running a request at the same moment could mix traces. It's fine for a demo; a real system
  would keep state per session or in a database.
- **Mock parsing is simple:** it recognises the menu dish names, numbers, times like "8pm", and allergy phrases
  like "allergic to nuts" / "nut allergy".
- **Sequential delegation:** independent agents (e.g. reservation and waiter) could run in parallel.
- **Data resets** when the app restarts; orders are saved to `data/orders.json` only locally.

---

## 16. Exercises

Start easy and work up:

1. **New business hook:** on `bill_generated`, print "🎉 Loyalty points earned: X" (1 point per INR 100).
2. **New guardrail:** block `book_table` for parties larger than 8 with the reason "Call us for large groups".
3. **New modify hook:** on `before_final_response`, add "Thank you for dining with us!" at the end.
4. **New tool:** add `get_dish_info(dish_id)` to the Waiter and use it in its report.
5. **New agent:** create a **Delivery agent** (`estimate_delivery_time(address)`), add it to `ManagerAgent.team`,
   and handle "for delivery" in the manager's mock brain.
6. **Parallel delegation:** run Reservation and Waiter at the same time (hint: `concurrent.futures`).
7. **Structured reports:** make specialists return JSON instead of the `Confirmed items:` line.
8. **Claude mode:** with an API key, run scenario 2 using `--mode claude` and compare the trace with Mock mode.

---

## 17. Questions to test yourself

<details><summary>1. What makes this "hierarchical" multi-agent rather than a single agent with many tools?</summary>
The manager's tools are other agents. Each specialist runs its own loop with its own tools and prompt, then
returns a report. The manager only plans, delegates and combines.
</details>

<details><summary>2. How does a specialist "report" to the manager in code?</summary>
The manager calls <code>ask_&lt;agent&gt;(task)</code>; that tool runs <code>agent.run(task)</code> and returns
<code>{"agent": ..., "report": text}</code> as the tool result.
</details>

<details><summary>3. What are the three things a hook can do?</summary>
Observe (return <code>None</code>), modify (return <code>HookResult(data=...)</code>), block
(return <code>HookResult(allow=False, reason=...)</code>).
</details>

<details><summary>4. Why is the allergy guardrail a hook instead of a rule in the manager's prompt?</summary>
A prompt rule depends on the agent following it. A hook runs on every tool call whatever the agent decided,
so the safety rule is guaranteed (defense in depth). The careless-manager scenario demonstrates this.
</details>

<details><summary>5. How does the app run without an API key?</summary>
The Mock backend returns responses shaped like the Claude API, and each agent's <code>mock_next()</code>
decides the next tool call or final answer with simple rules. The agent loop, tools and hooks are unchanged.
</details>

<details><summary>6. What happens when the human declines a 15% discount?</summary>
The <code>discount_requested</code> hook blocks it; <code>generate_bill</code> returns an error; the Billing
agent retries once at the 10% auto-approved limit and says so in its report.
</details>

<details><summary>7. Why is there a step cap on every agent?</summary>
To prevent infinite loops and runaway costs if a brain keeps calling tools without finishing.
</details>

<details><summary>8. Name one way to make this production-ready.</summary>
Per-session state (or a database) instead of globals; structured JSON reports; parallel delegation;
persistent order storage; authentication; tests per agent; monitoring on top of the metrics hooks.
</details>

---

### One-sentence summary
> **A manager agent breaks a request into tasks, specialist agents do them with their own tools and report back,
> and hooks around every step add logging, safety, human approval and business rules without changing the agents.**
