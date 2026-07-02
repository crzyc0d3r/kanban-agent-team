"""A tiny shared kanban board: the coordination layer that turns four agents into a team.

Every task is a row. When an agent finishes, it writes a summary of what it built and
what the next agent needs to know; the next agent reads those summaries before starting.
The board persists to JSON so you can watch it (or point other tools at it) between runs.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

TODO = "todo"
IN_PROGRESS = "in_progress"
DONE = "done"


@dataclass
class Task:
    id: int
    title: str
    role: str                    # pm | backend | frontend | tester
    description: str
    depends_on: list[int] = field(default_factory=list)
    status: str = TODO
    summary: str = ""            # handoff note written by the agent that finished it
    artifacts: list[str] = field(default_factory=list)
    updated_at: float = 0.0


class Board:
    def __init__(self, path: str | Path = "board.json") -> None:
        self.path = Path(path)
        self.tasks: list[Task] = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.tasks = [Task(**t) for t in data["tasks"]]

    # -- persistence --------------------------------------------------------
    def save(self) -> None:
        payload = {"tasks": [asdict(t) for t in self.tasks]}
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    # -- task lifecycle -----------------------------------------------------
    def add_task(self, title: str, role: str, description: str,
                 depends_on: list[int] | None = None) -> Task:
        task = Task(
            id=len(self.tasks) + 1,
            title=title,
            role=role,
            description=description,
            depends_on=depends_on or [],
            updated_at=time.time(),
        )
        self.tasks.append(task)
        self.save()
        return task

    def get(self, task_id: int) -> Task:
        for t in self.tasks:
            if t.id == task_id:
                return t
        raise KeyError(task_id)

    def next_ready(self) -> Task | None:
        """First TODO task whose dependencies are all done."""
        for t in self.tasks:
            if t.status == TODO and all(self.get(d).status == DONE for d in t.depends_on):
                return t
        return None

    def start(self, task: Task) -> None:
        task.status = IN_PROGRESS
        task.updated_at = time.time()
        self.save()

    def finish(self, task: Task, summary: str, artifacts: list[str] | None = None) -> None:
        task.status = DONE
        task.summary = summary
        task.artifacts = artifacts or []
        task.updated_at = time.time()
        self.save()

    def context_for(self, task: Task) -> str:
        """Handoff notes from completed dependencies (what the next agent reads)."""
        parts = []
        for dep_id in task.depends_on:
            dep = self.get(dep_id)
            parts.append(f"[task {dep.id} | {dep.role} | {dep.title}]\n{dep.summary}")
        return "\n\n".join(parts) if parts else "(no upstream summaries)"

    # -- display -------------------------------------------------------------
    def render(self) -> str:
        cols = {TODO: [], IN_PROGRESS: [], DONE: []}
        for t in self.tasks:
            cols[t.status].append(f"#{t.id} {t.title} ({t.role})")
        width = 34
        lines = ["".join(h.upper().ljust(width) for h in cols)]
        lines.append("-" * (width * 3))
        for i in range(max((len(v) for v in cols.values()), default=0)):
            row = ""
            for col in cols.values():
                cell = col[i] if i < len(col) else ""
                row += cell[:width - 2].ljust(width)
            lines.append(row)
        return "\n".join(lines)
