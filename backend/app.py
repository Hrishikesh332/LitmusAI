import csv
import io
import json
import logging
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import click
from flask import (
    Flask,
    Response,
    abort,
    jsonify,
    request,
    send_file,
    send_from_directory,
)
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from agent.judge import LENS_NAMES
from agent.pipeline import run_pipeline
from agent.verify import SKIPPED
from config import settings
from models import Flag, Reason, Run
from report import build_report, report_name
from runs import RunHandle, RunRegistry, is_final, new_handle
from services.preview import link_preview

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

LENS_COLUMNS = {
    "product": "product_check",
    "reputation": "reputation",
    "security": "security",
    "technology": "technology",
    "business": "business",
}
SHEET_COLUMNS = [
    "id",
    "url",
    "product",
    "vendor",
    "overall",
    "green_flags",
    "yellow_flags",
    "red_flags",
    "reasoning",
    *LENS_COLUMNS.values(),
]
SHEET_WIDTHS = {"id": 6, "url": 36, "product": 30, "vendor": 30, "overall": 10, "reasoning": 70}
SHEET_FILLS = {"Green": "C6EFCE", "Yellow": "FFEB9C", "Red": "FFC7CE"}


def normalize_url(raw: str) -> str | None:
    value = (raw or "").strip()
    if not value:
        return None
    if not value.startswith(("http://", "https://")):
        value = f"https://{value}"
    parsed = urlparse(value)
    if not parsed.netloc or "." not in parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc.lower()}{parsed.path or '/'}"


def flag_lines(reasons: list[Reason], flag: Flag) -> list[str]:
    lines = []
    for reason in reasons:
        if reason.flag != flag:
            continue
        tag = f"[{LENS_NAMES[reason.lens]}] " if reason.lens else ""
        lines.append(f"{tag}{reason.text} ({reason.sources[0].url})" if reason.sources else f"{tag}{reason.text}")
    return lines


def lens_cell(run: Run, lens: str) -> str:
    verdict = run.verdict
    item = next((entry for entry in verdict.lenses if entry.lens == lens), None) if verdict else None
    if item is None:
        return ""
    return f"{item.flag.title()} ({item.score}/100): {item.line}\nAction: {item.action}"


def verdict_record(run: Run) -> dict[str, Any]:
    verdict = run.verdict
    if verdict is None:
        return {"url": run.url, "verdict": None, "error": run.error, "run_id": run.id}
    return {
        "url": run.url,
        "company": verdict.company,
        "product": verdict.product or verdict.company,
        "vendor": verdict.vendor or verdict.company,
        "overall": settings.colors[verdict.label],
        "verdict": settings.labels[verdict.label],
        "confidence": verdict.confidence,
        "summary": verdict.summary,
        "reasoning": verdict.reasoning,
        "provisional": verdict.provisional,
        "fact_checked": verdict.fact_checked,
        "corrections": verdict.corrections,
        "green_flags": flag_lines(verdict.reasons, "green"),
        "yellow_flags": flag_lines(verdict.reasons, "yellow"),
        "red_flags": flag_lines(verdict.reasons, "red"),
        "real": verdict.real.model_dump(),
        "alive": verdict.alive.model_dump(),
        "trust": verdict.trust.model_dump(),
        "lenses": [item.model_dump() for item in verdict.lenses],
        "evidence_image": run.evidence_image,
        "reasons": [
            {
                "text": reason.text,
                "screenshot_crop": reason.crop,
                "direction": reason.direction,
                "flag": reason.flag,
                "axis": reason.axis,
                "lens": reason.lens,
                "evidence": [
                    {"url": source.url, "quote": source.quote, "archived_url": source.archived_url} for source in reason.sources
                ],
            }
            for reason in verdict.reasons
        ],
        "run_id": run.id,
    }


def sheet_row(case_id: str, run: Run) -> dict[str, str]:
    record = verdict_record(run)
    if run.verdict is None:
        blank = {column: "" for column in SHEET_COLUMNS}
        why = f"the check did not finish ({run.error})" if run.error else "this case is still being checked"
        note = f"Provisional: {why}. Nothing here is verified."
        return {**blank, "id": case_id, "url": run.url, "overall": settings.colors["CAUTION"], "reasoning": note}
    return {
        "id": case_id,
        "url": run.url,
        "product": record["product"],
        "vendor": record["vendor"],
        "overall": record["overall"],
        **{key: "\n".join(record[key]) or "None identified." for key in ("green_flags", "yellow_flags", "red_flags")},
        "reasoning": " ".join(part for part in (run.verdict.summary, run.verdict.reasoning) if part),
        **{column: lens_cell(run, lens) for lens, column in LENS_COLUMNS.items()},
    }


