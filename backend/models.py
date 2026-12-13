from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

AxisName = Literal["real", "alive", "trust"]
Lens = Literal["product", "reputation", "security", "technology", "business"]
Tier = Literal["T0", "T1", "T2", "T3"]
Status = Literal["confirmed", "contradicted", "unverified", "observed"]
Label = Literal["SOLID", "CAUTION", "HOLLOW"]
PinState = Literal["looking", "confirmed", "flag", "unverified"]
BoxSource = Literal["vision", "claude", "page"]
SourceKind = Literal["page", "record", "archive", "search", "probe"]
RunStatus = Literal["running", "done", "failed", "cancelled"]
Importance = Literal["high", "medium", "low"]
Flag = Literal["green", "yellow", "red"]
RiskKind = Literal["breach", "security", "legal", "insolvency", "layoffs", "acquisition", "end_of_life", "other"]
StepState = Literal["waiting", "running", "done", "failed"]
CheckState = Literal["searching", "reading", "done", "confirmed", "contradicted", "unverified", "flagged", "clear"]

ClaimType = Literal[
    "customer",
    "founding_year",
    "legal_entity",
    "address",
    "team_member",
    "customer_count",
    "employee_count",
    "certification",
    "integration",
    "feature",
    "funding",
    "award_or_partner",
    "testimonial",
    "lifecycle",
    "platform",
    "pricing",
    "data_handling",
]

FindingKind = Literal[
    "copyright",
    "logo",
    "badge",
    "testimonial",
    "stat",
    "product_shot",
    "template_tell",
    "hidden_text",
    "broken_ui",
    "ai_generated_ui",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


class Element(BaseModel):
    id: str
    tag: str
    text: str = ""
    href: str | None = None
    src: str | None = None
    alt: str | None = None
    box: list[float]
    zone: str = "body"


class HiddenText(BaseModel):
    element_id: str
    reason: str
    text: str


class Page(BaseModel):
    url: str
    final_url: str
    title: str = ""
    width: int = 1440
    height: int = 0
    screenshot: str = ""
    mobile_screenshot: str = ""
    elements: list[Element] = Field(default_factory=list)
    links: list[str] = Field(default_factory=list)
    meta: dict[str, str] = Field(default_factory=dict)
    platform_hints: list[str] = Field(default_factory=list)
    hidden_texts: list[HiddenText] = Field(default_factory=list)
    footer_text: str = ""
    text: str = ""
    via_archive: bool = False


class CompanyProfile(BaseModel):
    name: str
    legal_name: str = ""
    domain: str = ""
    city: str = ""
    country: str = ""
    language: str = "en"
    github_org: str = ""


class Document(BaseModel):
    url: str
    page_type: str = "other"
    title: str = ""
    text: str = ""
    published_date: str | None = None
    images: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    id: str
    kind: FindingKind
    label: str
    observation: str
    bbox_2d: list[float]
    element_id: str | None = None
    crop: str | None = None
    focus: str | None = None
    state: PinState = "looking"
    box_by: BoxSource | None = None


class Claim(BaseModel):
    id: str
    type: ClaimType
    text: str
    quote: str
    source_url: str
    concern: bool = False
    ending: bool = False


class Source(BaseModel):
    url: str
    title: str = ""
    favicon: str | None = None
    quote: str = ""
    archived_url: str | None = None
    kind: SourceKind = "page"
    fetched_at: datetime = Field(default_factory=utc_now)

    # Search APIs send "title": null for some results; a missing title must not end a run.
    @field_validator("title", "quote", mode="before")
    @classmethod
    def blank_if_none(cls, value: str | None) -> str:
        return value or ""


class Signal(BaseModel):
    id: str
    statement: str
    axis: AxisName
    direction: Literal[1, -1]
    tier: Tier
    weight: int = Field(ge=1, le=3)
    status: Status
    sources: list[Source] = Field(default_factory=list)
    finding_id: str | None = None
    claim_id: str | None = None
    risk: RiskKind | None = None
    lens: Lens | None = None
    coverage: bool = False


class AxisScore(BaseModel):
    score: float
    line: str


class Reason(BaseModel):
    signal_id: str
    text: str
    direction: Literal[1, -1]
    axis: AxisName
    tier: Tier
    lens: Lens | None = None
    sources: list[Source] = Field(default_factory=list)
    finding_id: str | None = None
    crop: str | None = None
    focus: str | None = None
    evidence_shot: str | None = None
    importance: Importance = "medium"
    flag: Flag | None = None

    @model_validator(mode="after")
    def default_flag(self) -> "Reason":
        if self.flag is None:
            self.flag = "green" if self.direction > 0 else "yellow"
        return self


class LensVerdict(BaseModel):
    lens: Lens
    flag: Flag
    score: int = Field(ge=0, le=100)
    line: str
    action: str = ""
    signal_ids: list[str] = Field(default_factory=list)


class Highlight(BaseModel):
    phrase: str
    tone: Literal["danger", "warning", "good"]


class ScoreLine(BaseModel):
    axis: AxisName
    points: float
    signal_id: str
    text: str
    tier: Tier


class Score(BaseModel):
    overall: int
    real: int
    alive: int
    trust: int
    decision: Flag
    caps: list[str] = Field(default_factory=list)
    lines: list[ScoreLine] = Field(default_factory=list)
    lenses: dict[str, int] = Field(default_factory=dict)


class Verdict(BaseModel):
    url: str
    company: str
    product: str = ""
    vendor: str = ""
    label: Label
    confidence: float
    real: AxisScore
    alive: AxisScore
    trust: AxisScore
    summary: str
    reasoning: str = ""
    score: Score | None = None
    lenses: list[LensVerdict] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)
    highlights: list[Highlight] = Field(default_factory=list)
    reasons: list[Reason] = Field(default_factory=list)
    prosecution: str = ""
    defense: str = ""
    votes: list[Label] = Field(default_factory=list)
    provisional: bool = False
    fact_checked: bool = False
    corrections: list[str] = Field(default_factory=list)


class Link(BaseModel):
    url: str
    title: str = ""
    favicon: str | None = None

    @field_validator("title", mode="before")
    @classmethod
    def blank_if_none(cls, value: str | None) -> str:
        return value or ""


class Step(BaseModel):
    id: str
    label: str
    state: StepState = "waiting"
    detail: str = ""
    seconds: float = 0


class Check(BaseModel):
    id: str
    step: str
    title: str
    state: CheckState
    axis: AxisName | None = None
    lens: Lens | None = None
    queries: list[str] = Field(default_factory=list)
    sources: list[Link] = Field(default_factory=list)
    outcome: str = ""


class Ledger(BaseModel):
    tavily_credits: float = 0
    vendor_requests: int = 0
    model_calls: int = 0
    seconds: float = 0


class Run(BaseModel):
    id: str
    url: str
    status: RunStatus = "running"
    company: str = ""
    title: str = ""
    screenshot: str | None = None
    mobile_screenshot: str | None = None
    page_width: int = 0
    page_height: int = 0
    first_impression: str = ""
    evidence_image: str | None = None
    steps: list[Step] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    signals: list[Signal] = Field(default_factory=list)
    verdict: Verdict | None = None
    ledger: Ledger = Field(default_factory=Ledger)
    error: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
