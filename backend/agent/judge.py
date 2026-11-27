from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, Field

from agent.context import Context, host_of
from agent.score import (
    GREEN_FROM,
    LABEL_OF_FLAG,
    LENS_WEIGHT,
    LENSES,
    YELLOW_FROM,
    announced_end,
    borderline,
    lens_of,
    points,
    reconcile,
    score,
)
from models import (
    AxisScore,
    CompanyProfile,
    Flag,
    Highlight,
    Importance,
    Label,
    Lens,
    LensVerdict,
    Reason,
    Score,
    Signal,
    Verdict,
)

LENS_NAMES: dict[Lens, str] = {
    "product": "Product and features",
    "reputation": "Reputation",
    "security": "Security and compliance",
    "technology": "Technology",
    "business": "Business",
}
from services.claude import ModelUnavailable, prompt, text_block

EXTRA_VOTES = 2
REVOTE_FLOOR = 60


class Argument(BaseModel):
    argument: str


class JudgedReason(BaseModel):
    signal_id: str
    text: str
    direction: Literal[1, -1] = Field(description="1 if this reason counts for trusting the vendor, -1 if it counts against")
    importance: Importance = Field(description="How much this reason should weigh on the overall verdict")
    flag: Flag = Field(
        description="green for a reassuring signal, yellow for something to check or watch, red for a deal-breaker"
    )


class LensJudgement(BaseModel):
    lens: Lens
    flag: Flag = Field(
        description="green when this lens is reassuring, yellow when something needs checking, red for a deal-breaker"
    )
    line: str = Field(description="One specific sentence on what the evidence shows for this lens")
    action: str = Field(description="One concrete thing to do about this lens before relying on the vendor")
    signal_ids: list[str] = Field(default_factory=list)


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
    lenses: list[LensJudgement] = Field(
        default_factory=list, description="Exactly one entry for each lens: product, reputation, security, technology, business"
    )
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
            f"{signal.id} | {lens_of(signal)} | {signal.axis} | {sign} | {signal.tier} | w{signal.weight} | {signal.status} | {signal.statement} | {where}"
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
    per_lens = Counter((lens_of(signal), "+" if signal.direction > 0 else "-") for signal in signals)
    lines += [f"lens {lens}: {per_lens[(lens, '+')]} for, {per_lens[(lens, '-')]} against" for lens in LENSES]
    lines.append(f"contradicted claims: {contradicted}")
    lines.append(f"unverified claims: {unverified}")
    return "\n".join(lines)


def strong_positives(signals: list[Signal]) -> list[Signal]:
    return [s for s in signals if s.direction > 0 and s.status == "confirmed" and s.tier in ("T2", "T3") and not s.coverage]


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
    excused = bool(contradictions or breaches_of_trust(signals) or announced_end(signals))
    if label == "HOLLOW" and not excused and (len(positives) >= 3 or not substance_negatives):
        return "CAUTION"
    return label


def settled_flag(flag: Flag, direction: int) -> Flag:
    if direction > 0:
        return "green"
    return "yellow" if flag == "green" else flag


def banded(score: int, flag: Flag) -> int:
    if flag == "green":
        return max(score, GREEN_FROM)
    if flag == "yellow":
        return min(max(score, YELLOW_FROM), GREEN_FROM - 1)
    return min(score, YELLOW_FROM - 1)


def lens_verdicts(output: list[LensJudgement], rubric: Score, signals: list[Signal]) -> list[LensVerdict]:
    known = {signal.id for signal in signals}
    by_lens = {item.lens: item for item in output}
    verdicts = []
    for lens in LENSES:
        item = by_lens.get(lens)
        mine = [signal for signal in signals if lens_of(signal) == lens]
        flag: Flag = item.flag if item else "yellow"
        verdicts.append(
            LensVerdict(
                lens=lens,
                flag=flag,
                score=banded(rubric.lenses.get(lens, 50), flag),
                line=item.line if item else "Too little evidence was gathered for this lens.",
                action=item.action if item else f"Ask the vendor directly about {LENS_NAMES[lens].lower()}.",
                signal_ids=[sid for sid in item.signal_ids if sid in known] if item else [s.id for s in mine[:3]],
            )
        )
    return verdicts


def fallback_flag(signal: Signal) -> Flag:
    if signal.direction > 0:
        return "green"
    return "red" if signal.status == "contradicted" or signal.risk == "end_of_life" else "yellow"


def provisional(url: str, profile: CompanyProfile, signals: list[Signal], why: str) -> Verdict:
    rubric = score(signals)
    ranked = sorted(
        (signal for signal in signals if signal.sources and signal.status != "unverified"),
        key=lambda signal: abs(points(signal)),
        reverse=True,
    )
    lenses = []
    for lens in LENSES:
        mine = [signal for signal in ranked if lens_of(signal) == lens]
        lenses.append(
            LensJudgement(
                lens=lens,
                flag="yellow",
                line=mine[0].statement if mine else "Not checked before the verdict had to be written.",
                action="Check this by hand before relying on it.",
                signal_ids=[signal.id for signal in mine[:3]],
            )
        )

    def axis(value: int) -> AxisScore:
        return AxisScore(score=value / 100, line="From the rubric only; the judge did not run.")

    return Verdict(
        url=url,
        company=profile.name,
        label=guard(LABEL_OF_FLAG[rubric.decision], signals),
        confidence=0.2,
        real=axis(rubric.real),
        alive=axis(rubric.alive),
        trust=axis(rubric.trust),
        summary=(
            f"Provisional: the automated judge did not finish, so this rests on {len(signals)} signals "
            f"and a rubric score of {rubric.overall}/100. Check it by hand."
        ),
        reasoning=why,
        score=rubric,
        lenses=lens_verdicts(lenses, rubric, signals),
        reasons=[
            Reason(
                signal_id=signal.id,
                text=signal.statement,
                direction=signal.direction,
                axis=signal.axis,
                tier=signal.tier,
                lens=lens_of(signal),
                sources=signal.sources,
                flag=fallback_flag(signal),
            )
            for signal in ranked[:6]
        ],
        provisional=True,
    )


