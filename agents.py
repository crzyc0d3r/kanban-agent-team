"""Role agents: a project manager, a backend developer, a frontend developer, a tester.

Two backends:

- **Mock mode** (default, offline): deterministic implementations that really produce a
  tiny working app in ``workspace/``, so the whole pipeline runs with zero API keys.
- **LLM mode**: set ``ANTHROPIC_API_KEY`` and pass ``--llm`` to the orchestrator; agents
  call the Anthropic Messages API (via plain ``requests``) and may write files by
  returning ``{"summary": ..., "files": {path: content}}``.

Each agent receives its task plus the handoff summaries of completed dependencies from
the shared kanban board -- that context passing is what makes them a team instead of
four strangers.
"""

from __future__ import annotations

import json
import os
import textwrap
from pathlib import Path

from board import Board, Task

WORKSPACE = Path("workspace")

ROLE_SYSTEM_PROMPTS = {
    "backend": "You are the backend developer on a small software team.",
    "frontend": "You are the frontend developer on a small software team.",
    "tester": "You are the QA tester on a small software team.",
}


# ---------------------------------------------------------------------------
# Optional LLM backend (Anthropic Messages API through plain requests).
# ---------------------------------------------------------------------------
def call_llm(system: str, prompt: str) -> str:
    import requests  # local import so mock mode needs no third-party deps

    api_key = os.environ["ANTHROPIC_API_KEY"]
    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
    resp = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 2048,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=120,
    )
    resp.raise_for_status()
    return "".join(b.get("text", "") for b in resp.json()["content"])


# ---------------------------------------------------------------------------
# Project manager: reads the goal, breaks it into linked tasks, assigns roles.
# ---------------------------------------------------------------------------
def plan(goal: str, board: Board, use_llm: bool = False) -> None:
    if use_llm:
        raw = call_llm(
            "You are the project manager on a 4-agent software team "
            "(roles: backend, frontend, tester).",
            "Break this goal into 3-6 ordered tasks as a JSON array of objects with "
            'keys "title", "role" (backend|frontend|tester), "description", and '
            '"depends_on" (list of 1-based indices of earlier tasks). Reply with '
            f"JSON only.\n\nGoal: {goal}",
        )
        try:
            start = raw.index("[")
            end = raw.rindex("]") + 1
            items = json.loads(raw[start:end])
        except (ValueError, json.JSONDecodeError):
            items = None
        if items:
            for item in items:
                board.add_task(
                    title=item.get("title", "untitled"),
                    role=item.get("role", "backend"),
                    description=item.get("description", ""),
                    depends_on=[int(d) for d in item.get("depends_on", [])],
                )
            return
        # fall through to the deterministic plan if parsing failed

    t1 = board.add_task(
        title="Stand up the backend API",
        role="backend",
        description=f"Implement a minimal HTTP API for: {goal}. "
                    "Document every endpoint in your handoff summary.",
    )
    t2 = board.add_task(
        title="Build the frontend UI",
        role="frontend",
        description=f"Build a single-page UI for: {goal}. "
                    "Use exactly the endpoints described in the backend summary.",
        depends_on=[t1.id],
    )
    board.add_task(
        title="Verify the app end-to-end",
        role="tester",
        description="Check the delivered artifacts against the upstream summaries "
                    "and write a test report.",
        depends_on=[t1.id, t2.id],
    )


# ---------------------------------------------------------------------------
# Worker agents.
# ---------------------------------------------------------------------------
def run_agent(task: Task, context: str, use_llm: bool = False) -> tuple[str, list[str]]:
    """Execute a task; return (handoff_summary, artifact_paths)."""
    WORKSPACE.mkdir(exist_ok=True)
    if use_llm:
        return _run_llm_agent(task, context)
    return _MOCK_IMPLS[task.role](task, context)


def _run_llm_agent(task: Task, context: str) -> tuple[str, list[str]]:
    system = ROLE_SYSTEM_PROMPTS.get(task.role, "You are a software engineer.")
    raw = call_llm(
        system,
        "Complete this kanban task. Reply with a JSON object: "
        '{"summary": "<handoff note: what you built and what the next agent needs '
        'to know>", "files": {"<relative path>": "<file content>"}} (files may be '
        "empty). JSON only.\n\n"
        f"Task: {task.title}\nDetails: {task.description}\n\n"
        f"Handoff notes from completed upstream tasks:\n{context}",
    )
    artifacts: list[str] = []
    try:
        start = raw.index("{")
        end = raw.rindex("}") + 1
        obj = json.loads(raw[start:end])
        summary = obj.get("summary", raw.strip())
        for rel_path, content in (obj.get("files") or {}).items():
            safe = WORKSPACE / Path(rel_path).name  # flatten: no path escapes
            safe.write_text(content, encoding="utf-8")
            artifacts.append(str(safe))
    except (ValueError, json.JSONDecodeError):
        summary = raw.strip()
    return summary, artifacts


