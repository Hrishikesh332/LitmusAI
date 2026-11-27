from datetime import UTC, datetime

from agent.context import Context
from models import (
    AxisName,
    Check,
    CheckState,
    Link,
    RiskKind,
    Signal,
    Source,
    SourceKind,
    Tier,
)


def parse_moment(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        if text.isdigit() and len(text) >= 8:
            return datetime.strptime(text[:8], "%Y%m%d").replace(tzinfo=UTC)
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    except ValueError:
        return None


def years_since(moment: datetime) -> float:
    return (datetime.now(UTC) - moment).days / 365.25


QUESTIONS = [
    ("RDAP", "When was the domain registered?"),
    ("Site availability", "Is the live site still up?"),
    ("Wayback", "How long has the site been online?"),
    ("Certificate history", "How long have its certificates been issued?"),
    ("Certificate", "Which hosts does the company run?"),
    ("Have I Been Pwned", "Any known data breaches?"),
    ("NVD", "Any critical vulnerabilities?"),
    ("GitHub", "Is code still being shipped?"),
    ("App Store", "Is the mobile app maintained?"),
    ("DNS", "Is company email protected?"),
    ("security.txt", "Is there a security contact?"),
    ("Link check", "Do the site's links work?"),
    ("Freshness", "When was the last blog or release post?"),
    ("Login page", "Is there a real login behind the site?"),
    ("API probe", "Does a live API answer?"),
    ("Status page", "Is there a public status page?"),
    ("OpenAPI", "Is the API documented?"),
    ("package", "Are SDKs published and updated?"),
    ("Docs map", "How deep is the help center?"),
    ("Product tour", "Can you see the product?"),
    ("Sign-up", "Can you sign up yourself?"),
]


def question_for(title: str) -> str:
    return next((question for marker, question in QUESTIONS if marker.lower() in title.lower()), title)


class FactBook:
    def __init__(self, ctx: Context, step: str) -> None:
        self.ctx = ctx
        self.step = step
        self.signals: list[Signal] = []

    def add(
        self,
        statement: str,
        axis: AxisName,
        direction: int,
        tier: Tier,
        weight: int,
        url: str,
        quote: str,
        record: str,
        kind: SourceKind = "record",
        title: str = "",
        risk: RiskKind | None = None,
        state: CheckState | None = None,
    ) -> None:
        self.ctx.store.put(url, record)
        signal = Signal(
            id=self.ctx.next_id("S"),
            statement=statement,
            axis=axis,
            direction=1 if direction > 0 else -1,
            tier=tier,
            weight=max(1, min(3, weight)),
            status="observed" if tier == "T0" else "confirmed",
            sources=[Source(url=url, title=title, quote=quote, kind=kind)],
            risk=risk,
        )
        self.signals.append(signal)
        self.ctx.handle.emit("signal", signal)
        flagged = direction < 0
        self.ctx.report(
            Check(
                id=f"{self.step}:{signal.id}",
                step=self.step,
                title=question_for(title),
                state=state or ("flagged" if flagged else "confirmed"),
                axis=axis,
                sources=[Link(url=url, title=title)],
                outcome=statement,
            )
        )
