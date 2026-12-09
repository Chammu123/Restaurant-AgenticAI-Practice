"""
Command-line demo.

    python main.py                 # interactive chat
    python main.py --scenario 2    # run a preset scenario (1-5)
    python main.py --all           # run every scenario
    python main.py --mode claude   # force real Claude (needs ANTHROPIC_API_KEY)
"""

import argparse
import sys

from config import resolve_mode
from hooks import register_all_hooks
from scenarios import SCENARIOS


def build_manager(mode: str, careless: bool = False):
    from agents.manager_agent import ManagerAgent
    from llm import make_llm
    return ManagerAgent(make_llm(mode), careless=careless)


def run_one(mode: str, message: str, approval: str, careless: bool = False) -> None:
    from tools.restaurant_tools import reset_state
    reset_state()
    reply = build_manager(mode, careless).handle(message, approval=approval)
    print(f"\n\033[1mManager -> Guest:\033[0m\n{reply}\n")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Agentic AI Restaurant")
    p.add_argument("--mode", choices=["auto", "mock", "claude"], default="auto")
    p.add_argument("--scenario", type=int, help="run preset scenario 1-5")
    p.add_argument("--all", action="store_true", help="run every scenario")
    p.add_argument("--approve", choices=["ask", "yes", "no"], default="ask",
                   help="how to answer human-approval prompts")
    args = p.parse_args()

    register_all_hooks()
    mode = resolve_mode(args.mode)
    print(f"\033[90mMode: {mode}{' (offline, no API key needed)' if mode == 'mock' else ''}\033[0m")

    if args.all or args.scenario:
        chosen = SCENARIOS if args.all else [SCENARIOS[args.scenario - 1]]
        for s in chosen:
            print(f"\n\033[1m=== {s['title']} ===\033[0m  {s['teaches']}")
            run_one(mode, s["message"], args.approve, s.get("careless", False))
        return

    manager = build_manager(mode)
    print("Type your request (or 'quit').")
    while True:
        try:
            msg = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if msg.lower() in ("quit", "exit"):
            break
        if msg:
            print(f"\n\033[1mManager -> Guest:\033[0m\n{manager.handle(msg, approval=args.approve)}")


if __name__ == "__main__":
    main()
