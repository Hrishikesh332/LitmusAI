import logging
import time
from collections.abc import Callable
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from agent.audit import fact_check
from agent.comply import comply
from agent.context import Context
from agent.evidence import needs_rejudge, prove, shoot_sources
from agent.facts import gather
from agent.judge import agreement, judge, provisional
from agent.look import LookResult, annotate, look_at, with_focus
from agent.probe import probe
from agent.read import ReadResult, read_site
from agent.stack import StackResult, inspect
from agent.verify import verify
from agent.wording import plain, plain_verdict
from models import Finding, Ledger, Page, Signal, Verdict
from runs import Cancelled, RunHandle
from services.browser import BotWallError
from services.claude import ModelUnavailable, NotSignedIn
from services.tavily import TavilyUnavailable
from services.wayback import playable

logger = logging.getLogger("taste")

MAX_JUDGEMENTS = 2

STEPS = [
    ("capture", "See the site"),
    ("read", "Read the pages"),
    ("look", "Look at the page"),
    ("facts", "Check the records"),
    ("probe", "Test the product"),
    ("stack", "Inspect the technology"),
    ("comply", "Check security and compliance"),
    ("verify", "Verify every claim"),
    ("judge", "Weigh both sides"),
    ("prove", "Prove every reason"),
    ("audit", "Fact-check the wording"),
]

Node = Callable[["State"], "State"]


class State(TypedDict, total=False):
    page: Page
    reading: ReadResult
    seeing: LookResult
    fact_signals: list[Signal]
    probe_signals: list[Signal]
    stack: StackResult
    comply_signals: list[Signal]
    check_signals: list[Signal]
    draft: Verdict
    verdict: Verdict
    excluded: list[str]
    failed: list[str]
    attempts: int


def all_signals(state: State) -> list[Signal]:
    stack = state.get("stack")
    return (
        state.get("fact_signals", [])
        + state.get("probe_signals", [])
        + (stack.signals if stack else [])
        + state.get("comply_signals", [])
        + state.get("check_signals", [])
    )


def capture_page(ctx: Context) -> Page:
    ctx.status("Opening the site")
    try:
        page = ctx.browser.capture(ctx.url, ctx.handle.assets)
    except BotWallError as error:
        ctx.status("The live site would not open, so reading its latest archived copy")
        root = f"https://{ctx.domain}/"
        snapshot = ctx.wayback.available(ctx.url) or ctx.wayback.available(root)
        earlier = [item["url"] for item in reversed(ctx.wayback.yearly(ctx.domain))][:4]
        candidates = [candidate for candidate in dict.fromkeys([snapshot, *earlier]) if candidate][:4]
        archived = None
        for candidate in candidates:
            try:
                archived = ctx.browser.capture(playable(candidate), ctx.handle.assets)
            except BotWallError:
                continue
            if "unstyled" not in archived.meta:
                break
            ctx.status("That archived copy lost its styling, so trying an earlier one")
        if archived is None:
            raise error
        page = archived.model_copy(
            update={"via_archive": True, "final_url": ctx.url, "meta": {**archived.meta, "capture_error": str(error)}}
        )
    run = ctx.handle.run
    run.title = page.title
    run.screenshot = ctx.handle.asset_path(page.screenshot)
    run.mobile_screenshot = ctx.handle.asset_path(page.mobile_screenshot) if page.mobile_screenshot else None
    run.page_width = page.width
    run.page_height = page.height
    hidden = "\n".join(item.text for item in page.hidden_texts)
    ctx.store.put(page.final_url, f"{page.text}\n{page.footer_text}\n{hidden}")
    ctx.handle.emit(
        "page.captured",
        {
            "screenshot": run.screenshot,
            "mobile_screenshot": run.mobile_screenshot,
            "page_width": page.width,
            "page_height": page.height,
            "title": page.title,
        },
    )
    return page


def settle_pins(
    ctx: Context, page: Page, findings: list[Finding], signals: list[Signal], concerns: dict[str, bool]
) -> list[Finding]:
    settled = []
    for finding in findings:
        linked = [signal for signal in signals if signal.finding_id == finding.id]
        if concerns.get(finding.id) or any(s.direction < 0 and s.status != "unverified" for s in linked):
            state = "flag"
        elif any(s.direction > 0 for s in linked):
            state = "confirmed"
        else:
            state = "unverified"
        settled.append(finding.model_copy(update={"state": state}))
    settled = with_focus(ctx, page, settled)
    for finding in settled:
        ctx.handle.emit("pin", finding)
    ctx.handle.run.findings = settled
    return settled


