from datetime import UTC, datetime

from agent.context import Context
from models import (
    AxisName,
    Check,
    CheckState,
    Lens,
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


QUESTIONS: list[tuple[str, str, Lens]] = [
    ("TLS certificate", "Is the TLS certificate valid and current?", "security"),
    ("Privacy policy", "Is there a privacy policy?", "security"),
    ("Legal notice", "Does the site name who is legally responsible?", "security"),
    ("Cookie consent", "Does it ask before tracking visitors?", "security"),
    ("Mixed content", "Does every resource load over HTTPS?", "security"),
    ("SPF record", "Does it publish an SPF record for its email?", "security"),
    ("RDAP", "When was the domain registered?", "business"),
    ("Site availability", "Is the live site still up?", "product"),
    ("Wayback", "How long has the site been online?", "business"),
    ("Certificate history", "How long have its certificates been issued?", "business"),
    ("Certificate", "Which hosts does the company run?", "product"),
    ("Have I Been Pwned", "Any known data breaches?", "security"),
    ("NVD", "Any critical vulnerabilities?", "security"),
    ("GitHub", "Is code still being shipped?", "product"),
    ("App Store", "Is the mobile app maintained?", "product"),
    ("DNS", "Is company email protected?", "security"),
    ("security.txt", "Is there a security contact?", "security"),
    ("Security headers", "Does the site use modern security headers?", "security"),
    ("HTTPS", "Is the site served securely?", "security"),
    ("Link check", "Do the site's links work?", "technology"),
    ("Freshness", "When was the last blog or release post?", "product"),
    ("Stack", "What is the site built with?", "technology"),
    ("End of life", "Does it run on end-of-life software?", "technology"),
    ("Rendering", "Can the content be read without JavaScript?", "technology"),
    ("Login page", "Is there a real login behind the site?", "product"),
    ("API probe", "Does a live API answer?", "product"),
    ("Status page", "Is there a public status page?", "product"),
    ("OpenAPI", "Is the API documented?", "product"),
    ("package", "Are SDKs published and updated?", "product"),
    ("Docs map", "How deep is the help center?", "product"),
    ("Product tour", "Can you see the product?", "product"),
    ("Sign-up", "Can you sign up yourself?", "product"),
]


def question_for(title: str) -> str:
    return next((question for marker, question, _ in QUESTIONS if marker.lower() in title.lower()), title)


def lens_for(title: str, axis: AxisName) -> Lens:
    found = next((lens for marker, _, lens in QUESTIONS if marker.lower() in title.lower()), None)
    return found or ("security" if axis == "trust" else "product")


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
        lens: Lens | None = None,
    ) -> None:
        self.ctx.store.put(url, record)
        lens = lens or lens_for(title, axis)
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
            lens=lens,
            coverage=state == "clear",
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
                lens=lens,
                sources=[Link(url=url, title=title)],
                outcome=statement,
            )
        )
