from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, Field

from agent.context import Context, host_of
from agent.score import reconcile, score
from models import (
    AxisScore,
    CompanyProfile,
    Flag,
    Highlight,
    Importance,
    Label,
    Reason,
    Signal,
    Verdict,
)
from services.claude import prompt, text_block


class Argument(BaseModel):
    argument: str


class JudgedReason(BaseModel):
    signal_id: str
    text: str
    direction: Literal[1, -1] = Field(description="1 if this reason counts for trusting the vendor, -1 if it counts against")
    importance: Importance = Field(description="How much this reason should weigh on a buyer's decision")
    flag: Flag = Field(
        description="green for a reassuring signal, yellow for something to check or watch, red for a deal-breaker"
    )


class JudgeOutput(BaseModel):
    company: str
    product: str = Field(description="The exact product the URL is about, with former names in brackets")
    vendor: str = Field(description="The company that sells it, with its parent or owner in brackets when there is one")
    label: Label
    confidence: float = Field(ge=0, le=1)
    real: AxisScore
    alive: AxisScore
    trust: AxisScore
    summary: str
    reasoning: str = Field(description="Two to four sentences on why the verdict lands where it does")
    next_steps: list[str] = Field(default_factory=list)
    reasons: list[JudgedReason] = Field(default_factory=list)
    highlights: list[Highlight] = Field(default_factory=list)


def ledger(signals: list[Signal]) -> str:
    lines = []
    for signal in signals:
        source = signal.sources[0] if signal.sources else None
        where = host_of(source.url) if source else "no source"
        sign = "+" if signal.direction > 0 else "-"
        lines.append(
            f"{signal.id} | {signal.axis} | {sign} | {signal.tier} | w{signal.weight} | {signal.status} | {signal.statement} | {where}"
        )
    return "\n".join(lines)


def tallies(signals: list[Signal]) -> str:
    counts = Counter(
        (signal.axis, "+" if signal.direction > 0 else "-", signal.tier)
        for signal in signals
        if signal.status in ("confirmed", "contradicted", "observed")
    )
    contradicted = sum(1 for signal in signals if signal.status == "contradicted")
    unverified = sum(1 for signal in signals if signal.status == "unverified")
    lines = [f"{axis} {sign} {tier}: {count}" for (axis, sign, tier), count in sorted(counts.items())]
    lines.append(f"contradicted claims: {contradicted}")
    lines.append(f"unverified claims: {unverified}")
    return "\n".join(lines)


def strong_positives(signals: list[Signal]) -> list[Signal]:
    return [s for s in signals if s.direction > 0 and s.status == "confirmed" and s.tier in ("T2", "T3")]


def breaches_of_trust(signals: list[Signal]) -> list[Signal]:
    return [
        s
        for s in signals
        if s.axis == "trust"
        and s.direction < 0
        and s.status == "confirmed"
        and s.tier in ("T2", "T3")
        and s.weight == 3
        and s.risk in ("legal", "other")
    ]


def guard(label: Label, signals: list[Signal]) -> Label:
    positives = strong_positives(signals)
    contradictions = [s for s in signals if s.status == "contradicted"]
    substance_negatives = [s for s in signals if s.direction < 0 and s.axis in ("real", "alive") and s.weight >= 2]
    if label == "SOLID" and not positives:
        return "CAUTION"
    excused = bool(contradictions or breaches_of_trust(signals))
    if label == "HOLLOW" and not excused and (len(positives) >= 3 or not substance_negatives):
        return "CAUTION"
    return label


def settled_flag(flag: Flag, direction: int) -> Flag:
    if direction > 0:
        return "green"
    return "yellow" if flag == "green" else flag


def argue(ctx: Context, role: str, briefing: str) -> Argument:
    return ctx.claude.structured("argue", Argument, prompt(role), [text_block(briefing)])


def judge(
    ctx: Context,
    profile: CompanyProfile,
    first_impression: str,
    signals: list[Signal],
    excluded: set[str],
) -> Verdict:
    usable = [signal for signal in signals if signal.id not in excluded]
    ctx.status("Weighing both sides")
    rubric = score(usable)
    rubric_note = (
        f"Rubric score: {rubric.overall}/100 (real {rubric.real}, alive {rubric.alive}, trust {rubric.trust}); "
        f"rubric alone suggests: {rubric.decision.replace('_', ' ')}."
        + (f" Deal-breakers: {'; '.join(rubric.caps)}." if rubric.caps else "")
    )
    briefing = (
        f"Company: {profile.name} (legal name: {profile.legal_name or 'unknown'}, website: {ctx.domain}, "
        f"city: {profile.city or 'unknown'}, country: {profile.country or 'unknown'})\n\n"
        f"Buyer's first impression of the website:\n{first_impression}\n\n"
        f"Signal counts:\n{tallies(usable)}\n\n{rubric_note}\n\n"
        f"<signals>\n{ledger(usable)}\n</signals>"
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        prosecution = pool.submit(argue, ctx, "prosecutor", briefing)
        defense = pool.submit(argue, ctx, "defender", briefing)
        prosecution_text = prosecution.result().argument
        defense_text = defense.result().argument
    ctx.status("Reaching a verdict")
    output = ctx.claude.structured(
        "judge",
        JudgeOutput,
        prompt("judge"),
        [text_block(f"{briefing}\n\n<prosecution>\n{prosecution_text}\n</prosecution>\n\n<defense>\n{defense_text}\n</defense>")],
    )
    by_id = {signal.id: signal for signal in usable}
    reasons = [
        Reason(
            signal_id=item.signal_id,
            text=item.text,
            direction=item.direction,
            axis=by_id[item.signal_id].axis,
            tier=by_id[item.signal_id].tier,
            sources=by_id[item.signal_id].sources,
            importance=item.importance,
            flag=settled_flag(item.flag, item.direction),
        )
        for item in output.reasons
        if item.signal_id in by_id
    ][:8]
    written = " ".join([output.summary, output.reasoning, *output.next_steps, *(reason.text for reason in reasons)]).lower()
    highlights = [item for item in output.highlights if item.phrase.strip() and item.phrase.lower() in written][:10]
    return Verdict(
        url=ctx.url,
        company=output.company or profile.name,
        product=output.product,
        vendor=output.vendor,
        label=reconcile(guard(output.label, usable), rubric),
        confidence=output.confidence,
        real=output.real,
        alive=output.alive,
        trust=output.trust,
        summary=output.summary,
        reasoning=output.reasoning,
        score=rubric,
        next_steps=output.next_steps[:4],
        highlights=highlights,
        reasons=reasons,
        prosecution=prosecution_text,
        defense=defense_text,
    )
