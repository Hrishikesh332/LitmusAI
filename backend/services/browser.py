import contextlib
import json
import re
from functools import cache as memoize
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Browser as Chromium
from playwright.sync_api import BrowserContext, Route, sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Page as BrowserPage
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from cache import cache
from config import settings
from models import Element, HiddenText, Page
from services.site import SiteClient
from services.wayback import ARCHIVE_URL

SCRIPTS = Path(__file__).parent / "scripts"

BROWSER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36 TasteAgent/1.0"
)

REJECT_BUTTONS = re.compile(
    r"^(reject all|reject|decline|deny|refuse|only necessary|necessary only|only essential|"
    r"accept only essential|use necessary cookies only|alle ablehnen|ablehnen|nur notwendige|"
    r"nur essenzielle|tout refuser|refuser)",
    re.IGNORECASE,
)

CONTINUE_WITHOUT = re.compile(
    r"^\s*(continue without (agreeing|accepting)|weiter ohne (zustimmung|einwilligung)|continuer sans accepter)",
    re.IGNORECASE,
)

BOT_WALL = re.compile(
    r"just a moment|attention required|access denied|verify you are human|are you a robot|"
    r"captcha|request blocked|checking your browser|before you continue|bevor sie zu|bevor sie fortfahren|"
    r"sign in to continue|log in to continue|join to view",
    re.IGNORECASE,
)

WALLED_HOSTS = ("youtube.com", "youtu.be", "linkedin.com", "x.com", "twitter.com", "facebook.com", "instagram.com", "tiktok.com")

PLATFORM_MARKERS = {
    "Framer": r"framerusercontent|data-framer",
    "Webflow": r"webflow\.(com|io)|data-wf-page",
    "Wix": r"wixstatic|static\.wixstatic|wix\.com",
    "Squarespace": r"squarespace",
    "WordPress": r"wp-content|wp-includes",
    "HubSpot CMS": r"hs-scripts|hubspot\.net/hub",
    "Lovable": r"lovable\.(app|dev)|gptengineer",
    "Bolt": r"bolt\.new",
    "v0": r"v0\.dev",
    "Bubble": r"bubble\.io|bubbleapps",
    "Carrd": r"carrd\.co",
    "Shopify": r"cdn\.shopify",
    "Notion site": r"super\.so|notion\.site",
}

MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)?")
MARKDOWN_MARKS = re.compile(r"[*_`#>|\[\]]+")


class BotWallError(Exception):
    pass


@memoize
def script(name: str) -> str:
    return (SCRIPTS / f"{name}.js").read_text()


def quote_snippets(quote: str) -> list[str]:
    plain = MARKDOWN_MARKS.sub(" ", MARKDOWN_LINK.sub(r"\1", quote or ""))
    words = [word for word in plain.split() if word]
    candidates = [" ".join(words[:count]) for count in (10, 6) if len(words) >= 3]
    for start in range(0, max(1, len(words) - 3)):
        window = words[start : start + 4]
        if sum(word.isalpha() for word in window) >= 3:
            candidates.append(" ".join(window))
    return [snippet for snippet in dict.fromkeys(candidates) if len(snippet) >= 12][:16]


def settle(page: BrowserPage, patient: bool = False) -> None:
    with contextlib.suppress(PlaywrightTimeout):
        page.wait_for_load_state("networkidle", timeout=25000 if patient else 12000)


def dismiss_cookies(page: BrowserPage) -> str:
    for target in (
        page.get_by_role("button", name=REJECT_BUTTONS).first,
        page.get_by_role("link", name=REJECT_BUTTONS).first,
        page.get_by_text(CONTINUE_WITHOUT).first,
    ):
        try:
            if target.is_visible(timeout=1200):
                label = (target.inner_text(timeout=1000) or "").strip()[:60]
                target.click(timeout=2000)
                page.wait_for_timeout(500)
                return label or "reject"
        except PlaywrightError:
            continue
    return ""


def before_consent(context: BrowserContext, hosts: set[str]) -> dict[str, str]:
    try:
        cookies = sorted({f"{cookie['name']}@{cookie['domain'].lstrip('.')}" for cookie in context.cookies()})
    except PlaywrightError:
        cookies = []
    return {"pre_consent_cookies": json.dumps(cookies[:120]), "pre_consent_hosts": json.dumps(sorted(hosts)[:200])}


def serve_from_archive(page: BrowserPage, url: str) -> None:
    archived = ARCHIVE_URL.match(url)
    if not archived:
        return
    timestamp, original = archived.group(1), archived.group(2)
    dead_host = urlparse(original).netloc.lower().removeprefix("www.")

    def reroute(route: Route) -> None:
        host = urlparse(route.request.url).netloc.lower().removeprefix("www.")
        if host == dead_host or host.endswith(f".{dead_host}"):
            route.continue_(url=f"https://web.archive.org/web/{timestamp}id_/{route.request.url}")
        else:
            route.continue_()

    page.route("**/*", reroute)


