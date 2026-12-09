"""Ready-made demo requests. Each one shows a different multi-agent behaviour."""

SCENARIOS = [
    {"title": "Happy path",
     "teaches": "Plan -> delegate -> every agent reports -> manager combines",
     "message": "Table for 2 at 7:30pm please. We'd like 2 Veg Biryani and 1 Mango Sorbet."},
    {"title": "Allergy + full booking",
     "teaches": "Conflicts: time is full, a dish contains nuts -> manager re-plans",
     "message": "Table for 4 at 8pm. We want 2 Paneer Tikka and 1 Pasta Pesto. "
                "One of us is allergic to nuts."},
    {"title": "Out of stock",
     "teaches": "Inventory reports a problem -> Waiter finds substitute -> Inventory re-checks",
     "message": "Can we get 2 Chicken 65 and 2 Gulab Jamun for takeaway?"},
    {"title": "Guardrail hook",
     "teaches": "A careless manager skips the allergy check -> guardrail hook BLOCKS the unsafe "
                "dish -> manager fixes it",
     "message": "One Butter Chicken and one Veg Biryani please, I have a nut allergy.",
     "careless": True},
    {"title": "Complaint + human approval",
     "teaches": "Complaint hook logs feedback; 15% discount needs human approval",
     "message": "Our order of 2 Paneer Tikka and 1 Butter Chicken is 30 minutes late! "
                "This is terrible."},
]
