import threading
import time
from dataclasses import asdict, dataclass, field
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from cache import cache
from config import settings
from runs import Tally

TRANSIENT = {0, 429, 502, 503, 504}


@dataclass
class Fetched:
    url: str
    final_url: str
    status: int
    content_type: str
    text: str
    headers: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400

    @property
    def is_json(self) -> bool:
        return "json" in self.content_type


class SiteClient:
    def __init__(self, tally: Tally) -> None:
        self.tally = tally
        self.lock = threading.Lock()
        self.next_slot: dict[str, float] = {}
        self.robots: dict[str, RobotFileParser | None] = {}
        self.throttled: set[str] = set()
        self.http = httpx.Client(
            timeout=15,
            follow_redirects=True,
            headers={"User-Agent": settings.user_agent, "Accept-Language": "en,de;q=0.8"},
        )

    def within_cap(self) -> bool:
        return self.tally.value("vendor_requests") < settings.vendor_request_cap

    def may_visit(self, url: str) -> bool:
        return self.within_cap() and urlparse(url).netloc not in self.throttled

    def count_visit(self) -> None:
        self.tally.add("vendor_requests")

    def wait_turn(self, host: str) -> None:
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next_slot.get(host, now))
            self.next_slot[host] = slot + settings.vendor_min_interval
        if slot > now:
            time.sleep(slot - now)

    def allowed(self, url: str) -> bool:
        parsed = urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        if host not in self.robots:
            self.robots[host] = self.load_robots(host)
        parser = self.robots[host]
        return parser.can_fetch(settings.user_agent, url) if parser else True

    def load_robots(self, host: str) -> RobotFileParser | None:
        cached = cache.get("robots", host)
        if cached is None:
            if not self.within_cap():
                return None
            self.wait_turn(urlparse(host).netloc)
            self.count_visit()
            try:
                response = self.http.get(f"{host}/robots.txt")
                cached = {"status": response.status_code, "text": response.text[:200000]}
            except httpx.HTTPError:
                cached = {"status": 0, "text": ""}
            if cached["status"] == 429:
                self.throttled.add(urlparse(host).netloc)
            if cached["status"] not in TRANSIENT:
                cache.put("robots", host, cached)
        if cached["status"] != 200:
            return None
        parser = RobotFileParser()
        parser.parse(cached["text"].splitlines())
        return parser

    def fetch(self, url: str, method: str = "GET") -> Fetched | None:
        key = {"url": url, "method": method}
        cached = cache.get("fetch", key)
        if cached is not None:
            return Fetched(**cached)
        host = urlparse(url).netloc
        if not self.may_visit(url) or not self.allowed(url) or host in self.throttled:
            return None
        self.wait_turn(host)
        self.count_visit()
        try:
            response = self.http.request(method, url)
            result = Fetched(
                url=url,
                final_url=str(response.url),
                status=response.status_code,
                content_type=response.headers.get("content-type", ""),
                text=response.text[:300000] if method == "GET" else "",
                headers={key.lower(): value for key, value in response.headers.items()},
            )
        except httpx.HTTPError:
            result = Fetched(url=url, final_url=url, status=0, content_type="", text="")
        if result.status == 429:
            self.throttled.add(host)
        if result.status not in TRANSIENT:
            cache.put("fetch", key, asdict(result))
        return result

    def check_links(self, urls: list[str]) -> list[Fetched]:
        checked: list[Fetched] = []
        for url in urls[: settings.link_check_cap]:
            result = self.fetch(url, "HEAD")
            if result and result.status in (403, 405, 501):
                result = self.fetch(url, "GET")
            if result:
                checked.append(result)
        return checked
