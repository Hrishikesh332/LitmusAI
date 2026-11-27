import asyncio
import shutil
import threading
import time

import pytest

from agent import pipeline
from agent.score import score
from app import create_app
from config import settings
from models import (
    AxisScore,
    Check,
    Finding,
    Highlight,
    Link,
    Reason,
    Run,
    Source,
    Step,
    Verdict,
)
from runs import Budget, Cancelled, RunRegistry, Tally, new_handle
from services import claude
from tests.test_rules import signal

FIXTURE_ID = "testfixture01"


@pytest.fixture
def client():
    folder = settings.runs_dir / FIXTURE_ID
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "assets").mkdir(parents=True)
    signals = [
        signal("S1", "real", 1, "T2", 3),
        signal("S2", "alive", 1, "T3", 2),
        signal("S3", "trust", -1, "T2", 2, risk="layoffs"),
    ]
    axis = AxisScore(score=0.8, line="Registered since 2009.")
    run = Run(
        id=FIXTURE_ID,
        url="https://vendor.com/",
        status="done",
        company="Vendor",
        title="Vendor",
        steps=[Step(id="capture", label="See the site", state="done", detail="1 page", seconds=1.0)],
        checks=[
            Check(
                id="verify:register",
                step="verify",
                title="Is there a registered company?",
                state="confirmed",
                sources=[Link(url="https://register.example/vendor")],
                outcome="Registered.",
            )
        ],
        findings=[
            Finding(id="F1", kind="logo", label="Acme", observation="Logo of Acme.", bbox_2d=[10, 10, 20, 12], state="confirmed")
        ],
        signals=signals,
        verdict=Verdict(
            url="https://vendor.com/",
            company="Vendor",
            label="SOLID",
            confidence=0.8,
            real=axis,
            alive=axis,
            trust=axis,
            summary="Real and independently confirmed; ask about the layoffs before signing.",
            score=score(signals),
            next_steps=["Ask about the layoffs."],
            highlights=[Highlight(phrase="independently confirmed", tone="good")],
            reasons=[
                Reason(
                    signal_id="S1",
                    text="Registered since 2009.",
                    direction=1,
                    axis="real",
                    tier="T2",
                    importance="high",
                    sources=[Source(url="https://register.example/vendor", quote="Registered 2009", kind="search")],
                )
            ],
        ),
    )
    (folder / "run.json").write_text(run.model_dump_json())
    app = create_app()
    app.testing = True
    yield app.test_client()
    shutil.rmtree(folder, ignore_errors=True)


def test_start_rejects_bad_urls(client):
    response = client.post("/api/runs", json={"url": "not a url"})
    assert response.status_code == 400
    assert "website" in response.get_json()["error"]


def test_unknown_run_is_404(client):
    assert client.get("/api/runs/doesnotexist").status_code == 404


def test_finished_run_restores_everything(client):
    response = client.get(f"/api/runs/{FIXTURE_ID}")
    assert response.status_code == 200
    data = response.get_json()
    assert data["verdict"]["label"] == "SOLID"
    assert data["verdict"]["score"]["decision"] in {"buy", "buy_with_care", "dont_buy"}
    assert data["verdict"]["next_steps"] and data["verdict"]["highlights"]
    assert data["steps"] and data["checks"] and data["findings"]
    assert response.headers["Access-Control-Allow-Origin"] == settings.frontend_origin


def test_event_stream_replays_and_ends(client):
    response = client.get(f"/api/runs/{FIXTURE_ID}/events")
    body = b"".join(response.response).decode()
    order = [line.split(": ", 1)[1] for line in body.splitlines() if line.startswith("event: ")]
    assert order[0] == "run.started"
    assert order[-1] == "run.finished"
    assert {"step", "check", "pin", "signal", "verdict"} <= set(order)


def test_report_pdf_downloads(client):
    response = client.get(f"/api/runs/{FIXTURE_ID}/report.pdf")
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF")
    assert "vendor-vendor-report.pdf" in response.headers["Content-Disposition"]


def test_cancel_refuses_unknown_and_finished_runs(client):
    assert client.post("/api/runs/doesnotexist/cancel").status_code == 404
    assert client.post(f"/api/runs/{FIXTURE_ID}/cancel").status_code == 409


def test_cancel_stops_the_pipeline_and_stays_cancelled(monkeypatch):
    handle = new_handle("https://vendor.com/")
    started, reached = threading.Event(), []

    def slow_capture(ctx):
        started.set()
        assert ctx.handle.cancelled.wait(5)
        ctx.status("Still working")

    monkeypatch.setattr(pipeline, "capture_page", slow_capture)
    monkeypatch.setattr(pipeline, "read_site", lambda *args: reached.append("read"))
    worker = threading.Thread(target=pipeline.run_pipeline, args=(handle,))
    worker.start()
    try:
        assert started.wait(5)
        assert handle.cancel()
        assert not handle.cancel()
        worker.join(5)
        assert not worker.is_alive()
        assert not reached
        assert handle.run.status == "cancelled"
        assert handle.events[-1][0] == "run.cancelled"
        stored = RunRegistry().get(handle.run.id)
        assert stored.run.status == "cancelled"
        assert stored.events[-1][0] == "run.cancelled"
    finally:
        shutil.rmtree(handle.folder, ignore_errors=True)


def test_cancel_interrupts_a_model_call(monkeypatch):
    cancelled = threading.Event()

    async def endless_query(**kwargs):
        await asyncio.sleep(30)
        yield None

    monkeypatch.setattr(claude, "query", endless_query)
    service = claude.ClaudeService(Tally(), Budget(60, 0), cancelled)
    threading.Timer(0.2, cancelled.set).start()
    started = time.monotonic()
    with pytest.raises(Cancelled):
        service.structured("read", Run, "system", "content")
    assert time.monotonic() - started < 5


def test_report_waits_for_finished_runs(client):
    folder = settings.runs_dir / FIXTURE_ID
    run = Run.model_validate_json((folder / "run.json").read_text())
    (folder / "run.json").write_text(run.model_copy(update={"status": "running"}).model_dump_json())
    assert client.get(f"/api/runs/{FIXTURE_ID}/report.pdf").status_code == 409
