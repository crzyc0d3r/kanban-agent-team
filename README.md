# kanban-agent-team

A 4-agent software team — project manager, backend developer, frontend developer, tester —
coordinated by a **shared kanban board**, in a few hundred lines of Python.

## The idea

What turns four agents into a team instead of four strangers is a shared board:

- The **PM** reads a goal, breaks it into linked tasks, and assigns each to the right role.
- Every task is a row with dependencies. When an agent finishes, it writes a **handoff
  summary** of what it built and what the next agent needs to know.
- The next agent reads those summaries before it starts — so the frontend developer never
  guesses the API shape, and the tester knows exactly what to verify.

Context passing through the board also keeps each agent's working context small: instead of
one agent remembering every table and endpoint it created (and burning its context window),
each task starts fresh from the concise upstream summaries.

The repo ships with deterministic **mock agents** so the whole pipeline runs offline and
actually produces a working micro-app (a stdlib JSON API + an HTML page + a test report).
Flip on `--llm` to replace them with real Claude-backed agents.

In the setup that inspired this, the backend agent's reliability came from giving it
[InsForge](https://github.com/InsForge/insforge) — an open-source, agent-native backend
(database, auth, storage, edge functions) — as a skill, and the whole team was driven from
Telegram. Both are natural extensions here: swap the backend agent's implementation for
InsForge CLI calls, and put a chat front-end in front of `orchestrator.py`.

## CODE MAP

| File | Responsibility |
|------|----------------|
| `board.py` | Kanban board: `Task` rows, JSON persistence, dependency-aware `next_ready()`, handoff-context assembly, ASCII rendering. |
| `agents.py` | PM planner + role agents. Mock implementations (offline, deterministic) and an LLM path via the Anthropic Messages API. |
| `orchestrator.py` | Mission control loop: plan → pick ready task → run agent with upstream summaries → write summary back → repeat. |
| `requirements.txt` | `requests` (LLM mode only; mock mode is stdlib-only). |
| `.gitignore` | Board state, generated workspace, caches. |

## Architecture

```mermaid
flowchart TB
    G[Goal] --> PM[PM agent: plan]
    PM -->|linked tasks| KB[(Kanban board<br/>board.json)]
    KB -->|next ready task + upstream summaries| BE[Backend agent]
    BE -->|handoff summary + backend.py| KB
    KB -->|reads backend summary| FE[Frontend agent]
    FE -->|handoff summary + index.html| KB
    KB -->|reads both summaries| QA[Tester agent]
    QA -->|test_report.md| KB
    KB --> OUT[workspace/ artifacts]
```

## Run

```bash
# offline demo (no keys, no deps beyond stdlib)
python orchestrator.py --fresh

# custom goal
python orchestrator.py --fresh --goal "a tiny bookmarks manager"

# real LLM agents (placeholder env var — set your own key)
pip install -r requirements.txt
export ANTHROPIC_API_KEY="your-key-here"
python orchestrator.py --fresh --llm
```

After the mock run:

```bash
python workspace/backend.py    # serves http://localhost:8123
# open workspace/index.html in a browser
# read workspace/test_report.md
```

The board is printed after every step and persisted to `board.json`, so you can watch tasks
move `TODO → IN_PROGRESS → DONE` and read every handoff summary.
