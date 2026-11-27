from concurrent.futures import ThreadPoolExecutor

from agent.context import NOT_EVIDENCE, Context, host_of, quote_found
from config import settings
from models import Reason, Signal, Source, Verdict
from services.wayback import playable

ARCHIVABLE = {"page", "search"}


def source_holds(ctx: Context, signal: Signal, source: Source) -> bool:
    if host_of(source.url).endswith(NOT_EVIDENCE):
        return False
    if source.kind == "archive":
        return source.url.startswith("https://web.archive.org/web/")
    if source.quote:
        return quote_found(source.quote, ctx.store.get(source.url))
    return source.kind == "page" and signal.finding_id is not None


def archived(ctx: Context, source: Source, save: bool) -> Source:
    if source.kind == "archive":
        return source.model_copy(update={"archived_url": source.url})
    if source.kind not in ARCHIVABLE:
        return source
    snapshot = ctx.wayback.available(source.url) or (ctx.wayback.save(source.url) if save else None)
    return source.model_copy(update={"archived_url": snapshot}) if snapshot else source


def prove(ctx: Context, verdict: Verdict, signals: list[Signal]) -> tuple[Verdict, list[str]]:
    ctx.status("Checking that every reason holds up")
    by_id = {signal.id: signal for signal in signals}
    kept: list[Reason] = []
    failed: list[str] = []
    for reason in verdict.reasons:
        signal = by_id.get(reason.signal_id)
        sources = [source for source in reason.sources if signal and source_holds(ctx, signal, source)]
        if sources:
            kept.append(reason.model_copy(update={"sources": sources}))
        else:
            failed.append(reason.signal_id)

    def attach(position: int, reason: Reason) -> Reason:
        save = position < settings.archive_top_reasons and ctx.budget.left("prove") > 60
        return reason.model_copy(update={"sources": [archived(ctx, source, save) for source in reason.sources[:2]]})

    with ThreadPoolExecutor(max_workers=4) as pool:
        kept = list(pool.map(attach, range(len(kept)), kept))
    return verdict.model_copy(update={"reasons": kept}), failed


def needs_rejudge(original: Verdict, failed: list[str], proven: Verdict) -> bool:
    leading = {reason.signal_id for reason in original.reasons[:2]}
    return bool(failed) and (bool(leading & set(failed)) or len(proven.reasons) < 3)


SHOT_KINDS = {"page", "search", "probe", "archive"}


def shoot_sources(ctx: Context, verdict: Verdict) -> Verdict:
    pending = [
        (position, reason.sources[0])
        for position, reason in enumerate(verdict.reasons)
        if reason.sources and reason.sources[0].kind in SHOT_KINDS and not (reason.focus and reason.sources[0].kind == "page")
    ]
    if not pending:
        return verdict
    ctx.status("Screenshotting the evidence, with each quote boxed")

    def capture(item: tuple[int, Source]) -> tuple[int, str | None]:
        position, source = item
        name = f"shot-{position + 1}.jpg"
        quote = "" if source.kind == "archive" else source.quote
        candidates = [(source.url, ctx.owned_by_vendor(source.url))]
        if source.archived_url and source.archived_url != source.url:
            candidates.append((playable(source.archived_url), False))
        for url, vendor_owned in candidates:
            try:
                if ctx.browser.shoot(url, quote, ctx.handle.assets / name, vendor_owned):
                    return position, ctx.handle.asset_path(name)
            except Exception:
                continue
        return position, None

    with ThreadPoolExecutor(max_workers=3) as pool:
        shots = dict(pool.map(capture, pending))
    reasons = [
        reason.model_copy(update={"evidence_shot": shots.get(position)}) for position, reason in enumerate(verdict.reasons)
    ]
    return verdict.model_copy(update={"reasons": reasons})
