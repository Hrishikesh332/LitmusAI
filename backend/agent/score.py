import math

from models import AxisName, Flag, Label, Lens, RiskKind, Score, ScoreLine, Signal

TIER_FACTOR = {"T0": (0.5, 1.0), "T1": (1.0, 1.0), "T2": (1.5, 1.5), "T3": (2.0, 2.0)}
STATUS_FACTOR = {"confirmed": 1.0, "observed": 1.0, "contradicted": 1.5, "unverified": 0.5}
AXIS_SCALE = 8.0
LENS_SCALE = 6.0
GREEN_FROM = 70
YELLOW_FROM = 45
CLOSE_CALL = 5
FLAG_OF_LABEL: dict[Label, Flag] = {"SOLID": "green", "CAUTION": "yellow", "HOLLOW": "red"}
LABEL_OF_FLAG: dict[Flag, Label] = {flag: label for label, flag in FLAG_OF_LABEL.items()}
LEVEL: dict[Label, int] = {"SOLID": 2, "CAUTION": 1, "HOLLOW": 0}
SERIOUS_RISKS = {"breach", "legal", "insolvency"}
LENSES: list[Lens] = ["product", "reputation", "security", "technology", "business"]
LENS_WEIGHT: dict[Lens, float] = {
    "product": 0.25,
    "security": 0.25,
    "reputation": 0.20,
    "technology": 0.15,
    "business": 0.15,
}
LENS_OF_RISK: dict[RiskKind, Lens] = {
    "breach": "security",
    "security": "security",
    "legal": "security",
    "insolvency": "business",
    "layoffs": "business",
    "acquisition": "business",
    "end_of_life": "product",
    "other": "security",
}
LENS_OF_AXIS: dict[AxisName, Lens] = {"real": "product", "alive": "product", "trust": "security"}
AXIS_OF_LENS: dict[Lens, AxisName] = {
    "product": "real",
    "reputation": "real",
    "security": "trust",
    "technology": "alive",
    "business": "trust",
}


def lens_of(signal: Signal) -> Lens:
    if signal.lens:
        return signal.lens
    if signal.risk:
        return LENS_OF_RISK[signal.risk]
    return LENS_OF_AXIS[signal.axis]


def points(signal: Signal) -> float:
    if signal.coverage:
        return 0.0
    positive, negative = TIER_FACTOR[signal.tier]
    factor = positive if signal.direction > 0 else negative
    return round(signal.direction * factor * signal.weight * STATUS_FACTOR[signal.status], 2)


def axis_score(total: float, scale: float = AXIS_SCALE) -> int:
    return round(50 + 50 * math.tanh(total / scale))


def decision_for(overall: int) -> Flag:
    if overall >= GREEN_FROM:
        return "green"
    if overall >= YELLOW_FROM:
        return "yellow"
    return "red"


def borderline(overall: int) -> bool:
    return any(abs(overall - line) <= CLOSE_CALL for line in (GREEN_FROM, YELLOW_FROM))


def announced_end(signals: list[Signal]) -> bool:
    return any(
        s.risk == "end_of_life" and s.direction < 0 and s.status != "unverified" and (s.tier == "T0" or s.weight >= 2)
        for s in signals
    )


def deal_breakers(signals: list[Signal], axes: dict[AxisName, int]) -> list[tuple[int, str]]:
    caps: list[tuple[int, str]] = []
    if axes["alive"] < 20:
        caps.append((30, "The product looks discontinued or the company insolvent: capped at 30"))
    if announced_end(signals):
        caps.append((40, "The product's end has been announced: capped at 40"))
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
    lens_totals: dict[Lens, float] = dict.fromkeys(LENSES, 0.0)
    lines: list[ScoreLine] = []
    for signal in signals:
        value = points(signal)
        totals[signal.axis] += value
        lens_totals[lens_of(signal)] += value
        lines.append(ScoreLine(axis=signal.axis, points=value, signal_id=signal.id, text=signal.statement, tier=signal.tier))
    axes = {axis: axis_score(total) for axis, total in totals.items()}
    lenses = {lens: axis_score(total, LENS_SCALE) for lens, total in lens_totals.items()}
    weighted = round(sum(lenses[lens] * weight for lens, weight in LENS_WEIGHT.items()))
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
        lenses=lenses,
    )


def reconcile(judged: Label, rubric: Score) -> Label:
    suggested = LABEL_OF_FLAG[rubric.decision]
    if abs(LEVEL[judged] - LEVEL[suggested]) == 2:
        return "CAUTION"
    return judged
