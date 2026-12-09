"""Restaurant rules: alerts, saved orders, complaints, conflict tracking."""

from datetime import datetime
from pathlib import Path

from hooks.hook_manager import (
    ALLERGY_DETECTED, BILL_GENERATED, COMPLAINT_RECEIVED, LOW_STOCK, ON_CONFLICT,
    OUT_OF_STOCK, RESERVATION_FULL, hooks,
)
from tools.restaurant_tools import save_order

LOGS = Path(__file__).resolve().parent.parent / "logs"


def _append(file: str, line: str) -> None:
    LOGS.mkdir(exist_ok=True)
    with open(LOGS / file, "a", encoding="utf-8") as f:
        f.write(f"{datetime.now().isoformat(timespec='seconds')}  {line}\n")


@hooks.on(LOW_STOCK)
def reorder_alert(e):
    _append("alerts.log", f"REORDER {e['ingredient']} (left after order: {e['left_after_order']})")


@hooks.on(BILL_GENERATED)
def persist_order(e):
    save_order({"at": datetime.now().isoformat(timespec="seconds"), **e["bill"]})


@hooks.on(COMPLAINT_RECEIVED)
def log_complaint(e):
    _append("feedback.log", f"COMPLAINT {e['summary']}")


# Business problems are conflicts the manager has to resolve.
@hooks.on(OUT_OF_STOCK)
def conflict_stock(e):
    hooks.emit(ON_CONFLICT, {"detail": f"{e['dish']} is out of stock -> needs substitute"})


@hooks.on(RESERVATION_FULL)
def conflict_full(e):
    hooks.emit(ON_CONFLICT, {"detail": f"No table for {e['party_size']} at {e['time']} -> offer another slot"})


@hooks.on(ALLERGY_DETECTED)
def conflict_allergy(e):
    hooks.emit(ON_CONFLICT, {"detail": f"{', '.join(e['dishes'])} contain(s) {e['allergen']} -> swap dish"})
