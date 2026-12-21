"""Phone Control Hub PRO — task queue & orchestration.

Runs device operations — single-device or fleet-wide — on a bounded worker
pool so a 20-phone bulk install cannot eat every core (PRO plan §3: "تحديد
حدود للتزامن" and §8: "طوابير مهام وجدولة وحدود للتزامن").

A task = list of steps, each step = callable(serial) -> str|dict. Steps run
sequentially per device (that's a *scenario*: open app → act → screenshot),
devices run in parallel up to the concurrency limit. Every step outcome is
recorded per device — acceptance criterion "عرض نجاح أو فشل كل مهمة بصورة
مستقلة".

Stdlib only.
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import events


class Task:
    def __init__(self, name: str, serials: list[str], steps: list, concurrency: int = 4):
        self.id = uuid.uuid4().hex[:12]
        self.name = name
        self.serials = list(serials)
        self.steps = steps                    # list[(label, callable)]
        self.concurrency = concurrency
        self.created_at = time.time()
        self.status = "pending"               # pending|running|done|failed|partial
        self.results: dict[str, list[dict]] = {}   # serial -> step results
        self.error: str | None = None
        self._lock = threading.Lock()

    def to_dict(self, include_results: bool = True) -> dict:
        out = {
            "id": self.id,
            "name": self.name,
            "serials": self.serials,
            "step_labels": [label for label, _ in self.steps],
            "concurrency": self.concurrency,
            "status": self.status,
            "created_at": self.created_at,
            "error": self.error,
        }
        if include_results:
            out["results"] = self.results
        return out


class Orchestrator:
    """Queue + bounded pool. Submit tasks; poll status; results per device."""

    def __init__(self, max_workers: int = 4):
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers, thread_name_prefix="pch-task")
        self.tasks: dict[str, Task] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ #
    def submit(self, name: str, serials: list[str], steps: list,
               concurrency: int = 4) -> Task:
        task = Task(name, serials, steps, concurrency)
        with self._lock:
            self.tasks[task.id] = task
        events.publish("task_submitted", task_id=task.id, name=name,
                       devices=len(serials))
        self._executor.submit(self._run, task)
        return task

    def get(self, task_id: str) -> Task | None:
        return self.tasks.get(task_id)

    def list_tasks(self) -> list[dict]:
        return [t.to_dict(include_results=False)
                for t in sorted(self.tasks.values(),
                                key=lambda t: t.created_at, reverse=True)]

    def shutdown(self) -> None:
        self._executor.shutdown(wait=False, cancel_futures=True)

    # ------------------------------------------------------------------ #
    def _run(self, task: Task) -> None:
        task.status = "running"
        events.publish("task_started", task_id=task.id)
        device_pool = ThreadPoolExecutor(
            max_workers=min(task.concurrency, max(1, len(task.serials))),
            thread_name_prefix=f"task-{task.id}",
        )
        try:
            futures = {device_pool.submit(self._run_device, task, s): s
                       for s in task.serials}
            failures = 0
            for fut in futures:
                if not fut.result():
                    failures += 1
        except Exception as e:  # engine-level failure
            task.status = "failed"
            task.error = str(e)
            events.publish("task_failed", task_id=task.id, error=str(e))
            return
        finally:
            device_pool.shutdown(wait=True)

        with task._lock:
            task.status = "done" if failures == 0 else (
                "partial" if failures < len(task.serials) else "failed")
        events.publish("task_finished", task_id=task.id, status=task.status)

    def _run_device(self, task: Task, serial: str) -> bool:
        """Run all steps on one device. Returns overall success."""
        results = []
        ok = True
        for label, fn in task.steps:
            step_result = {"step": label, "status": "running", "started": time.time()}
            try:
                out = fn(serial)
                step_result.update({"status": "ok",
                                    "output": out if isinstance(out, dict) else str(out)})
            except Exception as e:
                ok = False
                step_result.update({"status": "error", "error": str(e)})
            step_result["finished"] = time.time()
            results.append(step_result)
            events.publish("task_step", task_id=task.id, serial=serial,
                           step=label, status=step_result["status"])
        with task._lock:
            task.results[serial] = results
        return ok