def write_sheet(path: Path, rows: list[dict[str, str]]) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "verdicts"
    sheet.append(SHEET_COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    overall = SHEET_COLUMNS.index("overall")
    for row in rows:
        sheet.append([row[column] for column in SHEET_COLUMNS])
        cells = sheet[sheet.max_row]
        for cell in cells:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        fill = SHEET_FILLS.get(row["overall"])
        if fill:
            cells[overall].fill = PatternFill("solid", fgColor=fill)
    for index, column in enumerate(SHEET_COLUMNS):
        sheet.column_dimensions[get_column_letter(index + 1)].width = SHEET_WIDTHS.get(column, 55)
    sheet.freeze_panes = "A2"
    content = io.BytesIO()
    book.save(content)
    replace_file(path, content.getvalue())
    table = io.StringIO(newline="")
    writer = csv.DictWriter(table, fieldnames=SHEET_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    replace_file(path.with_suffix(".csv"), table.getvalue().encode())


def replace_file(path: Path, content: bytes) -> None:
    draft = path.with_name(f".{path.name}.tmp")
    draft.write_bytes(content)
    draft.replace(path)


def write_outputs(out_file: Path, runs: list[tuple[str, Run]]) -> None:
    records = [{"id": identifier, **verdict_record(run)} for identifier, run in runs]
    replace_file(out_file, json.dumps(records, indent=2).encode())
    write_sheet(out_file.with_suffix(".xlsx"), [sheet_row(identifier, run) for identifier, run in runs])


def finished_runs(out_file: Path) -> dict[tuple[str, str], Run]:
    if not out_file.exists():
        return {}
    kept = {}
    for record in json.loads(out_file.read_text()):
        stored = settings.runs_dir / str(record.get("run_id")) / "run.json"
        if stored.exists():
            run = Run.model_validate_json(stored.read_text())
            if is_final(run):
                kept[(str(record.get("id")), run.url)] = run
    return kept


def read_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        values = list(load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True))
        header = [str(cell or "").strip().lower() for cell in values[0]] if values else []
        return [dict(zip(header, row, strict=False)) for row in values[1:] if any(cell not in (None, "") for cell in row)]
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return [{(key or "").strip().lower(): value for key, value in row.items()} for row in csv.DictReader(handle)]
    if suffix == ".json":
        return [{str(key).lower(): value for key, value in row.items()} for row in json.loads(path.read_text())]
    return [{"url": line.strip()} for line in path.read_text().splitlines() if line.strip() and not line.startswith("#")]


def case_id(value: Any, position: int) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip() if value not in (None, "") else str(position)


def read_cases(path: Path) -> list[tuple[str, str, dict[str, Any]]]:
    cases = []
    for position, row in enumerate(read_rows(path), start=1):
        url = normalize_url(str(row.get("url") or row.get("website") or ""))
        if url:
            cases.append((case_id(row.get("id"), position), url, row))
    return cases


def timed_handle(url: str, limit: float) -> RunHandle:
    handle = new_handle(url)
    handle.time_limit = limit
    return handle


def run_batch(handles: list[RunHandle], workers: int, after_each: Callable[[], None] | None = None) -> list[Run]:
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(run_pipeline, handle): handle for handle in handles}
        for future in as_completed(futures):
            run = futures[future].run
            label = run.verdict.label if run.verdict else "FAILED"
            skipped = sum(check.outcome == SKIPPED for check in run.checks)
            notes = f"{run.ledger.seconds:.0f}s, {run.ledger.tavily_credits:.0f} credits"
            notes += f", {skipped} checks skipped" if skipped else ""
            if run.verdict and is_final(run):
                checked = run.verdict.fact_checked
                notes += f", {len(run.verdict.corrections)} sentences corrected" if checked else ", fact check skipped"
            notes += "" if is_final(run) else ", PROVISIONAL"
            click.echo(f"{label:8} {run.url}  ({notes})")
            if after_each:
                after_each()
    return [handle.run for handle in handles]


def findings(run: Run) -> set[str]:
    reasons = run.verdict.reasons if run.verdict else []
    return {f"{reason.flag} | {reason.lens} | {reason.sources[0].url}" for reason in reasons if reason.sources}