def argue(ctx: Context, role: str, briefing: str) -> Argument:
    return ctx.claude.structured("argue", Argument, prompt(role), [text_block(briefing)])


def majority(votes: list[Label]) -> Label:
    top, count = Counter(votes).most_common(1)[0]
    return top if count * 2 > len(votes) else "CAUTION"


def agreement(verdict: Verdict) -> str:
    if len(verdict.votes) < 2:
        return ""
    return f", {verdict.votes.count(verdict.label)} of {len(verdict.votes)} judges agreed"


def revote(ctx: Context, content: list) -> list[JudgeOutput]:
    def one(_: int) -> JudgeOutput | None:
        try:
            return ctx.claude.structured("revote", JudgeOutput, prompt("judge"), content)
        except ModelUnavailable:
            return None

    with ThreadPoolExecutor(max_workers=EXTRA_VOTES) as pool:
        outputs = list(pool.map(one, range(EXTRA_VOTES)))
    return [output for output in outputs if output]


def judge(
    ctx: Context,
    profile: CompanyProfile,
    first_impression: str,
    stack_summary: str,
    signals: list[Signal],
    excluded: set[str],
) -> Verdict:
    usable = [signal for signal in signals if signal.id not in excluded]
    ctx.status("Weighing both sides")
    rubric = score(usable)
    rubric_note = (
        f"Rubric score: {rubric.overall}/100 (real {rubric.real}, alive {rubric.alive}, trust {rubric.trust}); "
        f"rubric alone suggests: {rubric.decision.title()}."
        + (f" Deal-breakers: {'; '.join(rubric.caps)}." if rubric.caps else "")
        + "\nLens scores (weight in the total): "
        + ", ".join(f"{lens} {rubric.lenses.get(lens, 50)} ({LENS_WEIGHT[lens]:.0%})" for lens in LENSES)
    )
    passes = [
        f"- {check.title} {check.outcome}"
        for check in ctx.handle.run.checks
        if check.step == "comply" and check.state == "confirmed"
    ]
    briefing = (
        f"Company: {profile.name} (legal name: {profile.legal_name or 'unknown'}, website: {ctx.domain}, "
        f"city: {profile.city or 'unknown'}, country: {profile.country or 'unknown'})\n\n"
        f"First impression of the website:\n{first_impression}\n\n"
        f"Technology inspection:\n{stack_summary or 'no technology summary'}\n\n"
        f"Security and compliance checks the website passed (direct checks, not ledger signals):\n{chr(10).join(passes) or '- none passed or none ran'}\n\n"
        f"Signal counts:\n{tallies(usable)}\n\n{rubric_note}\n\n"
        f"<signals>\n{ledger(usable)}\n</signals>"
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        prosecution = pool.submit(argue, ctx, "prosecutor", briefing)
        defense = pool.submit(argue, ctx, "defender", briefing)
        prosecution_text = prosecution.result().argument
        defense_text = defense.result().argument
    ctx.status("Reaching a verdict")
    content = [text_block(f"{briefing}\n\n<prosecution>\n{prosecution_text}\n</prosecution>\n\n<defense>\n{defense_text}\n</defense>")]
    outputs = [ctx.claude.structured("judge", JudgeOutput, prompt("judge"), content)]
    if borderline(rubric.overall) and ctx.budget.left("revote") > REVOTE_FLOOR:
        ctx.status(f"A close call at {rubric.overall}/100, so two more judges weigh the same evidence")
        outputs += revote(ctx, content)
    votes = [reconcile(guard(item.label, usable), rubric) for item in outputs]
    label = majority(votes)
    output = next((item for item, vote in zip(outputs, votes) if vote == label), outputs[0])
    share = max(votes.count(label), 1) / len(votes)
    by_id = {signal.id: signal for signal in usable}
    reasons = [
        Reason(
            signal_id=item.signal_id,
            text=item.text,
            direction=item.direction,
            axis=by_id[item.signal_id].axis,
            tier=by_id[item.signal_id].tier,
            lens=lens_of(by_id[item.signal_id]),
            sources=by_id[item.signal_id].sources,
            importance=item.importance,
            flag=settled_flag(item.flag, item.direction),
        )
        for item in output.reasons
        if item.signal_id in by_id
    ][:8]
    written = " ".join(
        [
            output.summary,
            output.reasoning,
            *output.next_steps,
            *(reason.text for reason in reasons),
            *(item.line for item in output.lenses),
        ]
    ).lower()
    highlights = [item for item in output.highlights if item.phrase.strip() and item.phrase.lower() in written][:10]
    return Verdict(
        url=ctx.url,
        company=output.company or profile.name,
        product=output.product,
        vendor=output.vendor,
        label=label,
        confidence=min(output.confidence, share),
        real=output.real,
        alive=output.alive,
        trust=output.trust,
        summary=output.summary,
        reasoning=output.reasoning,
        score=rubric,
        lenses=lens_verdicts(output.lenses, rubric, usable),
        next_steps=output.next_steps[:4],
        highlights=highlights,
        reasons=reasons,
        prosecution=prosecution_text,
        defense=defense_text,
        votes=votes,
    )
