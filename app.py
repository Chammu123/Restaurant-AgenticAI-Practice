"""
Streamlit web UI for the Agentic Restaurant.

    streamlit run app.py

Works with no API key (offline Mock mode). Paste a Claude API key in the
sidebar to let Claude do the reasoning instead.
"""

from __future__ import annotations

import html
import json
import os
from collections import Counter

import streamlit as st

from config import resolve_mode
from hooks import register_all_hooks
from hooks import logging_hooks
from hooks.hook_manager import hooks
from scenarios import SCENARIOS
from tools import restaurant_tools as rt

st.set_page_config(page_title="Agentic Restaurant", page_icon="🍽️", layout="wide")
register_all_hooks()
logging_hooks.QUIET["on"] = True  # the UI shows the trace instead of the console

AGENTS = {
    "manager":     ("🧑‍💼", "Manager",     "#C084FC", "Plans · delegates · resolves conflicts"),
    "waiter":      ("🧾", "Waiter",      "#60A5FA", "Menu · allergens · substitutes"),
    "inventory":   ("📦", "Inventory",   "#4ADE80", "Stock · reservations of ingredients"),
    "chef":        ("👨‍🍳", "Chef",        "#FACC15", "Cooking · prep time · status"),
    "billing":     ("💳", "Billing",     "#22D3EE", "Bill · GST · discounts"),
    "reservation": ("📅", "Reservation", "#F87171", "Tables · time slots"),
}
BIZ_EVENTS = {"allergy_detected": "🥜", "low_stock": "📉", "out_of_stock": "🚫",
              "reservation_full": "⛔", "discount_requested": "🏷️",
              "bill_generated": "🧾", "complaint_received": "📣"}
HOOK_ROLE = {
    "on_request_received": "validate input · read allergy · start clock",
    "on_plan_created": "show the manager's plan",
    "before_delegate": "trace handoff · start agent timer (can block)",
    "on_agent_report": "trace report · stop agent timer",
    "before_tool_call": "guardrails: allergens, quantities (can block)",
    "after_tool_call": "observe tool output",
    "on_conflict": "flag problems the manager must resolve",
    "before_final_response": "append allergy note (modifies reply)",
    "allergy_detected": "remember allergen · raise conflict",
    "low_stock": "write reorder alert to logs/alerts.log",
    "out_of_stock": "raise conflict → substitute",
    "reservation_full": "raise conflict → another slot",
    "discount_requested": "human-in-the-loop approval above 10%",
    "bill_generated": "save order to data/orders.json",
    "complaint_received": "write to logs/feedback.log",
}

