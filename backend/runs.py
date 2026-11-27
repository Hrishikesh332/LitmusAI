import json
import logging
import re
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel

from config import settings
from models import Run, RunStatus

logger = logging.getLogger("taste")

TERMINAL_EVENTS = {"run.finished", "run.failed", "run.cancelled"}
KEEPALIVE_SECONDS = 15
VERDICT_STEPS = {"argue", "judge", "prove", "audit"}
INDEX_PAGE = re.compile(r"^/index\.(html?|php)$", re.IGNORECASE)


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
        draft = self.folder / ".run.json.tmp"
        draft.write_text(self.run.model_dump_json(indent=2))
        draft.replace(self.folder / "run.json")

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


def url_key(url: str) -> str:
    parsed = urlparse(url)
    path = INDEX_PAGE.sub("", parsed.path).rstrip("/")
    return f"{parsed.netloc.lower().removeprefix('www.')}{path}"


def load_run(path: Path) -> Run | None:
    try:
        return Run.model_validate_json(path.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.warning("Could not read the saved run %s", path, exc_info=True)
        return None


def is_final(run: Run) -> bool:
    return run.verdict is not None and not run.verdict.provisional


def saved_result(url: str) -> Run | None:
    key = url_key(url)
    stored = (load_run(path) for path in settings.runs_dir.glob("*/run.json"))
    matches = (run for run in stored if run and run.status == "done" and is_final(run) and url_key(run.url) == key)
    return max(matches, key=lambda run: run.created_at, default=None)


class RunRegistry:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.handles: dict[str, RunHandle] = {}
        self.workers: dict[str, threading.Thread] = {}

    def start(self, url: str, execute: Callable[[RunHandle], None], fresh: bool = False) -> tuple[str, bool]:
        with self.lock:
            existing = self.running(url) or (None if fresh else saved_result(url))
            if existing:
                return existing.id, True
            handle = new_handle(url)
            worker = threading.Thread(target=execute, args=(handle,), daemon=True)
            self.handles[handle.run.id] = handle
            self.workers[handle.run.id] = worker
            worker.start()
        return handle.run.id, False

    def running(self, url: str) -> Run | None:
        key = url_key(url)
        for run_id, handle in self.handles.items():
            alive = self.workers[run_id].is_alive() and not handle.finished
            if alive and handle.run.status in {"running", "done"} and url_key(handle.run.url) == key:
                return handle.run
        return None

    def get(self, run_id: str) -> RunHandle | None:
        with self.lock:
            handle = self.handles.get(run_id)
        if handle:
            return handle
        run = load_run(settings.runs_dir / run_id / "run.json")
        if run is None:
            return None
        restored = RunHandle(run)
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
