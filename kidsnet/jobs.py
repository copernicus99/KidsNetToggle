"""One automation worker: Playwright is created and used on this thread only."""
from __future__ import annotations

import copy
import queue
import threading
import time
import uuid
from datetime import datetime, timezone


class BusyError(Exception):
    pass


class Cancelled(Exception):
    pass


class UserError(Exception):
    """A message intentionally safe to show in the local app."""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobContext:
    def __init__(self, manager, job_id):
        self.manager, self.job_id = manager, job_id

    def update(self, message, **fields):
        self.manager._update(self.job_id, message=message, **fields)

    def check_cancelled(self):
        if self.manager.cancel_event.is_set():
            raise Cancelled("Stopped. Settings already submitted remain in effect.")

    def confirm(self, message, pump):
        self.manager.continue_event.clear()
        self.update(message, awaiting_continue=True)
        deadline = time.monotonic() + 600
        try:
            while not self.manager.continue_event.is_set():
                self.check_cancelled()
                if time.monotonic() > deadline:
                    raise UserError("Setup timed out. Start setup again when ready.")
                pump(100)
        finally:
            self.update(message, awaiting_continue=False)

    def component(self, key, **fields):
        self.manager._component(key, **fields)


class JobManager:
    def __init__(self, adapter_factory):
        self.factory = adapter_factory
        self.lock = threading.RLock()
        self.queue = queue.Queue()
        self.stop_event = threading.Event()
        self.cancel_event = threading.Event()
        self.continue_event = threading.Event()
        self.current = None
        self.components = {
            key: {"enabled": None, "phase": "unknown", "checked_at": None}
            for key in ("guest", "ethernet")}
        self.thread = threading.Thread(target=self._work, name="nebula-worker", daemon=True)
        self.thread.start()

    def submit(self, action: str, payload: dict | None = None) -> str:
        if action not in {"login", "setup", "check", "off", "on"}:
            raise ValueError("Unknown action.")
        with self.lock:
            if self.current and self.current["state"] in {"queued", "running"}:
                raise BusyError("Another action is running. Wait for it to finish.")
            job_id = uuid.uuid4().hex
            self.current = {"id": job_id, "action": action, "state": "queued",
                            "message": "Queued", "awaiting_continue": False,
                            "started_at": now(), "finished_at": None}
            self.cancel_event.clear()
            self.continue_event.clear()
            self.queue.put((job_id, action, payload or {}))
            return job_id

    def snapshot(self):
        with self.lock:
            return copy.deepcopy({"job": self.current, "components": self.components})

    def _update(self, job_id, **fields):
        with self.lock:
            if self.current and self.current["id"] == job_id:
                self.current.update(fields)

    def _component(self, key, **fields):
        with self.lock:
            self.components[key].update(fields)

    def signal(self, job_id, action):
        with self.lock:
            if not self.current or self.current["id"] != job_id:
                raise ValueError("This action is no longer current.")
            if self.current["state"] not in {"queued", "running"}:
                raise ValueError("This action has already finished.")
            if action == "continue" and self.current["awaiting_continue"]:
                self.continue_event.set()
            elif action == "cancel":
                self.cancel_event.set()
            else:
                raise ValueError("The action is not waiting for Continue.")

    def _work(self):
        adapter = None
        try:
            while not self.stop_event.is_set():
                try:
                    job_id, action, payload = self.queue.get(timeout=0.15)
                except queue.Empty:
                    if adapter:
                        try:
                            adapter.pump(50)
                        except Exception:
                            # Browser was closed manually. Recreate on next task.
                            adapter.close()
                            adapter = None
                    continue
                self._update(job_id, state="running")
                context = JobContext(self, job_id)
                try:
                    context.check_cancelled()
                    if adapter is None:
                        adapter = self.factory()
                    adapter.execute(action, payload, context)
                    self._update(job_id, state="succeeded", finished_at=now(), awaiting_continue=False)
                except Cancelled as exc:
                    self._update(job_id, state="cancelled", message=str(exc),
                                 finished_at=now(), awaiting_continue=False)
                except UserError as exc:
                    self._update(job_id, state="failed", message=str(exc),
                                 finished_at=now(), awaiting_continue=False)
                except Exception as exc:
                    # Raw browser errors may contain HTML or account details.
                    self._update(job_id, state="failed", message=(
                        f"Automation stopped ({type(exc).__name__}). Open Nebula login or rerun setup. "
                        "Check both settings manually if a change was submitted."),
                        finished_at=now(), awaiting_continue=False)
                finally:
                    self.queue.task_done()
        finally:
            if adapter:
                adapter.close()

    def close(self):
        self.stop_event.set()
        self.cancel_event.set()
        self.thread.join(timeout=5)
