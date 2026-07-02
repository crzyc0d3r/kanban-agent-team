"""Mission control: run the 4-agent team against a goal, coordinated by the board.

Usage:
    python orchestrator.py                                # offline mock demo
    python orchestrator.py --goal "a tiny notes app"
    ANTHROPIC_API_KEY=... python orchestrator.py --llm    # real LLM agents
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import agents
from board import Board


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--goal", default="a tiny collaborative notes app")
    parser.add_argument("--board", default="board.json")
    parser.add_argument("--llm", action="store_true",
                        help="use the Anthropic API instead of mock agents")
    parser.add_argument("--fresh", action="store_true", help="delete any existing board")
    args = parser.parse_args()

    if args.llm and not os.environ.get("ANTHROPIC_API_KEY"):
        print("error: --llm requires the ANTHROPIC_API_KEY env var", file=sys.stderr)
        return 1

    board_path = Path(args.board)
    if args.fresh and board_path.exists():
        board_path.unlink()
    board = Board(board_path)

    if not board.tasks:
        print(f"[pm] planning goal: {args.goal!r}")
        agents.plan(args.goal, board, use_llm=args.llm)
    print("\n" + board.render())

    while (task := board.next_ready()) is not None:
        print(f"\n[{task.role}] picking up task #{task.id}: {task.title}")
        board.start(task)
        context = board.context_for(task)
        summary, artifacts = agents.run_agent(task, context, use_llm=args.llm)
        board.finish(task, summary, artifacts)
        print(f"[{task.role}] done. handoff summary:\n    {summary}")
        print("\n" + board.render())

    stuck = [t for t in board.tasks if t.status != "done"]
    if stuck:
        print(f"\n{len(stuck)} task(s) could not run (unmet dependencies?): "
              + ", ".join(f"#{t.id}" for t in stuck))
        return 1

    print("\nAll tasks done. Artifacts in workspace/, board state in "
          f"{board_path}. Try: python workspace/backend.py, then open "
          "workspace/index.html.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
