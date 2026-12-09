# Claude Builder Challenge: Submission

## Title
**Agentic Restaurant: a Manager Agent orchestrating Specialist Agents, with Hooks**

## Tagline
A hands-on demo of hierarchical multi-agent AI: a Manager agent plans, delegates to five specialist agents, resolves conflicts, and replies, while hooks enforce safety and human approval.

## Short description
Agentic Restaurant teaches how multi-agent systems work, using a restaurant as the example. A Manager agent breaks a guest's request into tasks for Waiter, Inventory, Chef, Billing and Reservation agents. Each specialist uses its own tools and reports back. Hooks log every step, block unsafe actions, such as an allergen dish reaching the kitchen, and ask a human before large discounts. Live demo; no API key needed.

## Full description

### What it is
Agentic Restaurant is an interactive learning project for one core idea in agentic AI: **multiple agents reporting to a manager agent**. A guest asks something like *"Table for 4 at 8pm, 2 Paneer Tikka and 1 Pasta Pesto, one of us is allergic to nuts."* The **Manager agent** doesn't do the work itself. It:

1. **Plans** which specialists are needed,
2. **Delegates** focused tasks to them,
3. **Collects their reports**,
4. **Resolves conflicts** (8pm is full → nearest slot; Pasta Pesto contains nuts → safe swap; item out of stock → substitute and re-check), and
5. **Replies** to the guest with one clear answer.

**The team:** Waiter (menu, allergens, substitutes), Inventory (stock), Chef (cooking, prep time), Billing (bill, GST, discounts) and Reservation (tables). Each has its own tools and data. In the code, the Manager's tools *are* the other agents, which makes "reporting to a manager" easy to see.

### Hooks: safety and control outside the agents
Every step emits an event, and hooks can **observe**, **modify** or **block** it:

- **Guardrail:** blocks any dish with the guest's allergen from being reserved, cooked or billed, even if an agent forgets. A "careless manager" mode shows the guardrail catching the mistake and the manager recovering.
- **Human-in-the-loop:** discounts above 10% need a person's approval.
- **Observability:** a live timeline, an agent-flow graph, the hooks that fired, and per-agent metrics.
- **Business rules:** low-stock reorder alerts, saved orders and a complaint log.

### Try it in seconds
The live demo runs in **offline Mock mode**, so judges need **no API key**. Five one-click scenarios each show one concept: the normal flow, conflict handling, an out-of-stock feedback loop, a guardrail block, and human approval. Add a Claude API key and **Claude** becomes the reasoning brain instead, using the same agents, tools and hooks.

### Built with
Python, the Anthropic SDK (optional Claude brain), Streamlit, and Claude Code.

### Learning value
A detailed [Learning Guide](docs/LEARNING_GUIDE.md) walks through one request step by step, explains every event, and ends with design trade-offs, exercises and self-test questions.

## Links
- **Live demo:** https://agentic-restaurant.streamlit.app/
- **Code:** https://github.com/Chammu123/Restaurant-AgenticAI-Practice
- **Learning Guide:** https://github.com/Chammu123/Restaurant-AgenticAI-Practice/blob/main/docs/LEARNING_GUIDE.md
