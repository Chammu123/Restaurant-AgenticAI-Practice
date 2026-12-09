# 🍽️ Agentic Restaurant: Multi-Agent Orchestration with Hooks

[![Live demo](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://agentic-restaurant.streamlit.app/)

**▶ Live demo: https://agentic-restaurant.streamlit.app/** (no API key needed; try [scenario 2](https://agentic-restaurant.streamlit.app/?scenario=2))

📘 **New to multi-agent systems? Read the [Learning Guide](docs/LEARNING_GUIDE.md).**

A hands-on demo of **hierarchical multi-agent AI**. A **Manager agent** takes a guest's request, makes a plan,
**delegates** tasks to five **specialist agents**, collects their **reports**, resolves conflicts and replies to the guest.
**Hooks** watch every step: they log, measure, block unsafe actions and ask a human for approval.

> Runs **without an API key**. An offline *Mock brain* drives the same agents, tools and hooks.
> Add a Claude API key and **Claude** does the reasoning instead.

![Agentic Restaurant UI](docs/screenshot.png)

---

## ✨ What it shows

| Concept | Where you see it |
|---|---|
| **Manager → specialists → reports** | The manager's only tools are `ask_waiter`, `ask_chef`… Each specialist runs its own tool loop and returns a report |
| **Planning** | The manager calls `submit_plan` first, which fires the `on_plan_created` hook |
| **Tool use** | Specialists use real Python tools over JSON data (menu, stock, tables, pricing) |
| **Conflict resolution** | Full time slot, allergen in a dish, out-of-stock item: the manager re-plans |
| **Guardrail hooks** | `before_tool_call` **blocks** any dish with the guest's allergen from reaching the kitchen or the bill |
| **Human-in-the-loop** | Discounts above 10% raise `discount_requested`, and a human approves or declines |
| **Observability** | Live timeline, agent-flow graph, hooks fired, per-agent metrics |

## 🧠 Architecture

```mermaid
flowchart TB
    G([🧑 Guest]) <--> M[🧑‍💼 Manager agent<br/>plan · delegate · resolve · reply]
    M -- task --> W[🧾 Waiter<br/>menu · allergens · substitutes]
    M -- task --> I[📦 Inventory<br/>stock · reserve]
    M -- task --> C[👨‍🍳 Chef<br/>cook · prep time · status]
    M -- task --> B[💳 Billing<br/>bill · GST · discounts]
    M -- task --> R[📅 Reservation<br/>tables · slots]
    W -. report .-> M
    I -. report .-> M
    C -. report .-> M
    B -. report .-> M
    R -. report .-> M
    H{{🪝 HookManager<br/>log · guard · approve · measure}}
    M & W & I & C & B & R -. emit events .-> H
```

Every agent shares one loop (`agents/base_agent.py`):

```
task → brain decides → [before_tool_call hook → tool → after_tool_call hook]* → final report
```

The **brain** can be swapped:

| Mode | Brain | Needs |
|---|---|---|
| `mock` (default without key) | Rule-based policy per agent (`mock_next()`); returns responses shaped like the Claude API | nothing |
| `claude` | Claude (`claude-opus-5-5`) via the Anthropic SDK; the manager uses `medium` effort, specialists `low` | API key |

## 🪝 Hooks

Agents only **emit** events. Hooks in `hooks/` decide what happens, and the agents don't know who is listening.

| Event | Hook(s) | Type |
|---|---|---|
| `on_request_received` | validate input, detect allergy from the guest's words, start clock | block / observe |
| `on_plan_created` | show the manager's plan | observe |
| `before_delegate` / `on_agent_report` | trace handoffs, time each agent | observe (can block) |
| `before_tool_call` | **allergen guardrail**, quantity validation | **block** |
| `after_llm_call` | count tokens per agent | observe |
| `on_conflict` | surface problems the manager must resolve | observe |
| `before_final_response` | append allergy note to the reply | **modify** |
| `on_session_end` | print metrics summary | observe |
| `allergy_detected` · `out_of_stock` · `reservation_full` | raise conflicts | business |
| `low_stock` | write reorder alert to `logs/alerts.log` | business |
| `discount_requested` | **human approval** above 10% | **block** |
| `bill_generated` | save order to `data/orders.json` | business |
| `complaint_received` | write to `logs/feedback.log` | business |

```python
@hooks.on("before_tool_call")
def block_allergen_dishes(e):
    if e["tool"] in {"prepare_order", "generate_bill", "reserve_ingredients"}:
        bad = [i for i in e["input"]["items"] if dish_has_allergen(i)]
        if bad:
            return HookResult(allow=False, reason="GUARDRAIL: contains allergen")
```

## 🎬 Demo scenarios

| # | Scenario | What it teaches |
|---|---|---|
| 1 | Happy path | Plan → delegate → every agent reports → manager combines |
| 2 | Allergy + full booking | Two conflicts resolved: new time slot, nut-free dish swap |
| 3 | Out of stock | Inventory → Waiter finds substitute → Inventory re-checks |
| 4 | Guardrail hook | A *careless* manager skips the allergy check, and the hook **blocks** the unsafe dish |
| 5 | Complaint + human approval | Complaint logged; 15% apology discount needs a human |

## 🚀 Run it

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

streamlit run app.py               # web UI  →  http://localhost:8501
                                   # deep link a scenario: http://localhost:8501/?scenario=2
python main.py --all --approve no  # every scenario in the terminal, with a colored trace
python main.py                     # interactive chat in the terminal
```

### Optional: use Claude as the brain

Paste a key into the UI sidebar, or set it before running:

```bash
export ANTHROPIC_API_KEY=sk-ant-...      # PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-..."
python main.py --mode claude --scenario 2
```

Claude mode uses server-side refusal fallbacks (`fallbacks="default"`), so if the model declines a request,
the API retries it on a fallback model in the same call.

### Deploy free (Streamlit Community Cloud)

Push to GitHub → [share.streamlit.io](https://share.streamlit.io) → pick `app.py`.
It works with no secrets (Mock mode). To enable Claude, add `ANTHROPIC_API_KEY` under *App settings → Secrets*.

## 📁 Project structure

```
├── app.py                  # Streamlit UI
├── main.py                 # CLI demo
├── scenarios.py            # preset demo requests
├── config.py               # model, effort, mode selection
├── agents/
│   ├── base_agent.py       # shared tool loop + hook calls
│   ├── manager_agent.py    # orchestrator: plan, delegate, resolve, reply
│   ├── waiter_agent.py  inventory_agent.py  chef_agent.py
│   └── billing_agent.py  reservation_agent.py
├── hooks/
│   ├── hook_manager.py     # event bus: emit / on / HookResult(allow, data, reason)
│   ├── logging_hooks.py    # console trace + UI trace collector
│   ├── guardrails.py       # block / modify
│   ├── metrics_hooks.py    # timing + tokens
│   ├── business_hooks.py   # alerts, orders, complaints, conflicts
│   └── approval_hooks.py   # human-in-the-loop
├── llm/
│   ├── claude_llm.py       # Anthropic SDK backend
│   └── mock_llm.py         # offline backend (same response shape)
├── tools/
│   ├── restaurant_tools.py # tools + JSON schemas per agent
│   └── parsing.py          # tiny text parser for the mock brains
└── data/                   # menu, inventory, recipes, tables, pricing (JSON)
```

## 🧩 Extend it

- Add a new specialist (e.g. *Delivery agent*): subclass `BaseAgent`, give it tools, and register it in `ManagerAgent.team`.
- Add a hook: `@hooks.on("bill_generated")` to send an SMS, or `@hooks.on("before_delegate")` to rate-limit agents.
- Run independent specialists (e.g. reservation and waiter) in parallel.
