"""Reservation agent: tables and time slots."""

from agents.base_agent import BaseAgent, called
from tools.parsing import parse_party, parse_time
from tools.restaurant_tools import RESERVATION_TOOLS


class ReservationAgent(BaseAgent):
    name = "reservation"
    role = "Table availability and bookings"
    system_prompt = (
        "You are the Reservation agent of a restaurant. You report to the Manager agent.\n"
        "Check availability and book a table. Times are HH:MM 24h. If the requested time "
        "is full, book the nearest free slot and clearly say the time changed.\n"
        "Keep the report to 1-2 sentences."
    )

    def __init__(self, llm):
        super().__init__(llm, RESERVATION_TOOLS)

    def mock_next(self, task, results):
        party, time = parse_party(task) or 2, parse_time(task)
        if not called(results, "check_availability"):
            return "tool", "check_availability", {"party_size": party, "time": time}
        avail = called(results, "check_availability")[0]["result"]
        slot = time if avail["available"] else (avail["nearest_alternatives"] or [None])[0]
        if slot is None:
            return "final", f"Fully booked for {party} tonight."
        if not called(results, "book_table"):
            return "tool", "book_table", {"party_size": party, "time": slot, "guest_name": "Guest"}
        b = called(results, "book_table")[0]["result"]
        if "error" in b:
            return "final", f"Booking failed: {b['error']}"
        changed = "" if slot == time else f"{time} was full, so I booked the nearest slot. "
        return "final", f"{changed}Booked table {b['table']} ({b['seats']} seats) for {party} at {b['time']}."
