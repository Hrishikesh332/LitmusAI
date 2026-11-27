import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Literal
from urllib.parse import unquote_plus, urlparse

from pydantic import BaseModel, Field

from agent.context import NOT_EVIDENCE, Context, host_of, quote_found
from agent.investigate import investigate
from agent.recipes import TIER_OF, SourceType, Task, build_tasks
from agent.score import LENS_OF_RISK
from models import AxisName, Check, Claim, CompanyProfile, Finding, Lens, Link, Signal, Source
from services.claude import ModelUnavailable, prompt, text_block

logger = logging.getLogger("taste")

SKIPPED = "Not checked: the time limit or the model got in the way."

OBSERVED_WEIGHT = {"hidden_text": 3, "ai_generated_ui": 2}

OBSERVED_AXIS: dict[str, AxisName] = {"hidden_text": "trust", "copyright": "alive", "broken_ui": "alive"}

OBSERVED_LENS: dict[str, Lens] = {
    "hidden_text": "security",
    "copyright": "product",
    "broken_ui": "technology",
    "template_tell": "technology",
    "ai_generated_ui": "technology",
    "product_shot": "product",
}

STATED: dict[str, tuple[AxisName, Lens, int]] = {
    "lifecycle": ("alive", "product", 3),
    "platform": ("alive", "technology", 2),
    "pricing": ("trust", "business", 1),
    "data_handling": ("trust", "security", 2),
}


class Judgement(BaseModel):
    source: int
    same_company: bool
    stance: Literal["supports", "undermines", "irrelevant"]
    statement: str
    quote: str
    source_type: SourceType
    strength: int = Field(ge=1, le=3)
    good_for_buyer: bool
    risk_kind: Literal["breach", "security", "legal", "insolvency", "layoffs", "acquisition", "end_of_life", "other", "none"] = (
        "none"
    )


class Assessment(BaseModel):
    judgements: list[Judgement] = Field(default_factory=list)


def same_record(url: str) -> str:
    parsed = urlparse(unquote_plus(url).lower().replace("\u00b7", "."))
    host = parsed.netloc.removeprefix("www.").split(".")
    return f"{host[-2] if len(host) > 1 else host[0]}{parsed.path.rstrip('/')}"


def check_state(task: Task, found: list[Signal]) -> str:
    if task.risk:
        return "flagged" if found else "clear"
    if any(signal.status == "contradicted" for signal in found):
        return "contradicted"
    if any(signal.status == "confirmed" for signal in found):
        return "confirmed"
    return "unverified"


def search_task(ctx: Context, task: Task) -> tuple[list[dict[str, Any]], list[str]]:
    tried: list[str] = []
    for step in task.ladder:
        tried.append(step.query)
        params = dict(step.params)
        max_results = params.pop("max_results", 5)
        results = ctx.tavily.search(step.query, priority=task.priority, depth=step.depth, max_results=max_results, **params)
        kept: list[dict[str, Any]] = []
        seen: set[str] = set()
        for result in results:
            url = result.get("url", "")
            record = same_record(url)
            if (
                result.get("score", 0) < 0.3
                or record in seen
                or host_of(url).endswith(NOT_EVIDENCE)
                or (not task.allow_vendor and ctx.owned_by_vendor(url))
                or not (result.get("raw_content") or result.get("content"))
            ):
                continue
            seen.add(record)
            kept.append(result)
        if kept:
            for result in kept[:3]:
                ctx.store.put(result["url"], result.get("raw_content") or result.get("content"))
            return kept[:3], tried
    return [], tried