def consistency(runs: list[Run]) -> dict[str, Any]:
    needed = len(runs) // 2 + 1
    labels = [settings.colors[run.verdict.label] if is_final(run) else "Unfinished" for run in runs]
    common, count = Counter(labels).most_common(1)[0]
    seen = Counter(key for run in runs for key in findings(run))
    lenses = {
        lens: [next((item.flag for item in run.verdict.lenses if item.lens == lens), "-") if run.verdict else "-" for run in runs]
        for lens in LENS_COLUMNS
    }
    return {
        "labels": labels,
        "label": common,
        "label_count": count,
        "passed": count >= needed and common != "Unfinished",
        "lenses": lenses,
        "stable": sorted(key for key, times in seen.items() if times >= needed),
        "unstable": sorted(key for key, times in seen.items() if times < needed),
    }


def load_cases(path: Path, only: set[str]) -> list[tuple[str, str, str]]:
    reverse = {value.upper(): key for key, value in [*settings.labels.items(), *settings.colors.items()]}
    cases = []
    for identifier, url, row in read_cases(path):
        expected = str(row.get("label") or row.get("verdict") or row.get("expected") or row.get("overall") or "").strip().upper()
        if expected and (not only or identifier in only):
            cases.append((identifier, url, reverse.get(expected, expected)))
    return cases


