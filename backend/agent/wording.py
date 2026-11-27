import re

from models import AxisScore, Verdict

RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(pattern, re.IGNORECASE), replacement)
    for pattern, replacement in [
        (r"\bbuying into\b", "adopting"),
        (r"\bbuy it\b", "rely on it"),
        (r"\bbuyer's\b", "customer's"),
        (r"\bbuyers'", "customers'"),
        (r"\bbuyers\b", "customers"),
        (r"\bbuyer\b", "customer"),
        (r"\bbuying\b", "adopting"),
        (r"\bbuys\b", "gets"),
        (r"\bbought\b", "adopted"),
        (r"\bbuy\b(?!-(?:in|out|back))", "adopt"),
        (r"\ba purchase\b", "adopting it"),
        (r"\bpurchasing\b", "adopting"),
        (r"\bpurchased\b", "adopted"),
        (r"\bpurchases\b", "orders"),
        (r"\bpurchase\b", "adoption"),
        (r"\bprocurement\b", "vendor onboarding"),
    ]
]


def matched_case(found: str, replacement: str) -> str:
    return replacement[:1].upper() + replacement[1:] if found[:1].isupper() else replacement


def plain(text: str) -> str:
    for pattern, replacement in RULES:
        text = pattern.sub(lambda match, value=replacement: matched_case(match.group(0), value), text)
    return text


def plain_axis(axis: AxisScore) -> AxisScore:
    return axis.model_copy(update={"line": plain(axis.line)})


def plain_verdict(verdict: Verdict) -> Verdict:
    summary = plain(verdict.summary)
    reasoning = plain(verdict.reasoning)
    reasons = [reason.model_copy(update={"text": plain(reason.text)}) for reason in verdict.reasons]
    lenses = [item.model_copy(update={"line": plain(item.line), "action": plain(item.action)}) for item in verdict.lenses]
    next_steps = [plain(step) for step in verdict.next_steps]
    written = " ".join([summary, reasoning, *next_steps, *(r.text for r in reasons), *(i.line for i in lenses)]).lower()
    highlights = [
        item.model_copy(update={"phrase": plain(item.phrase)})
        for item in verdict.highlights
        if plain(item.phrase).lower() in written
    ]
    return verdict.model_copy(
        update={
            "summary": summary,
            "reasoning": reasoning,
            "real": plain_axis(verdict.real),
            "alive": plain_axis(verdict.alive),
            "trust": plain_axis(verdict.trust),
            "reasons": reasons,
            "lenses": lenses,
            "next_steps": next_steps,
            "highlights": highlights,
            "prosecution": plain(verdict.prosecution),
            "defense": plain(verdict.defense),
        }
    )
