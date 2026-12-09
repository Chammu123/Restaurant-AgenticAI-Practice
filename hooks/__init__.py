"""Hooks package. Call `register_all_hooks()` once at start-up."""


def register_all_hooks() -> None:
    # Importing a module runs its @hooks.on(...) decorators.
    # Order matters: loggers first so they see events even if a later hook blocks.
    from hooks import logging_hooks, metrics_hooks, guardrails, approval_hooks, business_hooks  # noqa: F401