def create_app() -> Flask:
    app = Flask(__name__)
    registry = RunRegistry()

    @app.after_request
    def allow_frontend(response: Response) -> Response:
        response.headers["Access-Control-Allow-Origin"] = settings.frontend_origin
        response.headers["Access-Control-Allow-Headers"] = "Content-Type"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
        return response

    @app.post("/api/runs")
    def start_run() -> tuple[Response, int]:
        body = request.get_json(silent=True) or {}
        url = normalize_url(body.get("url", ""))
        if not url:
            return jsonify(error="Please enter a website address, like vendor.com."), 400
        run_id, reused = registry.start(url, run_pipeline, fresh=body.get("fresh") is True)
        return jsonify(run_id=run_id, reused=reused), 200 if reused else 202

    @app.get("/api/runs/<run_id>")
    def get_run(run_id: str) -> Response:
        handle = registry.get(run_id) or abort(404)
        return jsonify(handle.run.model_dump(mode="json"))

    @app.post("/api/runs/<run_id>/cancel")
    def cancel_run(run_id: str) -> Response | tuple[Response, int]:
        handle = registry.get(run_id) or abort(404)
        if not handle.cancel():
            return jsonify(error="This check has already stopped."), 409
        return jsonify(status=handle.run.status)

    @app.get("/api/runs/<run_id>/events")
    def stream_run(run_id: str) -> Response:
        handle = registry.get(run_id) or abort(404)
        return Response(
            handle.stream(),
            mimetype="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/runs/<run_id>/report.pdf")
    def download_report(run_id: str) -> Response | tuple[Response, int]:
        handle = registry.get(run_id) or abort(404)
        if handle.run.status != "done" or handle.run.verdict is None:
            return jsonify(error="The report is ready once the check has finished."), 409
        return send_file(
            io.BytesIO(build_report(handle.run)),
            mimetype="application/pdf",
            as_attachment=True,
            download_name=report_name(handle.run),
        )

    @app.get("/api/preview")
    def get_preview() -> Response | tuple[Response, int]:
        preview = link_preview(request.args.get("url", "").strip())
        if preview is None:
            return jsonify(error="That link can’t be previewed."), 400
        response = jsonify(preview)
        response.headers["Cache-Control"] = "public, max-age=86400"
        return response

    @app.get("/api/runs/<run_id>/assets/<name>")
    def get_asset(run_id: str, name: str) -> Response:
        return send_from_directory(settings.runs_dir / run_id / "assets", name)

    @app.cli.command("analyze")
    @click.argument("urls_file", type=click.Path(exists=True, path_type=Path))
    @click.option("--out", "out_file", default="verdicts.json", type=click.Path(path_type=Path))
    @click.option("--workers", default=4, show_default=True)
    @click.option("--limit", default=settings.case_time_limit, show_default=True, help="Seconds allowed per case")
    @click.option("--fresh", is_flag=True, help="Redo cases that already have a finished verdict in the output file")
    def analyze(urls_file: Path, out_file: Path, workers: int, limit: int, fresh: bool) -> None:
        kept = {} if fresh else finished_runs(out_file)
        handles: list[RunHandle] = []
        runs: list[tuple[str, Run]] = []
        for identifier, url, _ in read_cases(urls_file):
            run = kept.get((identifier, url))
            if run is None:
                handles.append(timed_handle(url, limit))
                run = handles[-1].run
            runs.append((identifier, run))

        def publish() -> None:
            write_outputs(out_file, runs)

        publish()
        if len(handles) < len(runs):
            click.echo(f"Keeping {len(runs) - len(handles)} finished verdicts from {out_file} (use --fresh to redo them)")
        run_batch(handles, workers, publish)
        publish()
        sheet = out_file.with_suffix(".xlsx")
        click.echo(f"Wrote {len(runs)} verdicts to {out_file}, {sheet} and {sheet.with_suffix('.csv')}")
        unfinished = [identifier for identifier, run in runs if not is_final(run)]
        if unfinished:
            click.echo(f"Provisional ids: {', '.join(unfinished)}. Run the same command again to redo only these.")

    @app.cli.command("evaluate")
    @click.argument("labelled_file", type=click.Path(exists=True, path_type=Path))
    @click.option("--workers", default=4, show_default=True)
    @click.option("--only", default="", help="Comma-separated case ids to run, for example 4,20,36")
    def evaluate(labelled_file: Path, workers: int, only: str) -> None:
        cases = load_cases(labelled_file, {item.strip() for item in only.split(",") if item.strip()})
        runs = run_batch([timed_handle(url, settings.case_time_limit) for _, url, _ in cases], workers)
        rows = []
        for (identifier, url, expected), run in zip(cases, runs, strict=True):
            got = run.verdict.label if run.verdict else "FAILED"
            rows.append(
                {
                    "id": identifier,
                    "url": url,
                    "expected": expected,
                    "got": got,
                    "match": got == expected,
                    "record": verdict_record(run),
                }
            )
        matches = sum(row["match"] for row in rows)
        trashed = [row for row in rows if row["expected"] == "SOLID" and row["got"] == "HOLLOW"]
        missed = [row for row in rows if row["expected"] == "HOLLOW" and row["got"] == "SOLID"]
        click.echo(f"\nAgreement: {matches}/{len(rows)}")
        click.echo(f"Solid vendors marked HOLLOW: {len(trashed)}")
        click.echo(f"Hollow vendors marked SOLID: {len(missed)}\n")
        for row in rows:
            if not row["match"]:
                click.echo(f"MISS {row['url']}: expected {row['expected']}, got {row['got']}")
                click.echo(f"     {row['record'].get('summary') or row['record'].get('error')}")
                for reason in row["record"].get("reasons", []):
                    click.echo(f"     {reason.get('flag', '?'):6} {reason['text']}")
        report_dir = settings.data_dir / "eval"
        report_dir.mkdir(parents=True, exist_ok=True)
        report = report_dir / f"report-{datetime.now():%Y%m%d-%H%M%S}.json"
        report.write_text(json.dumps(rows, indent=2, default=str))
        click.echo(f"\nReport: {report}")

    @app.cli.command("stability")
    @click.argument("cases_file", type=click.Path(exists=True, path_type=Path))
    @click.option("--only", default="", help="Comma-separated case ids to run, for example 6,7")
    @click.option("--runs", "repeats", default=3, show_default=True)
    @click.option("--workers", default=3, show_default=True)
    def stability(cases_file: Path, only: str, repeats: int, workers: int) -> None:
        wanted = {item.strip() for item in only.split(",") if item.strip()}
        report = []
        for identifier, url, _ in read_cases(cases_file):
            if wanted and identifier not in wanted:
                continue
            runs = run_batch([timed_handle(url, settings.case_time_limit) for _ in range(repeats)], workers)
            result = consistency(runs)
            report.append({"id": identifier, "url": url, **result, "run_ids": [run.id for run in runs]})
            verdict = "PASS" if result["passed"] else "FAIL"
            click.echo(
                f"\n{verdict} case {identifier}: {' / '.join(result['labels'])} ({result['label_count']} of {repeats} agree)"
            )
            for lens, flags in result["lenses"].items():
                click.echo(f"  {lens:11} {' / '.join(flags)}")
            click.echo(f"  Findings in most runs: {len(result['stable'])}, in fewer: {len(result['unstable'])}")
            for key in result["stable"]:
                click.echo(f"    same   {key}")
            for key in result["unstable"]:
                click.echo(f"    varies {key}")
        folder = settings.data_dir / "eval"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"stability-{datetime.now():%Y%m%d-%H%M%S}.json"
        target.write_text(json.dumps(report, indent=2))
        click.echo(f"\nReport: {target}")

    return app


app = create_app()
