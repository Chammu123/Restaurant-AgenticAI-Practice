"""Tiny rule-based text parsing used by the offline mock brains and guardrails."""

from __future__ import annotations

import re

from tools.restaurant_tools import DISHES, normalize_allergen

WORD_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
            "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUM = r"(\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten)"


def _num(tok: str) -> int:
    return int(tok) if tok.isdigit() else WORD_NUM[tok.lower()]


def parse_items(text: str) -> list[dict]:
    """'2 paneer tikka and Pasta Pesto x1' -> [{'dish_id': 'D01', 'qty': 2}, ...]"""
    low, found = text.lower(), {}
    for dish_id, dish in DISHES.items():
        name = re.escape(dish["name"].lower())
        if not re.search(rf"\b{name}\b", low):
            continue
        m = (re.search(rf"\b{name}\s*x\s*(\d+)", low)
             or re.search(rf"\b{_NUM}\s+(?:x\s*)?(?:plates? of\s+)?{name}\b", low))
        found[dish_id] = _num(m.group(1)) if m else 1
    return [{"dish_id": k, "qty": v} for k, v in found.items()]


def items_text(items: list[dict]) -> str:
    return ", ".join(f"{DISHES[i['dish_id']]['name']} x{i['qty']}" for i in items) or "none"


def section(text: str, label: str) -> str:
    """Return the text after 'Label:' up to the end of that line ('' if missing)."""
    m = re.search(rf"{label}\s*:\s*(.*)", text, re.IGNORECASE)
    return m.group(1).strip() if m else ""


def parse_allergy(text: str) -> str:
    low = text.lower()
    labelled = section(low, "allergy")
    if labelled:
        return "" if labelled.startswith("none") else normalize_allergen(labelled.split()[0].strip(".,"))
    m = re.search(r"allergic to (\w+)", low) or re.search(r"(\w+)[- ]allerg(?:y|ic)", low)
    return normalize_allergen(m.group(1)) if m and m.group(1) not in ("no", "any") else ""


def parse_time(text: str) -> str:
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text.lower())
    if m:
        h, mins = int(m.group(1)) % 12, m.group(2) or "00"
        return f"{h + (12 if m.group(3) == 'pm' else 0):02d}:{mins}"
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else ""


def parse_party(text: str) -> int:
    m = re.search(rf"(?:table for|party of|for)\s+{_NUM}\b", text.lower())
    return _num(m.group(1)) if m else 0


def parse_discount(text: str) -> int:
    m = re.search(r"(\d+)\s*%", text)
    return int(m.group(1)) if m else 0


def is_complaint(text: str) -> bool:
    return bool(re.search(r"\b(late|cold|complain\w*|waiting|delay\w*|terrible|rude)\b", text.lower()))