def attach_visuals(verdict: Verdict, signals: list[Signal], findings: list[Finding]) -> Verdict:
    finding_of = {signal.id: signal.finding_id for signal in signals if signal.finding_id}
    by_id = {finding.id: finding for finding in findings}
    reasons = []
    for reason in verdict.reasons:
        finding = by_id.get(finding_of.get(reason.signal_id, ""))
        reasons.append(
            reason.model_copy(
                update={
                    "finding_id": finding.id if finding else None,
                    "crop": finding.crop if finding else None,
                    "focus": finding.focus if finding else None,
                }
            )
        )
    return verdict.model_copy(update={"reasons": reasons})


def tracked(ctx: Context, step_id: str, node: Node, describe: Callable[["State"], str]) -> Node:
    def run(state: "State") -> "State":
        started = time.monotonic()
        ctx.step(step_id, "running")
        try:
            update = node(state)
        except Exception:
            ctx.step(step_id, "failed", seconds=round(time.monotonic() - started, 1))
            raise
        ctx.step(step_id, "done", describe(update), round(time.monotonic() - started, 1))
        return update

    return run


def build_graph(ctx: Context) -> Any:
    def capture_node(state: State) -> State:
        return {"page": capture_page(ctx)}

    def read_node(state: State) -> State:
        return {"reading": read_site(ctx, state["page"])}

    def look_node(state: State) -> State:
        try:
            return {"seeing": look_at(ctx, state["page"])}
        except ModelUnavailable as error:
            logger.warning("Skipped the visual check for %s: %s", ctx.url, error)
            return {"seeing": LookResult(first_impression="", findings=[], concerns={})}

    def facts_node(state: State) -> State:
        reading = state["reading"]
        return {"fact_signals": gather(ctx, state["page"], reading.profile, reading.documents)}

    def probe_node(state: State) -> State:
        reading = state["reading"]
        return {"probe_signals": probe(ctx, state["page"], reading.documents, reading.sections)}

    def stack_node(state: State) -> State:
        reading = state["reading"]
        try:
            return {"stack": inspect(ctx, state["page"], reading.documents, reading.claims)}
        except NotSignedIn:
            raise
        except Exception:
            logger.exception("Technology step failed for %s", ctx.url)
            return {"stack": StackResult()}

    def comply_node(state: State) -> State:
        reading = state["reading"]
        try:
            return {"comply_signals": comply(ctx, state["page"], reading.sections, reading.profile.language)}
        except Cancelled:
            raise
        except Exception:
            logger.exception("Compliance step failed for %s", ctx.url)
            return {"comply_signals": []}

    def verify_node(state: State) -> State:
        page, reading, seeing = state["page"], state["reading"], state["seeing"]
        element_text = {element.id: element.text or element.alt or "" for element in page.elements}
        signals = verify(ctx, reading.profile, reading.claims, seeing.findings, seeing.concerns, page.final_url, element_text)
        settled = settle_pins(ctx, page, seeing.findings, signals, seeing.concerns)
        evidence = annotate(ctx, page, settled)
        if evidence:
            ctx.handle.run.evidence_image = evidence
            ctx.handle.emit("evidence", {"image": evidence})
        return {"check_signals": signals}

    def judge_node(state: State) -> State:
        reading, signals, excluded = state["reading"], all_signals(state), set(state.get("excluded", []))
        try:
            verdict = judge(ctx, reading.profile, state["seeing"].first_impression, state["stack"].summary, signals, excluded)
        except ModelUnavailable as error:
            logger.warning("Falling back to the rubric for %s: %s", ctx.url, error)
            usable = [signal for signal in signals if signal.id not in excluded]
            verdict = provisional(ctx.url, reading.profile, usable, str(error))
        if reading.degraded and not verdict.provisional:
            summary = f"Provisional: the vendor's pages could not be analysed. {verdict.summary}"
            verdict = verdict.model_copy(update={"provisional": True, "summary": summary})
        return {"draft": verdict, "attempts": state.get("attempts", 0) + 1}

    def prove_node(state: State) -> State:
        proven, failed = prove(ctx, state["draft"], all_signals(state))
        proven = attach_visuals(proven, all_signals(state), ctx.handle.run.findings)
        return {"verdict": proven, "failed": failed, "excluded": state.get("excluded", []) + failed}

    def audit_node(state: State) -> State:
        verdict = state["verdict"]
        if not verdict.provisional:
            verdict = fact_check(ctx, verdict, all_signals(state))
        verdict = plain_verdict(verdict)
        if ctx.budget.left("prove") > 30:
            verdict = shoot_sources(ctx, verdict)
        return {"verdict": verdict}

    def route(state: State) -> str:
        again = state["attempts"] < MAX_JUDGEMENTS and not state["draft"].provisional and ctx.budget.left("judge") > 90
        if again and needs_rejudge(state["draft"], state["failed"], state["verdict"]):
            return "judge"
        return "audit"

    def verified(update: State) -> str:
        signals = update["check_signals"]
        confirmed = sum(1 for signal in signals if signal.status == "confirmed")
        checks = sum(1 for check in ctx.handle.run.checks if check.step == "verify")
        return f"{checks} checks, {confirmed} confirmed by others"

    nodes: dict[str, tuple[Node, Callable[[State], str]]] = {
        "capture": (capture_node, lambda u: f"{u['page'].height:,}px page, {len(u['page'].elements)} elements"),
        "read": (read_node, lambda u: f"{len(u['reading'].documents)} pages, {len(u['reading'].claims)} claims"),
        "look": (look_node, lambda u: f"{len(u['seeing'].findings)} things pinned"),
        "facts": (facts_node, lambda u: f"{len(u['fact_signals'])} records"),
        "probe": (probe_node, lambda u: f"{len(u['probe_signals'])} product signals"),
        "stack": (stack_node, lambda u: f"{len(u['stack'].signals)} technology signals"),
        "comply": (
            comply_node,
            lambda u: f"{sum(1 for c in ctx.handle.run.checks if c.step == 'comply')} checks, {len(u['comply_signals'])} gaps",
        ),
        "verify": (verify_node, verified),
        "judge": (
            judge_node,
            lambda u: f"{u['draft'].label.title()} at {u['draft'].confidence:.0%}{agreement(u['draft'])}",
        ),
        "prove": (prove_node, lambda u: f"{len(u['verdict'].reasons)} reasons proven"),
        "audit": (
            audit_node,
            lambda u: f"{len(u['verdict'].corrections)} sentences corrected" if u["verdict"].fact_checked else "Not run",
        ),
    }
    graph = StateGraph(State)
    for step_id, (node, describe) in nodes.items():
        graph.add_node(step_id, tracked(ctx, step_id, node, describe))
    graph.add_edge(START, "capture")
    graph.add_edge("capture", "read")
    graph.add_edge("capture", "look")
    graph.add_edge("read", "facts")
    graph.add_edge("read", "probe")
    graph.add_edge("read", "stack")
    graph.add_edge("read", "comply")
    graph.add_edge(["read", "look"], "verify")
    graph.add_edge(["facts", "probe", "stack", "comply", "verify"], "judge")
    graph.add_edge("judge", "prove")
    graph.add_conditional_edges("prove", route, ["judge", "audit"])
    graph.add_edge("audit", END)
    return graph.compile()