def assess(ctx: Context, profile: CompanyProfile, task: Task, results: list[dict[str, Any]]) -> list[Signal]:
    blocks = "\n\n".join(
        f"[{index}] {result.get('title', '')}\nURL: {result['url']}\nPublished: {result.get('published_date') or 'unknown'}\n"
        f"<source_text>\n{(result.get('raw_content') or result.get('content') or '')[:5000]}\n</source_text>"
        for index, result in enumerate(results)
    )
    company = f"{profile.name} (legal name: {profile.legal_name or 'unknown'}, website: {ctx.domain}, city: {profile.city or 'unknown'})"
    output = ctx.claude.structured(
        "verify",
        Assessment,
        prompt("verify"),
        [text_block(f"Company under review: {company}\n\nQuestion: {task.question}\n\n<sources>\n{blocks}\n</sources>")],
    )
    signals = []
    for judgement in output.judgements:
        if judgement.stance == "irrelevant" or not judgement.same_company or not 0 <= judgement.source < len(results):
            continue
        result = results[judgement.source]
        if not quote_found(judgement.quote, ctx.store.get(result["url"])):
            continue
        if task.risk:
            direction, status = -1, "confirmed"
        elif task.claim or task.finding:
            direction = 1 if judgement.stance == "supports" else -1
            status = "confirmed" if judgement.stance == "supports" else "contradicted"
        else:
            direction = 1 if judgement.good_for_buyer else -1
            status = "confirmed" if judgement.stance == "supports" else "contradicted"
        tier = "T0" if ctx.owned_by_vendor(result["url"]) else TIER_OF[judgement.source_type]
        ending = judgement.risk_kind == "end_of_life" and judgement.stance == "supports" and not judgement.good_for_buyer
        if ending:
            direction, status = -1, "confirmed"
        signals.append(
            Signal(
                id=ctx.next_id("S"),
                statement=judgement.statement,
                axis=task.axis,
                direction=direction,
                tier=tier,
                weight=judgement.strength,
                status=status,
                sources=[
                    Source(
                        url=result["url"],
                        title=result.get("title", ""),
                        favicon=result.get("favicon"),
                        quote=judgement.quote,
                        kind="search",
                    )
                ],
                finding_id=task.finding.id if task.finding else None,
                claim_id=task.claim.id if task.claim else None,
                risk="end_of_life"
                if ending
                else judgement.risk_kind
                if task.risk and judgement.risk_kind not in ("none", "end_of_life")
                else None,
                lens=task.lens or (LENS_OF_RISK[judgement.risk_kind] if judgement.risk_kind != "none" else None),
            )
        )
    return signals


def unverified(ctx: Context, task: Task, page_url: str) -> Signal | None:
    if task.risk or task.key in ("alive", "mentions", "hiring"):
        return None
    if task.claim:
        source = Source(url=task.claim.source_url, quote=task.claim.quote, kind="page")
        statement = f"Vendor claims '{task.claim.text}', but no independent source confirms it"
    elif task.finding:
        source = Source(url=page_url, quote="", kind="page")
        statement = f"Homepage shows '{task.finding.label}', but no independent source confirms it"
    elif task.key == "register":
        source = Source(url=page_url, quote="", kind="page")
        statement = "No company register entry was found for this vendor"
    elif task.key == "compliance":
        source = Source(url=page_url, quote="", kind="page")
        statement = "No independent security certification, audit or trust portal was found for this vendor"
    else:
        return None
    return Signal(
        id=ctx.next_id("S"),
        statement=statement,
        axis=task.axis,
        direction=-1,
        tier="T0",
        weight=2 if task.key in ("register",) or task.key.startswith("customer") else 1,
        status="unverified",
        sources=[source],
        finding_id=task.finding.id if task.finding else None,
        claim_id=task.claim.id if task.claim else None,
        lens=task.lens,
    )


def observed(
    ctx: Context, page_url: str, findings: list[Finding], concerns: dict[str, bool], element_text: dict[str, str]
) -> list[Signal]:
    signals = []
    for finding in findings:
        if finding.kind in ("logo", "badge", "stat", "testimonial"):
            continue
        concern = concerns.get(finding.id, False)
        quote = element_text.get(finding.element_id or "", "")
        if finding.kind == "hidden_text":
            quote = finding.label
        signals.append(
            Signal(
                id=ctx.next_id("S"),
                statement=finding.observation,
                axis=OBSERVED_AXIS.get(finding.kind, "real"),
                direction=-1 if concern else 1,
                tier="T0",
                weight=OBSERVED_WEIGHT.get(finding.kind, 1) if concern else 1,
                status="observed",
                sources=[Source(url=page_url, quote=quote if quote_found(quote, ctx.store.get(page_url)) else "", kind="page")],
                finding_id=finding.id,
                lens=OBSERVED_LENS.get(finding.kind, "product"),
            )
        )
    return signals