# ---------------------------------------------------------------------------
# Deterministic mock implementations (offline demo).
# ---------------------------------------------------------------------------
def _mock_backend(task: Task, context: str) -> tuple[str, list[str]]:
    path = WORKSPACE / "backend.py"
    path.write_text(textwrap.dedent('''\
        """Minimal stdlib JSON API produced by the backend agent.

        Run:  python workspace/backend.py   (serves on http://localhost:8123)
        """
        import json
        from http.server import BaseHTTPRequestHandler, HTTPServer

        NOTES = []


        class Handler(BaseHTTPRequestHandler):
            def _send(self, code, payload):
                body = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/api/notes":
                    self._send(200, NOTES)
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                if self.path == "/api/notes":
                    length = int(self.headers.get("Content-Length", 0))
                    note = json.loads(self.rfile.read(length) or b"{}")
                    note["id"] = len(NOTES) + 1
                    NOTES.append(note)
                    self._send(201, note)
                else:
                    self._send(404, {"error": "not found"})

            def log_message(self, *args):
                pass


        if __name__ == "__main__":
            print("backend listening on http://localhost:8123")
            HTTPServer(("127.0.0.1", 8123), Handler).serve_forever()
    '''), encoding="utf-8")
    summary = (
        "Backend is up. Base URL http://localhost:8123. Endpoints: "
        "GET /api/notes returns a JSON list of notes; POST /api/notes with "
        '{"text": string} creates a note and returns it with an "id" field. '
        "CORS is open. Start it with: python workspace/backend.py"
    )
    return summary, [str(path)]


def _mock_frontend(task: Task, context: str) -> tuple[str, list[str]]:
    # The frontend agent reads the backend handoff instead of guessing the API shape.
    base_url = "http://localhost:8123"
    if "http://localhost:" in context:
        start = context.index("http://localhost:")
        base_url = context[start:].split()[0].rstrip(".,")
    path = WORKSPACE / "index.html"
    path.write_text(textwrap.dedent(f'''\
        <!DOCTYPE html>
        <html>
        <head><meta charset="utf-8"><title>Notes</title>
        <style>
          body {{ font-family: sans-serif; max-width: 560px; margin: 3rem auto; }}
          li {{ margin: .4rem 0; }} input {{ width: 70%; padding: .4rem; }}
        </style></head>
        <body>
          <h1>Notes</h1>
          <input id="text" placeholder="New note..."> <button onclick="add()">Add</button>
          <ul id="list"></ul>
          <script>
            const API = "{base_url}/api/notes";
            async function refresh() {{
              const notes = await (await fetch(API)).json();
              document.getElementById("list").innerHTML =
                notes.map(n => `<li>#${{n.id}} ${{n.text}}</li>`).join("");
            }}
            async function add() {{
              const box = document.getElementById("text");
              await fetch(API, {{ method: "POST",
                headers: {{ "Content-Type": "application/json" }},
                body: JSON.stringify({{ text: box.value }}) }});
              box.value = ""; refresh();
            }}
            refresh();
          </script>
        </body>
        </html>
    '''), encoding="utf-8")
    summary = (
        f"Frontend delivered at workspace/index.html. It lists notes from "
        f"{base_url}/api/notes and creates them via POST, exactly as documented in "
        "the backend handoff. Open the file in a browser with the backend running."
    )
    return summary, [str(path)]


def _mock_tester(task: Task, context: str) -> tuple[str, list[str]]:
    checks = []
    backend_ok = (WORKSPACE / "backend.py").exists()
    frontend_ok = (WORKSPACE / "index.html").exists()
    checks.append(("backend artifact exists", backend_ok))
    checks.append(("frontend artifact exists", frontend_ok))
    api_documented = "/api/notes" in context
    checks.append(("API endpoints documented in handoff", api_documented))
    if frontend_ok:
        html = (WORKSPACE / "index.html").read_text(encoding="utf-8")
        checks.append(("frontend targets the documented API", "/api/notes" in html))
    passed = sum(1 for _, ok in checks if ok)
    report_lines = ["# Test report", ""]
    report_lines += [f"- [{'x' if ok else ' '}] {name}" for name, ok in checks]
    report_lines.append(f"\n{passed}/{len(checks)} checks passed.")
    path = WORKSPACE / "test_report.md"
    path.write_text("\n".join(report_lines), encoding="utf-8")
    summary = f"Ran {len(checks)} checks, {passed} passed. Full report in {path}."
    return summary, [str(path)]


_MOCK_IMPLS = {
    "backend": _mock_backend,
    "frontend": _mock_frontend,
    "tester": _mock_tester,
}
