"""
Plain Python tools the agents can call.

Each tool is a normal function plus a JSON schema (so Claude can call it in
Claude mode). Tools also emit *business events* through the hook manager,
e.g. `low_stock`, `allergy_detected`, `discount_requested`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from hooks.hook_manager import (
    ALLERGY_DETECTED, BILL_GENERATED, COMPLAINT_RECEIVED, DISCOUNT_REQUESTED,
    LOW_STOCK, OUT_OF_STOCK, RESERVATION_FULL, hooks,
)

DATA = Path(__file__).resolve().parent.parent / "data"


def _load(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def _save(name: str, obj: Any) -> None:
    (DATA / name).write_text(json.dumps(obj, indent=2), encoding="utf-8")


# In-memory restaurant state for one run (JSON files are the "database").
MENU = _load("menu.json")
INVENTORY = _load("inventory.json")
RECIPES = _load("recipes.json")
TABLES = _load("tables.json")
PRICING = _load("pricing.json")
DISHES = {d["id"]: d for d in MENU["dishes"]}

ALLERGEN_ALIASES = {
    "nut": "nuts", "nuts": "nuts", "peanut": "nuts", "peanuts": "nuts",
    "cashew": "nuts", "almond": "nuts", "pine": "nuts",
    "milk": "dairy", "dairy": "dairy", "lactose": "dairy", "cheese": "dairy",
    "gluten": "gluten", "wheat": "gluten",
}


def normalize_allergen(word: str) -> str:
    return ALLERGEN_ALIASES.get(word.strip().lower(), word.strip().lower())


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict
    fn: Callable[..., dict]

    def schema(self) -> dict:
        return {"name": self.name, "description": self.description,
                "input_schema": self.input_schema, "strict": True}


ITEMS_SCHEMA = {
    "type": "array",
    "description": "Order lines.",
    "items": {
        "type": "object",
        "properties": {"dish_id": {"type": "string"}, "qty": {"type": "integer"}},
        "required": ["dish_id", "qty"],
        "additionalProperties": False,
    },
}


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props,
            "required": list(props), "additionalProperties": False}


def _dish_name(dish_id: str) -> str:
    return DISHES.get(dish_id, {}).get("name", dish_id)


# --------------------------------------------------------------------------- #
# Waiter / Menu tools
# --------------------------------------------------------------------------- #
def search_menu(diet: str, exclude_allergen: str) -> dict:
    allergen = normalize_allergen(exclude_allergen) if exclude_allergen else ""
    results = [
        {"dish_id": d["id"], "name": d["name"], "category": d["category"],
         "price": d["price"], "allergens": d["allergens"]}
        for d in MENU["dishes"]
        if (not diet or diet.lower() in d["diet"])
        and (not allergen or allergen not in d["allergens"])
    ]
    return {"dishes": results}


def check_allergens(dish_ids: list[str], allergy: str) -> dict:
    allergen = normalize_allergen(allergy)
    unsafe = [i for i in dish_ids if allergen in DISHES.get(i, {}).get("allergens", [])]
    if unsafe:
        hooks.emit(ALLERGY_DETECTED, {"allergen": allergen, "dish_ids": unsafe,
                                      "dishes": [_dish_name(i) for i in unsafe]})
    return {"allergen": allergen,
            "unsafe": [{"dish_id": i, "name": _dish_name(i)} for i in unsafe],
            "safe": [{"dish_id": i, "name": _dish_name(i)} for i in dish_ids if i not in unsafe]}


def _in_stock(dish_id: str, qty: int = 1) -> bool:
    need = DISHES[dish_id]["ingredients"]
    return all(INVENTORY["stock"].get(ing, 0) >= n * qty for ing, n in need.items())


def suggest_alternatives(dish_id: str, avoid_allergen: str) -> dict:
    """Same-category dishes that are in stock and free of the allergen."""
    original = DISHES.get(dish_id)
    if not original:
        return {"error": f"Unknown dish {dish_id}"}
    allergen = normalize_allergen(avoid_allergen) if avoid_allergen else ""
    options = [
        {"dish_id": d["id"], "name": d["name"], "price": d["price"]}
        for d in MENU["dishes"]
        if d["id"] != dish_id and d["category"] == original["category"]
        and (not allergen or allergen not in d["allergens"]) and _in_stock(d["id"])
    ]
    return {"replacing": original["name"], "alternatives": options}


# --------------------------------------------------------------------------- #
# Inventory tools
# --------------------------------------------------------------------------- #
def check_stock(items: list[dict], _emit: bool = True) -> dict:
    report, threshold = [], INVENTORY["low_stock_threshold"]
    needed: dict[str, int] = {}
    for line in items:
        for ing, n in DISHES[line["dish_id"]]["ingredients"].items():
            needed[ing] = needed.get(ing, 0) + n * line["qty"]
    for line in items:
        ok = all(INVENTORY["stock"].get(ing, 0) >= needed[ing]
                 for ing in DISHES[line["dish_id"]]["ingredients"])
        report.append({"dish_id": line["dish_id"], "name": _dish_name(line["dish_id"]),
                       "qty": line["qty"], "available": ok})
        if not ok and _emit:
            hooks.emit(OUT_OF_STOCK, {"dish_id": line["dish_id"],
                                      "dish": _dish_name(line["dish_id"])})
    for ing, need in needed.items():
        left = INVENTORY["stock"].get(ing, 0) - need
        if _emit and 0 <= left < threshold:
            hooks.emit(LOW_STOCK, {"ingredient": ing, "left_after_order": left})
    return {"items": report}


def reserve_ingredients(items: list[dict]) -> dict:
    check = check_stock(items, _emit=False)
    if not all(i["available"] for i in check["items"]):
        return {"error": "Cannot reserve: some items are unavailable", **check}
    for line in items:
        for ing, n in DISHES[line["dish_id"]]["ingredients"].items():
            INVENTORY["stock"][ing] -= n * line["qty"]
    return {"reserved": True, "items": check["items"]}


# --------------------------------------------------------------------------- #
# Chef tools  (guardrail hooks watch `prepare_order`)
# --------------------------------------------------------------------------- #
def estimate_prep_time(items: list[dict]) -> dict:
    stations: dict[str, int] = {}
    for line in items:
        r = RECIPES["dishes"][line["dish_id"]]
        # same station cooks one batch per extra 2 portions
        batches = (line["qty"] + 1) // 2
        stations[r["station"]] = stations.get(r["station"], 0) + r["prep_minutes"] * batches
    return {"total_minutes": max(stations.values(), default=0), "per_station": stations}


def prepare_order(items: list[dict], notes: str) -> dict:
    est = estimate_prep_time(items)
    return {"status": "sent_to_kitchen", "items": [
        {"name": _dish_name(i["dish_id"]), "qty": i["qty"]} for i in items],
        "ready_in_minutes": est["total_minutes"], "notes": notes}


def get_order_status(order_ref: str) -> dict:
    # Simulated: the order is late because the tandoor is backed up.
    return {"order_ref": order_ref, "status": "cooking", "delay_minutes": 15,
            "reason": "Tandoor station backed up", "ready_in_minutes": 8}


# --------------------------------------------------------------------------- #
# Billing tools  (approval hook watches `discount_requested`)
# --------------------------------------------------------------------------- #
def generate_bill(items: list[dict], discount_percent: int, reason: str) -> dict:
    if discount_percent > PRICING["max_discount_percent"]:
        return {"error": f"Discount above {PRICING['max_discount_percent']}% is not allowed"}
    if discount_percent > 0:
        res = hooks.emit(DISCOUNT_REQUESTED, {"percent": discount_percent, "reason": reason})
        if not res.allow:
            return {"error": f"Discount not approved: {res.reason}"}
    lines = [{"name": _dish_name(i["dish_id"]), "qty": i["qty"],
              "unit_price": DISHES[i["dish_id"]]["price"],
              "amount": DISHES[i["dish_id"]]["price"] * i["qty"]} for i in items]
    subtotal = sum(l["amount"] for l in lines)
    discount = round(subtotal * discount_percent / 100, 2)
    gst = round((subtotal - discount) * PRICING["gst_percent"] / 100, 2)
    bill = {"lines": lines, "subtotal": subtotal, "discount_percent": discount_percent,
            "discount": discount, "gst_percent": PRICING["gst_percent"], "gst": gst,
            "total": round(subtotal - discount + gst, 2), "currency": MENU["currency"]}
    hooks.emit(BILL_GENERATED, {"bill": bill})
    return bill


# --------------------------------------------------------------------------- #
# Reservation tools
# --------------------------------------------------------------------------- #
def check_availability(party_size: int, time: str) -> dict:
    fits = [t for t in TABLES["tables"] if t["seats"] >= party_size]
    free_now = [t["id"] for t in fits if time not in t["booked"]]
    if free_now:
        return {"time": time, "available": True, "tables": free_now}
    alternatives = [s for s in TABLES["slots"]
                    if any(s not in t["booked"] for t in fits)]
    hooks.emit(RESERVATION_FULL, {"time": time, "party_size": party_size,
                                  "alternatives": alternatives})
    # nearest alternatives first
    def dist(s: str) -> int:
        h1, m1 = map(int, s.split(":")); h2, m2 = map(int, time.split(":"))
        return abs((h1 * 60 + m1) - (h2 * 60 + m2))
    return {"time": time, "available": False,
            "nearest_alternatives": sorted(alternatives, key=dist)[:3]}


def book_table(party_size: int, time: str, guest_name: str) -> dict:
    avail = check_availability(party_size, time)
    if not avail["available"]:
        return {"error": f"No table for {party_size} at {time}", **avail}
    table = min((t for t in TABLES["tables"] if t["id"] in avail["tables"]),
                key=lambda t: t["seats"])  # smallest table that fits
    table["booked"].append(time)
    return {"booked": True, "table": table["id"], "seats": table["seats"],
            "time": time, "guest": guest_name}


# --------------------------------------------------------------------------- #
# Manager-only tool
# --------------------------------------------------------------------------- #
def record_complaint(summary: str) -> dict:
    hooks.emit(COMPLAINT_RECEIVED, {"summary": summary,
                                    "at": datetime.now().isoformat(timespec="seconds")})
    return {"recorded": True}


# --------------------------------------------------------------------------- #
# Tool catalogues per agent
# --------------------------------------------------------------------------- #
WAITER_TOOLS = [
    Tool("search_menu", "List dishes, optionally filtered by diet (vegetarian/vegan or '') "
         "and excluding an allergen ('' for none).",
         _obj({"diet": {"type": "string"}, "exclude_allergen": {"type": "string"}}), search_menu),
    Tool("check_allergens", "Check which of the given dish ids contain the allergen.",
         _obj({"dish_ids": {"type": "array", "items": {"type": "string"}},
               "allergy": {"type": "string"}}), check_allergens),
    Tool("suggest_alternatives", "Suggest in-stock, same-category replacements for a dish, "
         "avoiding an allergen ('' for none).",
         _obj({"dish_id": {"type": "string"}, "avoid_allergen": {"type": "string"}}),
         suggest_alternatives),
]

INVENTORY_TOOLS = [
    Tool("check_stock", "Check whether ingredients are available for the order lines.",
         _obj({"items": ITEMS_SCHEMA}), check_stock),
    Tool("reserve_ingredients", "Deduct ingredients for the order lines from stock.",
         _obj({"items": ITEMS_SCHEMA}), reserve_ingredients),
]

CHEF_TOOLS = [
    Tool("estimate_prep_time", "Estimate total kitchen time in minutes for the order lines.",
         _obj({"items": ITEMS_SCHEMA}), estimate_prep_time),
    Tool("prepare_order", "Send the order lines to the kitchen with notes (e.g. allergies).",
         _obj({"items": ITEMS_SCHEMA, "notes": {"type": "string"}}), prepare_order),
    Tool("get_order_status", "Get the kitchen status of an existing order.",
         _obj({"order_ref": {"type": "string"}}), get_order_status),
]

BILLING_TOOLS = [
    Tool("generate_bill", "Create an itemized bill with GST. discount_percent 0 for none; "
         "discounts above 10% need human approval.",
         _obj({"items": ITEMS_SCHEMA, "discount_percent": {"type": "integer"},
               "reason": {"type": "string"}}), generate_bill),
]

RESERVATION_TOOLS = [
    Tool("check_availability", "Check table availability for a party size at a time (HH:MM, 24h).",
         _obj({"party_size": {"type": "integer"}, "time": {"type": "string"}}), check_availability),
    Tool("book_table", "Book the smallest free table that fits the party at a time (HH:MM, 24h).",
         _obj({"party_size": {"type": "integer"}, "time": {"type": "string"},
               "guest_name": {"type": "string"}}), book_table),
]


def reset_state() -> None:
    """Reload stock, tables etc. from the JSON files (in place)."""
    for obj, name in ((MENU, "menu.json"), (INVENTORY, "inventory.json"), (RECIPES, "recipes.json"),
                      (TABLES, "tables.json"), (PRICING, "pricing.json")):
        obj.clear()
        obj.update(_load(name))
    DISHES.clear()
    DISHES.update({d["id"]: d for d in MENU["dishes"]})


def save_order(record: dict) -> None:
    path = DATA / "orders.json"
    orders = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    orders.append(record)
    _save("orders.json", orders)