# --------------------------------------------------------------------------- #
# Styles
# --------------------------------------------------------------------------- #
st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1500px;}
.hero {background: linear-gradient(120deg,#2a1d12 0%,#3b2414 45%,#1b1512 100%);
       border:1px solid #3a2c22; border-radius:18px; padding:22px 28px; margin-bottom:18px;}
.hero h1 {margin:0; font-size:2.05rem; letter-spacing:-.5px;}
.hero p {margin:.35rem 0 0; color:#d7c8b8; font-size:1.02rem;}
.pill {display:inline-block; padding:3px 10px; border-radius:999px; font-size:.78rem;
       font-weight:600; margin-right:6px; border:1px solid #4a3a2e; background:#2a211b;}
.agent-card {border-radius:14px; padding:12px 14px; background:#1e1915; border:1px solid #33281f;
             height:100%;}
.agent-card .t {font-weight:700; font-size:1rem;}
.agent-card .d {color:#b9aa9a; font-size:.8rem; margin-top:2px;}
.agent-card .n {font-size:.75rem; margin-top:6px; color:#8f8172;}
.agent-card.active {box-shadow:0 0 0 2px var(--c) inset, 0 0 18px -6px var(--c);}
.tl {border-left:3px solid var(--c); background:#1b1613; border-radius:8px; padding:8px 12px;
     margin:6px 0; font-size:.88rem; line-height:1.4;}
.tl .h {font-weight:700; color:var(--c); font-size:.8rem; text-transform:uppercase; letter-spacing:.4px;}
.tl.tool {margin-left:28px; background:#171310; font-size:.8rem; color:#c9bcae;}
.tl.biz {border-left-style:dashed;}
.tl code {background:#2a221c; padding:1px 5px; border-radius:4px; font-size:.76rem;}
.small {color:#9c8e80; font-size:.82rem;}
</style>
""", unsafe_allow_html=True)

# --------------------------------------------------------------------------- #
# Session state
# --------------------------------------------------------------------------- #
ss = st.session_state
ss.setdefault("history", [])      # [{user, reply, trace, metrics, mode, approvals}]
ss.setdefault("pending", None)
# Deep link: ?scenario=2 runs a demo scenario on first load.
if "deeplink_done" not in ss:
    ss.deeplink_done = True
    q = st.query_params.get("scenario")
    if q and q.isdigit() and 1 <= int(q) <= len(SCENARIOS):
        sc = SCENARIOS[int(q) - 1]
        ss.pending = {"message": sc["message"], "careless": sc.get("careless", False)}


def _secret_key() -> str:
    try:
        return st.secrets.get("ANTHROPIC_API_KEY", "")
    except Exception:
        return ""


# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #
with st.sidebar:
    st.markdown("### ⚙️ Settings")
    key = st.text_input("Claude API key (optional)", type="password",
                        help="Leave empty to run the offline Mock brain. The key stays in "
                             "this browser session only.")
    key = key or _secret_key() or os.getenv("ANTHROPIC_API_KEY", "")
    choice = st.radio("Agent brain", ["Auto", "Mock (offline)", "Claude"], horizontal=True,
                      help="Auto = Claude if a key is available, otherwise Mock.")
    mode = {"Auto": "claude" if key else resolve_mode("auto"),
            "Mock (offline)": "mock", "Claude": "claude"}[choice]
    if mode == "claude" and not key and not os.getenv("ANTHROPIC_AUTH_TOKEN"):
        st.warning("No key found, using Mock mode.")
        mode = "mock"
    st.caption(f"Running: **{'🤖 Claude' if mode == 'claude' else '🧩 Mock (rule-based, offline)'}**")

    st.markdown("### 🪝 Hook controls")
    approve = st.toggle("Human approves discounts > 10%", value=False,
                        help="This is the human-in-the-loop hook on `discount_requested`.")
    careless = st.toggle("Careless manager (guardrail demo)", value=False,
                         help="Mock only: the manager skips the allergy check, so the "
                              "guardrail hook must catch the unsafe dish.")

    st.markdown("### 🎬 Demo scenarios")
    for i, s in enumerate(SCENARIOS):
        if st.button(f"{i + 1}. {s['title']}", width="stretch", help=s["teaches"]):
            ss.pending = {"message": s["message"], "careless": s.get("careless", False)}

    st.divider()
    if st.button("🔄 Reset restaurant & chat", width="stretch"):
        rt.reset_state()
        ss.history = []
        st.rerun()

# --------------------------------------------------------------------------- #
# Header
# --------------------------------------------------------------------------- #
st.markdown("""
<div class="hero">
  <h1>🍽️ Agentic Restaurant</h1>
  <p>One <b>Manager agent</b> plans and delegates. Five <b>specialist agents</b> do the work with
  their own tools and <b>report back</b>. <b>Hooks</b> watch every step, block unsafe actions and ask a
  human when needed.</p>
  <div style="margin-top:10px">
    <span class="pill">🧠 Hierarchical multi-agent</span>
    <span class="pill">🔧 Tool use</span>
    <span class="pill">🪝 Lifecycle + business hooks</span>
    <span class="pill">🛡️ Guardrails</span>
    <span class="pill">🙋 Human-in-the-loop</span>
  </div>
</div>
""", unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# Run a request
# --------------------------------------------------------------------------- #
def run_request(message: str, careless_flag: bool) -> None:
    from agents.manager_agent import ManagerAgent
    from llm import make_llm

    manager = ManagerAgent(make_llm(mode, key or None), careless=careless_flag)
    with st.spinner("The manager is coordinating the team…"):
        try:
            reply = manager.handle(message, approval="yes" if approve else "no")
        except Exception as exc:  # e.g. bad API key
            reply = f"⚠️ Something went wrong: {exc}"
    ss.history.append({
        "user": message, "reply": reply, "mode": mode,
        "trace": list(hooks.context.get("trace", [])),
        "metrics": json.loads(json.dumps(hooks.context.get("metrics", {}))),
        "approvals": list(hooks.context.get("approvals", [])),
    })


prompt = st.chat_input("e.g. Table for 4 at 8pm, 2 Paneer Tikka and 1 Pasta Pesto, nut allergy")
if prompt:
    run_request(prompt, careless)
elif ss.pending:
    p, ss.pending = ss.pending, None
    run_request(p["message"], p["careless"] or careless)

last = ss.history[-1] if ss.history else None
used = Counter(e["agent"] for e in (last["trace"] if last else []) if e["event"] == "before_delegate")

# --------------------------------------------------------------------------- #
# Team strip
# --------------------------------------------------------------------------- #
cols = st.columns(6)
for col, (aid, (icon, label, color, desc)) in zip(cols, AGENTS.items()):
    n = used.get(aid, 0) if aid != "manager" else (1 if last else 0)
    active = "active" if n else ""
    note = ("orchestrating" if aid == "manager" else f"{n} task(s) this request") if n else "idle"
    col.markdown(f'<div class="agent-card {active}" style="--c:{color}"><div class="t">{icon} {label}</div>'
                 f'<div class="d">{desc}</div><div class="n">● {note}</div></div>', unsafe_allow_html=True)
st.write("")

left, right = st.columns([5, 7], gap="large")

# --------------------------------------------------------------------------- #
# Left: chat
# --------------------------------------------------------------------------- #
with left:
    st.markdown("#### 💬 Guest ↔ Manager")
    if not ss.history:
        st.info("Pick a **demo scenario** in the sidebar or type a request below. "
                "No API key needed.")
    for h in ss.history:
        with st.chat_message("user", avatar="🧑"):
            st.write(h["user"])
        with st.chat_message("assistant", avatar="🧑‍💼"):
            st.markdown(h["reply"].replace("\n", "  \n"))
            st.caption(f"answered by the team · {h['mode']} mode")

# --------------------------------------------------------------------------- #
# Right: what happened inside
# --------------------------------------------------------------------------- #
def org_chart(trace: list[dict]) -> str:
    counts = Counter(e["agent"] for e in trace if e["event"] == "before_delegate")
    conflicts = Counter(e.get("agent", "") for e in trace if e["event"] == "on_conflict")
    lines = ['digraph G { bgcolor="transparent"; rankdir=TB; nodesep=0.35; ranksep=0.8;',
             'node [shape=box style="rounded,filled" fontname="Helvetica" fontsize=15 '
             'fontcolor="#F3EDE6" penwidth=2];',
             'edge [fontname="Helvetica" fontsize=12 fontcolor="#d7c8b8"];',
             'guest [label="🧑 Guest" fillcolor="#2a211b" color="#6b5848"];']
    for aid, (icon, label, color, _) in AGENTS.items():
        on = aid == "manager" or counts.get(aid)
        fill = "#2d241d" if on else "#1a1613"
        pen = color if on else "#3a3029"
        lines.append(f'{aid} [label="{icon} {label}" fillcolor="{fill}" color="{pen}"];')
    lines.append('guest -> manager [dir=both color="#F4A62A" label=" request / reply"];')
    lines.append("{rank=same; waiter; inventory; chef; billing; reservation;}")
    for aid, (_, _, color, _) in AGENTS.items():
        if aid == "manager":
            continue
        n = counts.get(aid, 0)
        if n:
            warn = " ⚠" if conflicts.get(aid) else ""
            lines.append(f'manager -> {aid} [color="{color}" penwidth=2 label=" task ×{n}"];')
            lines.append(f'{aid} -> manager [color="{color}" style=dashed label=" report{warn}"];')
        else:
            lines.append(f'manager -> {aid} [color="#3a3029" style=dotted arrowhead=none];')
    lines.append("}")
    return "\n".join(lines)


def esc(x) -> str:
    return html.escape(str(x))


def timeline_html(trace: list[dict]) -> str:
    out = []
    for e in trace:
        ev, agent = e["event"], e.get("agent", "manager")
        color = AGENTS.get(agent, AGENTS["manager"])[2]
        if ev == "on_request_received":
            out.append(f'<div class="tl" style="--c:#F4A62A"><div class="h">🧑 Guest request</div>{esc(e["message"])}</div>')
        elif ev == "on_plan_created":
            steps = "".join(f"<li><b>{esc(s['agent'])}</b> — {esc(s['task'])}</li>" for s in e["steps"])
            out.append(f'<div class="tl" style="--c:{AGENTS["manager"][2]}"><div class="h">📋 Manager plan</div><ol style="margin:4px 0 0 18px;padding:0">{steps}</ol></div>')
        elif ev == "before_delegate":
            icon, label = AGENTS[agent][:2]
            out.append(f'<div class="tl" style="--c:{color}"><div class="h">➡️ Manager → {icon} {label}</div>{esc(e["task"])}</div>')
        elif ev == "before_tool_call" and agent != "manager":
            args = esc(json.dumps(e["input"]))[:180]
            out.append(f'<div class="tl tool" style="--c:{color}">🔧 <b>{esc(agent)}</b> calls <code>{esc(e["tool"])}</code> <span class="small">{args}</span></div>')
        elif ev == "before_tool_call" and e["tool"] == "record_complaint":
            out.append(f'<div class="tl tool" style="--c:{color}">🔧 <b>manager</b> calls <code>record_complaint</code></div>')
        elif ev == "on_agent_report":
            icon, label = AGENTS[agent][:2]
            out.append(f'<div class="tl" style="--c:{color}"><div class="h">⬅️ {icon} {label} reports to Manager</div>{esc(e["report"]).replace(chr(10), "<br>")}</div>')
        elif ev == "on_conflict":
            out.append(f'<div class="tl biz" style="--c:#FB923C"><div class="h">⚠️ Conflict / hook</div>{esc(e["detail"])}</div>')
        elif ev == "on_error":
            out.append(f'<div class="tl" style="--c:#EF4444"><div class="h">❌ Error</div>{esc(e["error"])}</div>')
        elif ev in BIZ_EVENTS and ev != "bill_generated":
            detail = {k: v for k, v in e.items() if k != "event"}
            out.append(f'<div class="tl tool biz" style="--c:#F59E0B">{BIZ_EVENTS[ev]} event <code>{ev}</code> <span class="small">{esc(json.dumps(detail, default=str))[:200]}</span></div>')
        elif ev == "before_final_response":
            out.append('<div class="tl" style="--c:#F4A62A"><div class="h">✅ Manager replies to guest</div>Final answer passes through <code>before_final_response</code> hooks.</div>')
    return "\n".join(out)


with right:
    st.markdown("#### 🔍 Inside the restaurant")
    if not last:
        st.graphviz_chart(org_chart([]), width="stretch")
        st.caption("After a request, this shows which agents the manager used and every "
                   "handoff, tool call and hook in order.")
    else:
        tabs = st.tabs(["🗺️ Agent flow", "🕒 Timeline", "🪝 Hooks fired", "📊 Metrics", "🏪 Restaurant state"])
        with tabs[0]:
            st.graphviz_chart(org_chart(last["trace"]), width="stretch")
            conflicts = [e["detail"] for e in last["trace"] if e["event"] == "on_conflict"]
            if conflicts:
                st.markdown("**Conflicts the manager resolved**")
                for c in conflicts:
                    st.markdown(f"- ⚠️ {c}")
            for a in last["approvals"]:
                st.markdown(f"- 🙋 Human approval for **{a['percent']}%** discount: "
                            f"**{'approved' if a['approved'] else 'declined'}**")
        with tabs[1]:
            st.markdown(timeline_html(last["trace"]), unsafe_allow_html=True)
        with tabs[2]:
            fired = Counter(e["event"] for e in last["trace"])
            rows = [{"event": ev, "times": n, "hooks that ran": HOOK_ROLE.get(ev, "")}
                    for ev, n in fired.most_common()]
            st.dataframe(rows, width="stretch", hide_index=True)
            st.caption("Hooks live in `hooks/`. Agents only *emit* events; they don't know "
                       "which hooks are listening.")
        with tabs[3]:
            m = last["metrics"]
            c1, c2, c3 = st.columns(3)
            c1.metric("Agents used", len([a for a in m if a != "manager"]))
            c2.metric("LLM / brain calls", sum(v["llm_calls"] for v in m.values()))
            c3.metric("Tokens", sum(v["in"] + v["out"] for v in m.values()))
            st.dataframe([{"agent": a, "tasks": v["calls"], "brain calls": v["llm_calls"],
                           "input tokens": v["in"], "output tokens": v["out"],
                           "seconds": round(v["secs"], 2)} for a, v in m.items()],
                         width="stretch", hide_index=True)
            if last["mode"] == "mock":
                st.caption("Mock mode uses no tokens. Add an API key to see real token usage.")
        with tabs[4]:
            s1, s2 = st.columns(2)
            with s1:
                st.markdown("**📦 Stock**")
                thr = rt.INVENTORY["low_stock_threshold"]
                st.dataframe([{"ingredient": k, "qty": v,
                               "status": "🔴 out" if v == 0 else ("🟠 low" if v < thr else "🟢 ok")}
                              for k, v in rt.INVENTORY["stock"].items()],
                             width="stretch", hide_index=True, height=320)
            with s2:
                st.markdown("**📅 Tables**")
                st.dataframe([{"table": t["id"], "seats": t["seats"],
                               "booked": ", ".join(sorted(t["booked"])) or "—"}
                              for t in rt.TABLES["tables"]],
                             width="stretch", hide_index=True)
                st.markdown("**🍛 Menu**")
                st.dataframe([{"dish": d["name"], "₹": d["price"],
                               "allergens": ", ".join(d["allergens"]) or "—"}
                              for d in rt.MENU["dishes"]],
                             width="stretch", hide_index=True)
