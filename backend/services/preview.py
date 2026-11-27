import contextlib
import ipaddress
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from cache import cache
from config import settings

BYTE_LIMIT = 400_000
HOPS = 4
FIELDS = {
    "og:image": ("image", 0),
    "og:image:url": ("image", 1),
    "og:image:secure_url": ("image", 2),
    "twitter:image": ("image", 3),
    "twitter:image:src": ("image", 4),
    "og:title": ("title", 0),
    "twitter:title": ("title", 1),
    "og:description": ("description", 0),
    "twitter:description": ("description", 1),
    "description": ("description", 2),
    "og:site_name": ("site", 0),
}


class MetaParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.found: dict[str, tuple[str, int]] = {}
        self.title = ""
        self.icon = ""
        self.in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): (value or "").strip() for key, value in attrs}
        if tag == "meta":
            name = (values.get("property") or values.get("name") or "").lower()
            field = FIELDS.get(name)
            content = values.get("content", "")
            if field and content and (field[0] not in self.found or field[1] < self.found[field[0]][1]):
                self.found[field[0]] = (content, field[1])
        elif tag == "link" and "icon" in values.get("rel", "").lower().split() and values.get("href"):
            self.icon = self.icon or values["href"]
        elif tag == "title":
            self.in_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title and len(self.title) < 300:
            self.title += data

    def value(self, field: str) -> str:
        return self.found.get(field, ("", 0))[0]


def is_public(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or None, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return False
    return bool(infos) and all(ipaddress.ip_address(info[4][0]).is_global for info in infos)


def absolute(base: str, link: str) -> str | None:
    if not link:
        return None
    joined = urljoin(base, link)
    return joined if urlparse(joined).scheme in ("http", "https") else None


def read_head(url: str) -> tuple[str, str] | None:
    current = url
    with httpx.Client(timeout=6, headers={"User-Agent": settings.user_agent, "Accept": "text/html"}) as http:
        for _ in range(HOPS):
            if not is_public(current):
                return None
            with http.stream("GET", current) as response:
                if response.is_redirect and response.headers.get("location"):
                    current = urljoin(current, response.headers["location"])
                    continue
                if response.status_code == 429 or response.status_code >= 500:
                    response.raise_for_status()
                if response.status_code >= 400 or "html" not in response.headers.get("content-type", "html"):
                    return None
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) >= BYTE_LIMIT or b"</head>" in body[-2048 - len(chunk) :]:
                        break
                return str(response.url), body.decode(response.encoding or "utf-8", errors="replace")
    return None


def fetch_preview(url: str) -> dict[str, Any] | None:
    try:
        page = read_head(url)
    except httpx.HTTPError:
        return None
    if page is None:
        return {"url": url, "title": "", "description": "", "image": None, "site": "", "icon": None}
    final_url, html = page
    parser = MetaParser()
    with contextlib.suppress(AssertionError):
        parser.feed(html)
    return {
        "url": url,
        "title": (parser.value("title") or " ".join(parser.title.split()))[:200],
        "description": parser.value("description")[:300],
        "image": absolute(final_url, parser.value("image")),
        "site": parser.value("site")[:80],
        "icon": absolute(final_url, parser.icon),
    }


def link_preview(url: str) -> dict[str, Any] | None:
    if not is_public(url):
        return None
    preview, _ = cache.remember("preview", {"url": url}, lambda: fetch_preview(url))
    return preview
