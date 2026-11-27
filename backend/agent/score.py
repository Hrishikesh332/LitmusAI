import math

from models import AxisName, Decision, Label, Score, ScoreLine, Signal

TIER_FACTOR = {"T0": (0.5, 1.0), "T1": (1.0, 1.0), "T2": (1.5, 1.5), "T3": (2.0, 2.0)}
STATUS_FACTOR = {"confirmed": 1.0, "observed": 1.0, "contradicted": 1.5, "unverified": 0.5}
AXIS_WEIGHT: dict[AxisName, float] = {"real": 0.40, "alive": 0.25, "trust": 0.35}
AXIS_SCALE = 8.0
BUY_FROM = 70
CARE_FROM = 45
DECISION_OF_LABEL: dict[Label, Decision] = {"SOLID": "buy", "CAUTION": "buy_with_care", "HOLLOW": "dont_buy"}
LABEL_OF_DECISION: dict[Decision, Label] = {decision: label for label, decision in DECISION_OF_LABEL.items()}
LEVEL: dict[Label, int] = {"SOLID": 2, "CAUTION": 1, "HOLLOW": 0}
SERIOUS_RISKS = {"breach", "legal", "insolvency"}


def points(signal: Signal) -> float:
    positive, negative = TIER_FACTOR[signal.tier]
    factor = positive if signal.direction > 0 else negative
    return round(signal.direction * factor * signal.weight * STATUS_FACTOR[signal.status], 2)


def axis_score(total: float) -> int:
    return round(50 + 50 * math.tanh(total / AXIS_SCALE))


def decision_for(overall: int) -> Decision:
    if overall >= BUY_FROM:
        return "buy"
    if overall >= CARE_FROM:
        return "buy_with_care"
    return "dont_buy"


def deal_breakers(signals: list[Signal], axes: dict[AxisName, int]) -> list[tuple[int, str]]:
    caps: list[tuple[int, str]] = []
    if axes["alive"] < 20:
        caps.append((30, "The product looks discontinued or the company insolvent: capped at 30"))
    if any(s.sources and s.sources[0].title == "Site availability" for s in signals):
        caps.append((40, "The live site did not load during the check: capped at 40"))
    if any(
        s.axis == "trust" and s.tier == "T0" and s.weight == 3 and s.direction < 0 and s.status == "observed" for s in signals
    ):
        caps.append((40, "Hidden text on the site tries to steer AI agents: capped at 40"))
    if any(s.axis == "real" and s.tier == "T1" and s.weight == 3 and s.direction < 0 for s in signals):
        caps.append((55, "The domain is less than a year old: capped at 55"))
    if any(s.status == "contradicted" and s.tier in ("T2", "T3") and s.weight >= 2 for s in signals):
        caps.append((60, "A claim on the site is contradicted by an independent source: capped at 60"))
    if any(s.risk in SERIOUS_RISKS and s.direction < 0 and s.status == "confirmed" and s.weight >= 2 for s in signals):
        caps.append((65, "A serious risk is on record (breach, lawsuit, fine or insolvency): capped at 65"))
    return caps


def score(signals: list[Signal]) -> Score:
    totals: dict[AxisName, float] = {"real": 0.0, "alive": 0.0, "trust": 0.0}
    lines: list[ScoreLine] = []
    for signal in signals:
        value = points(signal)
        totals[signal.axis] += value
        lines.append(ScoreLine(axis=signal.axis, points=value, signal_id=signal.id, text=signal.statement, tier=signal.tier))
    axes = {axis: axis_score(total) for axis, total in totals.items()}
    weighted = round(sum(axes[axis] * weight for axis, weight in AXIS_WEIGHT.items()))
    caps = deal_breakers(signals, axes)
    overall = min([weighted] + [limit for limit, _ in caps])
    return Score(
        overall=overall,
        real=axes["real"],
        alive=axes["alive"],
        trust=axes["trust"],
        decision=decision_for(overall),
        caps=[text for limit, text in caps if limit < weighted],
        lines=sorted(lines, key=lambda line: abs(line.points), reverse=True)[:14],
    )


def reconcile(judged: Label, rubric: Score) -> Label:
    suggested = LABEL_OF_DECISION[rubric.decision]
    if abs(LEVEL[judged] - LEVEL[suggested]) == 2:
        return "CAUTION"
    return judged
