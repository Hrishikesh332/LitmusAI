import itertools
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from urllib.parse import urlparse

import tldextract

from config import settings
from models import Check, Step, StepState
from runs import Budget, RunHandle
from services.browser import Browser
from services.claude import ClaudeService
from services.nebius import NebiusService
from services.records import RecordsService
from services.site import SiteClient
from services.tavily import TavilyService
from services.wayback import WaybackService

NOT_EVIDENCE = ("tavily.com",)
MARKUP = re.compile(r"[*_`#>|\[\]()\\]+")
SPACES = re.compile(r"\s+")


def registrable_domain(url: str) -> str:
    parts = tldextract.extract(url)
    return parts.top_domain_under_public_suffix or parts.registered_domain or urlparse(url).netloc


def host_of(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text or "").lower()
    folded = folded.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    folded = folded.replace("–", "-").replace("—", "-")
    return SPACES.sub(" ", MARKUP.sub(" ", folded)).strip()


def quote_found(quote: str, text: str) -> bool:
    needle = normalize(quote)
    haystack = normalize(text)
    if not needle or not haystack:
        return False
    if needle in haystack:
        return True
    match = SequenceMatcher(None, haystack, needle, autojunk=False).find_longest_match(0, len(haystack), 0, len(needle))
    return match.size >= max(12, int(len(needle) * 0.85))


class TextStore:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.texts: dict[str, str] = {}

    def put(self, url: str, text: str | None) -> None:
        if not url or not text:
            return
        with self.lock:
            existing = self.texts.get(url, "")
            self.texts[url] = existing if text in existing else f"{existing}\n{text}".strip()

    def get(self, url: str) -> str:
        with self.lock:
            return self.texts.get(url, "")


@dataclass
class Context:
    handle: RunHandle
    url: str
    domain: str
    site: SiteClient
    browser: Browser
    tavily: TavilyService
    claude: ClaudeService
    nebius: NebiusService
    wayback: WaybackService
    records: RecordsService
    budget: Budget
    store: TextStore = field(default_factory=TextStore)
    counter: itertools.count = field(default_factory=lambda: itertools.count(1))
    counter_lock: threading.Lock = field(default_factory=threading.Lock)
    trail_lock: threading.Lock = field(default_factory=threading.Lock)

    @classmethod
    def create(cls, handle: RunHandle) -> "Context":
        site = SiteClient(handle.tally)
        budget = Budget(handle.time_limit, settings.verdict_reserve)
        return cls(
            handle=handle,
            url=handle.run.url,
            domain=registrable_domain(handle.run.url),
            site=site,
            browser=Browser(site),
            tavily=TavilyService(handle.tally, handle.checkpoint),
            claude=ClaudeService(handle.tally, budget, handle.cancelled),
            nebius=NebiusService(handle.tally, budget, handle.cancelled),
            budget=budget,
            wayback=WaybackService(),
            records=RecordsService(),
        )

    def next_id(self, prefix: str) -> str:
        with self.counter_lock:
            return f"{prefix}{next(self.counter)}"

    def owned_by_vendor(self, url: str) -> bool:
        host = host_of(url)
        return host == self.domain or host.endswith(f".{self.domain}")

    def status(self, text: str) -> None:
        self.handle.checkpoint()
        self.handle.status(text)

    def report(self, check: Check) -> None:
        self.handle.checkpoint()
        with self.trail_lock:
            checks = self.handle.run.checks
            index = next((position for position, item in enumerate(checks) if item.id == check.id), None)
            if index is None:
                checks.append(check)
            else:
                checks[index] = check
        self.handle.emit("check", check)

    def step(self, step_id: str, state: StepState, detail: str = "", seconds: float = 0) -> None:
        self.handle.checkpoint()
        with self.trail_lock:
            steps = self.handle.run.steps
            current = next(item for item in steps if item.id == step_id)
            updated = current.model_copy(update={"state": state, "detail": detail or current.detail, "seconds": seconds})
            steps[steps.index(current)] = updated
        self.handle.emit("step", updated)

    def plan_steps(self, steps: list[tuple[str, str]]) -> None:
        self.handle.run.steps = [Step(id=step_id, label=label) for step_id, label in steps]
        for item in self.handle.run.steps:
            self.handle.emit("step", item)