def stated(ctx: Context, claims: list[Claim]) -> list[Signal]:
    signals = []
    for claim in claims:
        if claim.type not in STATED:
            continue
        axis, lens, concern_weight = STATED[claim.type]
        ending = claim.type == "lifecycle" and claim.ending
        worrying = claim.concern or ending
        signals.append(
            Signal(
                id=ctx.next_id("S"),
                statement=f"The vendor's own site says: {claim.text}",
                axis=axis,
                direction=-1 if worrying else 1,
                tier="T0",
                weight=concern_weight if worrying else 1,
                status="observed",
                sources=[Source(url=claim.source_url, quote=claim.quote, kind="page")],
                claim_id=claim.id,
                lens=lens,
                risk="end_of_life" if ending else None,
            )
        )
    return sorted(signals, key=lambda signal: signal.risk != "end_of_life")[:8]


def verify(
    ctx: Context,
    profile: CompanyProfile,
    claims: list[Claim],
    findings: list[Finding],
    concerns: dict[str, bool],
    page_url: str,
    element_text: dict[str, str],
) -> list[Signal]:
    signals = observed(ctx, page_url, findings, concerns, element_text) + stated(ctx, claims)
    for signal in signals:
        ctx.handle.emit("signal", signal)
    tasks = build_tasks(ctx, profile, claims, findings)
    ctx.status(f"Checking {len(tasks)} things against independent sources")

    def run(task: Task) -> list[Signal]:
        check_id = f"verify:{task.key}"

        def skipped(queries: list[str]) -> list[Signal]:
            ctx.report(
                Check(
                    id=check_id,
                    step="verify",
                    title=task.title,
                    axis=task.axis,
                    lens=task.lens,
                    state="done",
                    queries=queries,
                    outcome=SKIPPED,
                )
            )
            return []

        if ctx.budget.left("verify") <= 0:
            return skipped([])
        ctx.report(
            Check(
                id=check_id,
                step="verify",
                title=task.title,
                axis=task.axis,
                lens=task.lens,
                state="searching",
                queries=[task.ladder[0].query],
            )
        )
        results, tried = search_task(ctx, task)
        links = [Link(url=result["url"], title=result.get("title", ""), favicon=result.get("favicon")) for result in results]
        ctx.report(
            Check(
                id=check_id,
                step="verify",
                title=task.title,
                axis=task.axis,
                lens=task.lens,
                state="reading",
                queries=tried,
                sources=links,
            )
        )
        try:
            found = assess(ctx, profile, task, results) if results else []
        except ModelUnavailable as error:
            logger.warning("Skipped check %s for %s: %s", task.key, ctx.url, error)
            return skipped(tried)
        ctx.report(
            Check(
                id=check_id,
                step="verify",
                title=task.title,
                axis=task.axis,
                lens=task.lens,
                state=check_state(task, found),
                queries=tried,
                sources=links,
                outcome=found[0].statement if found else "No independent source answered this.",
            )
        )
        if not found:
            fallback = unverified(ctx, task, page_url)
            found = [fallback] if fallback else []
        for signal in found:
            ctx.handle.emit("signal", signal)
        return found

    with ThreadPoolExecutor(max_workers=6) as pool:
        for found in pool.map(run, tasks):
            signals.extend(found)
    try:
        extra = investigate(ctx, profile, signals)
    except ModelUnavailable as error:
        logger.warning("Skipped the investigator for %s: %s", ctx.url, error)
        extra = []
    for signal in extra:
        ctx.handle.emit("signal", signal)
    return signals + extra
