"""Tiny local tracer: one JSON file per run in traces/. No account needed.
Later you can forward the same events to LangSmith or Langfuse."""
import json
import pathlib
import time
import uuid

TRACE_DIR = pathlib.Path(__file__).resolve().parents[1] / "traces"


class Tracer:
    def __init__(self, task_input: str, run_id: str | None = None):
        self.run_id = run_id or uuid.uuid4().hex[:8]
        self.task_input = task_input
        self.events = []
        self._t0 = time.time()

    def log(self, kind: str, **data):
        self.events.append({"t": round(time.time() - self._t0, 3), "kind": kind, **data})

    def path(self, folder: pathlib.Path | None = None) -> str:
        return str((pathlib.Path(folder) if folder else TRACE_DIR) / f"{self.run_id}.json")

    def save(self, folder: pathlib.Path | None = None) -> str:
        folder = pathlib.Path(folder) if folder else TRACE_DIR
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{self.run_id}.json"
        path.write_text(json.dumps({"run_id": self.run_id, "input": self.task_input,
                                    "events": self.events}, indent=2))
        return str(path)
