import logging
import re

from pydantic import BaseModel, Field

from agent.context import Context
from models import Signal, Verdict
from services.claude import ModelUnavailable, prompt, text_block

logger = logging.getLogger("taste")

FIGURE = re.compile(r"\d+(?:[.,]\d+)*")
NOTHING_LEFT = "Not enough checked evidence for this lens."


class Fix(BaseModel):
    id: str
    problem: str = Field(description="What the sentence claims that the evidence does not show")
    corrected: str = Field(description="The sentence saying only what the evidence shows, or empty if nothing can be saved")


class Audit(BaseModel):
    fixes: list[Fix] = Field(default_factory=list)


def figures(text: str) -> set[str]:
    plain = (re.sub(r"[.,]", "", match) for match in FIGURE.findall(text))
    return {number for number in plain if len(number) >= 2}


def sentences(verdict: Verdict) -> dict[str, str]:
    items = {"summary": verdict.summary, "reasoning": verdict.reasoning}
    items |= {f"reason:{reason.signal_id}": reason.text for reason in verdict.reasons}
    items |= {f"lens:{item.lens}": item.line for item in verdict.lenses}
    items |= {f"action:{item.lens}": item.action for item in verdict.lenses}
    items |= {f"next:{position}": step for position, step in enumerate(verdict.next_steps)}
    return {key: text for key, text in items.items() if text}


def known_figures(text: str) -> set[str]:
    found = figures(text)
    return found | {str(int(year) + 1) for year in found if len(year) == 4 and year.startswith("20")}


def source_text(ctx: Context, signal: Signal) -> str:
    parts = [signal.statement]
    for source in signal.sources:
        parts += [source.url, source.title, source.quote, ctx.store.get(source.url)]
    return "\n".join(parts)


def excerpt(text: str, quote: str) -> str:
    position = text.find(quote[:40]) if quote else -1
    start = max(0, position - 300)
    return " ".join(text[start : start + 900].split())


def evidence(ctx: Context, verdict: Verdict, signals: list[Signal]) -> str:
    cited = {reason.signal_id for reason in verdict.reasons}
    cited |= {identifier for item in verdict.lenses for identifier in item.signal_ids}
    blocks = [
        f"searched, nothing found | {check.title}"
        for check in ctx.handle.run.checks
        if check.step == "verify" and check.state in ("unverified", "clear")
    ]
    blocks += [
        f"checked directly, passed | {check.title} {check.outcome}"
        for check in ctx.handle.run.checks
        if check.step == "comply" and check.state == "confirmed"
    ]
    for signal in sorted(signals, key=lambda item: item.id not in cited):
        block = f"{signal.id} | {signal.status} | {signal.statement}"
        for source in signal.sources[:1]:
            block += f"\n  source: {source.url}\n  quote: {source.quote}"
            if signal.id in cited:
                block += f"\n  page text: {excerpt(ctx.store.get(source.url), source.quote)}"
        blocks.append(block)
    return "\n".join(blocks)[:60000]


def apply_fixes(verdict: Verdict, fixes: dict[str, str]) -> Verdict:
    reasons = [
        reason.model_copy(update={"text": text})
        for reason in verdict.reasons
        if (text := fixes.get(f"reason:{reason.signal_id}", reason.text))
    ]
    lenses = [
        item.model_copy(
            update={
                "line": fixes.get(f"lens:{item.lens}", item.line) or NOTHING_LEFT,
                "action": fixes.get(f"action:{item.lens}", item.action),
            }
        )
        for item in verdict.lenses
    ]
    next_steps = [text for position, step in enumerate(verdict.next_steps) if (text := fixes.get(f"next:{position}", step))]
    return verdict.model_copy(
        update={
            "summary": fixes.get("summary") or verdict.summary,
            "reasoning": fixes.get("reasoning") or verdict.reasoning,
            "reasons": reasons,
            "lenses": lenses,
            "next_steps": next_steps,
        }
    )


def ground_figures(ctx: Context, verdict: Verdict, signals: list[Signal]) -> tuple[Verdict, list[str]]:
    texts = {signal.id: source_text(ctx, signal) for signal in signals}
    notes: list[str] = []
    reasons = []
    for reason in verdict.reasons:
        missing = figures(reason.text) - known_figures(texts.get(reason.signal_id, ""))
        statement = next((signal.statement for signal in signals if signal.id == reason.signal_id), "")
        if missing and statement:
            notes.append(f"reason:{reason.signal_id}: figure {', '.join(sorted(missing))} not in its source")
            reason = reason.model_copy(update={"text": statement})
        reasons.append(reason)
    verdict = verdict.model_copy(update={"reasons": reasons})
    known = known_figures("\n".join(texts.values()))
    for key, text in sentences(verdict).items():
        missing = figures(text) - known
        if missing and not key.startswith("reason:"):
            notes.append(f"{key}: figure {', '.join(sorted(missing))} not found in any source")
    return verdict, notes


def fact_check(ctx: Context, verdict: Verdict, signals: list[Signal]) -> Verdict:
    ctx.status("Fact-checking every sentence against the evidence")
    listed = sentences(verdict)
    numbered = "\n".join(f"{key} | {text}" for key, text in listed.items())
    notes: list[str] = []
    checked = False
    try:
        output = ctx.claude.structured(
            "audit",
            Audit,
            prompt("audit"),
            [text_block(f"<evidence>\n{evidence(ctx, verdict, signals)}\n</evidence>\n\n<sentences>\n{numbered}\n</sentences>")],
        )
        found = [fix for fix in output.fixes if fix.id in listed]
        verdict = apply_fixes(verdict, {fix.id: fix.corrected.strip() for fix in found})
        notes = [f"{fix.id}: {fix.problem}" for fix in found]
        checked = True
    except ModelUnavailable as error:
        logger.warning("Fact check did not run for %s: %s", ctx.url, error)
    verdict, loose = ground_figures(ctx, verdict, signals)
    written = " ".join(sentences(verdict).values()).lower()
    highlights = [item for item in verdict.highlights if item.phrase.lower() in written]
    return verdict.model_copy(update={"highlights": highlights, "fact_checked": checked, "corrections": notes + loose})