def friendly(error: Exception) -> str:
    if isinstance(error, (BotWallError, ModelUnavailable, NotSignedIn, TavilyUnavailable)):
        return str(error)
    return f"The investigation stopped unexpectedly: {error}"


def run_pipeline(handle: RunHandle) -> None:
    started = time.monotonic()
    ctx = Context.create(handle)
    handle.emit("run.started", {"run_id": handle.run.id, "url": handle.run.url})
    ctx.plan_steps(STEPS)
    try:
        final = build_graph(ctx).invoke({}, {"recursion_limit": 30})
        if not handle.conclude("done"):
            return
        handle.run.signals = [signal.model_copy(update={"statement": plain(signal.statement)}) for signal in all_signals(final)]
        handle.run.verdict = final["verdict"]
        handle.emit("verdict", final["verdict"])
    except Cancelled:
        logger.info("Run %s was cancelled", handle.run.id)
        return
    except Exception as error:
        if not handle.conclude("failed"):
            return
        logger.exception("Run %s failed", handle.run.id)
        handle.run.error = friendly(error)
    handle.run.ledger = Ledger(
        tavily_credits=round(handle.tally.value("tavily_credits"), 1),
        vendor_requests=int(handle.tally.value("vendor_requests")),
        model_calls=int(handle.tally.value("model_calls")),
        seconds=round(time.monotonic() - started, 1),
    )
    handle.save()
    if handle.run.status == "done":
        handle.emit("run.finished", handle.run.ledger)
    else:
        handle.emit("run.failed", {"message": handle.run.error})