class Browser:
    def __init__(self, site: SiteClient) -> None:
        self.site = site

    def capture(self, url: str, assets: Path) -> Page:
        key = {"url": url}
        cached = cache.get("capture", key)
        desktop = cache.get_bytes("capture", key, ".png")
        mobile = cache.get_bytes("capture", key, ".mobile.png")
        if cached is None or desktop is None:
            if not self.site.within_cap():
                raise BotWallError("Vendor request cap reached before capture.")
            cached, desktop, mobile = self.render(url)
            cache.put("capture", key, cached)
            cache.put_bytes("capture", key, ".png", desktop)
            if mobile:
                cache.put_bytes("capture", key, ".mobile.png", mobile)
        (assets / "desktop.png").write_bytes(desktop)
        if mobile:
            (assets / "mobile.png").write_bytes(mobile)
        return Page.model_validate(cached)

    def render(self, url: str) -> tuple[dict, bytes, bytes | None]:
        with sync_playwright() as playwright:
            chromium = playwright.chromium.launch(headless=True)
            try:
                context = chromium.new_context(viewport={"width": 1440, "height": 900}, user_agent=BROWSER_AGENT, locale="en-US")
                page = context.new_page()
                hosts: set[str] = set()
                page.on("request", lambda request: hosts.add(urlparse(request.url).netloc))
                serve_from_archive(page, url)
                self.site.count_visit()
                response = page.goto(url, wait_until="domcontentloaded", timeout=40000)
                settle(page, patient="web.archive.org" in url)
                status = response.status if response else 0
                if status in (401, 403, 429, 503) or BOT_WALL.search(page.title() or ""):
                    raise BotWallError(f"The site blocked automated access (HTTP {status}).")
                consent = {} if "web.archive.org" in url else before_consent(context, hosts)
                choice = dismiss_cookies(page)
                if choice and consent:
                    consent["consent_choice"] = choice
                page.evaluate(script("scroll"), settings.page_height_cap)
                page.evaluate(script("unfix"))
                page.wait_for_timeout(300)
                data = page.evaluate(script("dom"))
                html = page.content()
                height = int(min(data["pageHeight"], settings.page_height_cap))
                width = int(data["pageWidth"])
                desktop = page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": width, "height": height}, type="png")
                final_url = page.url
                context.close()
                mobile = self.render_mobile(chromium, url)
            except PlaywrightTimeout as error:
                raise BotWallError(f"The site did not finish loading: {error}") from error
            except PlaywrightError as error:
                raise BotWallError(f"The browser could not open the site: {error}") from error
            finally:
                chromium.close()
        page_data = Page(
            url=url,
            final_url=final_url,
            title=data["title"],
            width=width,
            height=height,
            screenshot="desktop.png",
            mobile_screenshot="mobile.png" if mobile else "",
            elements=[Element.model_validate(item) for item in data["elements"] if item["box"][1] < height],
            links=data["links"],
            meta={**data["meta"], **consent, **({} if data.get("styled", True) else {"unstyled": "1"})},
            platform_hints=[name for name, pattern in PLATFORM_MARKERS.items() if re.search(pattern, html, re.IGNORECASE)],
            hidden_texts=[HiddenText.model_validate(item) for item in data["hidden"]],
            footer_text=data["footer"],
            text=data["text"],
        )
        return page_data.model_dump(mode="json"), desktop, mobile

    def render_mobile(self, chromium: Chromium, url: str) -> bytes | None:
        if not self.site.within_cap():
            return None
        try:
            context = chromium.new_context(
                viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, user_agent=BROWSER_AGENT
            )
            page = context.new_page()
            self.site.count_visit()
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            settle(page)
            dismiss_cookies(page)
            shot = page.screenshot(type="png")
            context.close()
            return shot
        except PlaywrightError:
            return None

    def shoot(self, url: str, quote: str, vendor_owned: bool) -> tuple[bytes, list[float] | None]:
        key = {"url": url, "quote": quote}
        cached = cache.get_bytes("view", key, ".jpg")
        if cached is not None:
            return cached, (cache.get("view", key) or {}).get("rect")
        host = urlparse(url).netloc.lower().removeprefix("www.")
        if url.lower().split("?")[0].endswith((".pdf", ".json", ".xml")) or host.endswith(WALLED_HOSTS):
            return b"", None
        if vendor_owned:
            if not self.site.may_visit(url):
                return b"", None
            self.site.count_visit()
        shot, rect = self.screenshot_quote(url, quote)
        if shot:
            cache.put("view", key, {"rect": rect})
            cache.put_bytes("view", key, ".jpg", shot)
        return shot, rect

    def screenshot_quote(self, url: str, quote: str) -> tuple[bytes, list[float] | None]:
        try:
            with sync_playwright() as playwright:
                chromium = playwright.chromium.launch(headless=True)
                try:
                    page = chromium.new_context(viewport={"width": 1280, "height": 820}, user_agent=BROWSER_AGENT).new_page()
                    response = page.goto(url, wait_until="domcontentloaded", timeout=25000)
                    settle(page, patient="web.archive.org" in url)
                    status = response.status if response else 0
                    if status >= 400 or BOT_WALL.search(page.title() or ""):
                        return b"", None
                    dismiss_cookies(page)
                    rect = None
                    for snippet in quote_snippets(quote):
                        rect = page.evaluate(script("quote"), snippet)
                        if rect:
                            break
                    page.wait_for_timeout(300)
                    return page.screenshot(type="jpeg", quality=82), rect
                finally:
                    chromium.close()
        except PlaywrightError:
            return b"", None
