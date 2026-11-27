import json
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from config import settings
from models import Run, RunStatus

TERMINAL_EVENTS = {"run.finished", "run.failed", "run.cancelled"}
KEEPALIVE_SECONDS = 15
VERDICT_STEPS = {"argue", "judge", "prove", "audit"}


class Cancelled(BaseException):
    pass


class Budget:
    def __init__(self, limit: float, reserve: float) -> None:
        self.end = time.monotonic() + limit
        self.reserve = min(reserve, limit / 2)

    def left(self, step: str) -> float:
        held_back = 0 if step in VERDICT_STEPS else self.reserve
        return self.end - held_back - time.monotonic()


class Tally:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.counts: dict[str, float] = defaultdict(float)

    def add(self, key: str, amount: float = 1) -> float:
        with self.lock:
            self.counts[key] += amount
            return self.counts[key]

    def value(self, key: str) -> float:
        with self.lock:
            return self.counts[key]


class RunHandle:
    def __init__(self, run: Run) -> None:
        self.run = run
        self.tally = Tally()
        self.events: list[tuple[str, Any]] = []
        self.condition = threading.Condition()
        self.finished = False
        self.cancelled = threading.Event()
        self.time_limit: float = settings.case_time_limit

    @property
    def folder(self) -> Path:
        return settings.runs_dir / self.run.id

    @property
    def assets(self) -> Path:
        target = self.folder / "assets"
        target.mkdir(parents=True, exist_ok=True)
        return target

    def asset_path(self, name: str) -> str:
        return f"/api/runs/{self.run.id}/assets/{name}"

    def emit(self, event: str, data: Any) -> None:
        payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
        with self.condition:
            if self.finished:
                return
            self.events.append((event, payload))
            if event in TERMINAL_EVENTS:
                self.finished = True
            self.condition.notify_all()

    def status(self, text: str) -> None:
        self.emit("status", {"text": text})

    def checkpoint(self) -> None:
        if self.cancelled.is_set():
            raise Cancelled

    def conclude(self, status: RunStatus) -> bool:
        with self.condition:
            if self.run.status != "running":
                return False
            self.run.status = status
            return True

    def cancel(self) -> bool:
        if not self.conclude("cancelled"):
            return False
        self.cancelled.set()
        self.save()
        self.emit("run.cancelled", {})
        return True

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        (self.folder / "run.json").write_text(self.run.model_dump_json(indent=2))

    def stream(self) -> Iterator[str]:
        position = 0
        while True:
            with self.condition:
                if position >= len(self.events) and not self.finished:
                    self.condition.wait(timeout=KEEPALIVE_SECONDS)
                pending = self.events[position:]
                position += len(pending)
                done = self.finished and position >= len(self.events)
            if not pending:
                yield ": keepalive\n\n"
            for event, payload in pending:
                yield f"event: {event}\ndata: {json.dumps(payload, default=str)}\n\n"
            if done:
                return


def new_handle(url: str) -> RunHandle:
    return RunHandle(Run(id=uuid.uuid4().hex[:12], url=url))


class RunRegistry:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.handles: dict[str, RunHandle] = {}

    def start(self, url: str, execute: Callable[[RunHandle], None]) -> RunHandle:
        handle = new_handle(url)
        with self.lock:
            self.handles[handle.run.id] = handle
        threading.Thread(target=execute, args=(handle,), daemon=True).start()
        return handle

    def get(self, run_id: str) -> RunHandle | None:
        with self.lock:
            handle = self.handles.get(run_id)
        if handle:
            return handle
        stored = settings.runs_dir / run_id / "run.json"
        if not stored.exists():
            return None
        restored = RunHandle(Run.model_validate_json(stored.read_text()))
        restored.events = replay_events(restored.run)
        restored.finished = True
        return restored


def replay_events(run: Run) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = [("run.started", {"run_id": run.id, "url": run.url})]
    if run.screenshot:
        events.append(
            (
                "page.captured",
                {
                    "screenshot": run.screenshot,
                    "mobile_screenshot": run.mobile_screenshot,
                    "page_width": run.page_width,
                    "page_height": run.page_height,
                    "title": run.title,
                },
            )
        )
    events.extend(("step", step.model_dump(mode="json")) for step in run.steps)
    events.extend(("check", check.model_dump(mode="json")) for check in run.checks)
    events.extend(("pin", finding.model_dump(mode="json")) for finding in run.findings)
    events.extend(("signal", signal.model_dump(mode="json")) for signal in run.signals)
    if run.evidence_image:
        events.append(("evidence", {"image": run.evidence_image}))
    if run.verdict:
        events.append(("verdict", run.verdict.model_dump(mode="json")))
    if run.status == "cancelled":
        events.append(("run.cancelled", {}))
    elif run.status == "failed":
        events.append(("run.failed", {"message": run.error or "The run failed."}))
    else:
        events.append(("run.finished", run.ledger.model_dump(mode="json")))
    return events
