import re
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from agent.context import Context, quote_found
from agent.factbook import FactBook
from models import Claim, Document, Lens, Page, Signal, Source
from services.claude import ModelUnavailable, prompt, text_block

VERSION = r"(\d+\.\d+(?:\.\d+)?)"

LIBRARIES: list[tuple[str, str, re.Pattern[str]]] = [
    ("jQuery", "jquery", re.compile(rf"jquery(?:\.min)?(?:[.-]|@|/|\.js\?ver=|\.min\.js\?ver=){VERSION}", re.I)),
    ("Bootstrap", "bootstrap", re.compile(rf"bootstrap(?:\.min)?(?:[.-]|@|/){VERSION}", re.I)),
    ("AngularJS", "angularjs", re.compile(r"angular(?:js)?(?:\.min)?(?:[.-]|@|/)(1\.\d+(?:\.\d+)?)", re.I)),
]

GENERATORS: list[tuple[str, str, re.Pattern[str]]] = [
    ("WordPress", "wordpress", re.compile(rf"wordpress {VERSION}", re.I)),
    ("Drupal", "drupal", re.compile(r"drupal (\d+)", re.I)),
    ("Joomla", "joomla", re.compile(r"joomla!? ?(\d+(?:\.\d+)?)", re.I)),
    ("TYPO3", "typo3", re.compile(r"typo3 cms (\d+(?:\.\d+)?)", re.I)),
]

SERVERS: list[tuple[str, str, re.Pattern[str]]] = [
    ("PHP", "php", re.compile(rf"php/{VERSION}", re.I)),
    ("Apache", "apache-http-server", re.compile(rf"apache/{VERSION}", re.I)),
    ("nginx", "nginx", re.compile(rf"nginx/{VERSION}", re.I)),
]

LEGACY: list[tuple[str, re.Pattern[str], int]] = [
    ("Adobe Flash content", re.compile(r"\.swf\b|x-shockwave-flash|swfobject", re.I), 2),
    ("Microsoft Silverlight", re.compile(r"x-silverlight", re.I), 2),
    ("Java applets", re.compile(r"<applet\b", re.I), 2),
    ("HTML frames", re.compile(r"<frameset\b|<frame\s", re.I), 1),
    ("ASP.NET Web Forms", re.compile(r"__VIEWSTATE|WebResource\.axd", re.I), 1),
    ("Internet Explorer compatibility mode", re.compile(r"X-UA-Compatible[^>]+IE=(?:EmulateIE)?[5-9]\b", re.I), 1),
    ("an HTML 4 or XHTML 1 doctype", re.compile(r"<!DOCTYPE html PUBLIC \"-//W3C//DTD (?:HTML 4|XHTML 1)", re.I), 1),
    ("Microsoft FrontPage", re.compile(r"Microsoft FrontPage", re.I), 1),
    ("font tags", re.compile(r"(?:<font\b[^>]*>.*?){6}", re.I | re.S), 1),
]

MODERN: list[tuple[str, re.Pattern[str]]] = [
    ("Next.js", re.compile(r"/_next/|__NEXT_DATA__")),
    ("Nuxt", re.compile(r"/_nuxt/|__NUXT__")),
    ("Gatsby", re.compile(r"___gatsby")),
    ("Angular", re.compile(r"ng-version=\"\d+")),
    ("Astro", re.compile(r"astro-island|/_astro/")),
    ("SvelteKit", re.compile(r"__sveltekit|/_app/immutable/")),
    ("Remix", re.compile(r"__remixContext")),
    ("Docusaurus", re.compile(r"docusaurus", re.I)),
]

SECURITY_HEADERS = {
    "strict-transport-security": "HSTS",
    "content-security-policy": "Content-Security-Policy",
    "x-content-type-options": "X-Content-Type-Options",
    "x-frame-options": "X-Frame-Options",
    "referrer-policy": "Referrer-Policy",
}

IIS = re.compile(r"microsoft-iis/(\d+)\.(\d+)", re.I)
GENERATOR = re.compile(r"<meta[^>]+name=[\"']generator[\"'][^>]+content=[\"']([^\"']+)", re.I)
TAGS = re.compile(r"<script\b.*?</script>|<style\b.*?</style>|<[^>]+>", re.I | re.S)
TECH_WORDS = re.compile(
    r"windows|macos|mac os|linux|android|\bios\b|\barm\b|arm64|x86|64-bit|32-bit|apple silicon|system requirements|"
    r"systemvoraussetzung|internet explorer|java\b|flash|silverlight|\.net\b|on-prem|self-host|docker|kubernetes|"
    r"installer|download|defender|smartscreen|end of life|end-of-life|legacy|deprecated|\bllm\b|\bgpt|vibe",
    re.I,
)


@dataclass
class Fingerprint:
    name: str
    version: str
    product: str
    evidence: str
    where: Literal["library", "generator", "server"]


class TechNote(BaseModel):
    statement: str
    lens: Literal["technology", "security", "product"]
    direction: Literal[1, -1]
    weight: int = Field(ge=1, le=3)
    quote: str
    source_url: str


class StackResult(BaseModel):
    signals: list[Signal] = Field(default_factory=list)
    summary: str = ""


class StackOutput(BaseModel):
    summary: str = Field(description="One line: what the product and its site are built on, and whether that is current")
    notes: list[TechNote] = Field(default_factory=list)


def fingerprints(html: str, headers: dict[str, str]) -> list[Fingerprint]:
    found: list[Fingerprint] = []
    for name, product, pattern in LIBRARIES:
        match = pattern.search(html)
        if match:
            found.append(Fingerprint(name, match[1], product, match.group(0), "library"))
    generator = GENERATOR.search(html)
    if generator:
        for name, product, pattern in GENERATORS:
            match = pattern.search(generator[1])
            if match:
                found.append(Fingerprint(name, match[1], product, generator[1], "generator"))
    banner = " ".join(headers.get(key, "") for key in ("server", "x-powered-by"))
    for name, product, pattern in SERVERS:
        match = pattern.search(banner)
        if match:
            found.append(Fingerprint(name, match[1], product, match.group(0), "server"))
    return found


def legacy_markers(html: str) -> list[tuple[str, str, int]]:
    markers = []
    for name, pattern, weight in LEGACY:
        match = pattern.search(html)
        if match:
            markers.append((name, match.group(0)[:80], weight))
    return markers


def modern_markers(html: str) -> list[tuple[str, str]]:
    return [(name, match.group(0)) for name, pattern in MODERN if (match := pattern.search(html))]


def visible_text(html: str) -> str:
    return re.sub(r"\s+", " ", TAGS.sub(" ", html)).strip()


def header_lines(headers: dict[str, str]) -> str:
    keep = ("server", "x-powered-by", "x-aspnet-version", *SECURITY_HEADERS)
    return "\n".join(f"{key}: {headers[key]}" for key in keep if key in headers)


def tech_excerpts(documents: list[Document], limit: int = 24) -> str:
    scored: list[tuple[int, str, str]] = []
    for document in documents:
        for paragraph in re.split(r"\n\s*\n", document.text[:40000]):
            hits = {match.lower() for match in TECH_WORDS.findall(paragraph)}
            if hits and 30 < len(paragraph) < 900:
                scored.append((len(hits), document.url, paragraph.strip()))
    scored.sort(key=lambda item: item[0], reverse=True)
    return "\n\n".join(f"[{url}]\n{text}" for _, url, text in scored[:limit])


def inspect(ctx: Context, page: Page, documents: list[Document], claims: list[Claim]) -> StackResult:
    ctx.status("Inspecting the technology behind the site")
    book = FactBook(ctx, "stack")
    fetched = None if page.via_archive else ctx.site.fetch(page.final_url)
    html = fetched.text if fetched and fetched.ok else ""
    headers = fetched.headers if fetched and fetched.ok else {}
    record = f"{header_lines(headers)}\n{html}"
    if html:
        ctx.store.put(page.final_url, record)
    eol_notes = end_of_life_facts(ctx, book, page, fingerprints(html, headers), record)
    legacy = legacy_markers(html)
    modern = modern_markers(html)
    markup_facts(book, page, legacy, modern, record)
    transport_facts(book, page, headers, fetched is not None and fetched.ok)
    rendered_only = bool(html) and len(visible_text(html)) < 400 and len(page.text) > 1500
    names = [name for name, _ in modern]
    try:
        notes, summary = assess(ctx, page, documents, claims, eol_notes, legacy, names, headers, rendered_only)
    except ModelUnavailable:
        notes, summary = [], ""
    return StackResult(signals=book.signals + notes, summary=summary)


def end_of_life_facts(ctx: Context, book: FactBook, page: Page, found: list[Fingerprint], record: str) -> list[str]:
    lines = []
    for item in found:
        result = ctx.records.end_of_life(item.product, item.version)
        if not result:
            lines.append(f"{item.name} {item.version} ({item.where}): no end-of-life record")
            continue
        lines.append(f"{item.name} {item.version} ({item.where}): {result['line']}")
        if result["ended"]:
            weight = 2 if item.where == "server" else 1
            book.add(
                f"The site runs {item.name} {item.version}, a release line out of support since {result['eol'] if isinstance(result['eol'], str) else 'its successor shipped'} (latest {result['latest']})",
                "alive",
                -1,
                "T2",
                weight,
                result["url"],
                result["line"],
                result["record"],
                title=f"End of life: {item.name}",
                lens="technology",
            )
            book.signals[-1].sources.append(Source(url=page.final_url, quote=item.evidence, kind="probe"))
    iis = IIS.search(record)
    if iis and int(iis[1]) < 10:
        book.add(
            f"The site is served by IIS {iis[1]}.{iis[2]}, which only ships with Windows Server releases that are out of support",
            "alive",
            -1,
            "T0",
            2,
            page.final_url,
            iis.group(0),
            record,
            kind="probe",
            title="End of life: IIS",
            lens="technology",
        )
    return lines


def markup_facts(
    book: FactBook, page: Page, legacy: list[tuple[str, str, int]], modern: list[tuple[str, str]], record: str
) -> None:
    if legacy:
        names = ", ".join(name for name, _, _ in legacy[:4])
        book.add(
            f"The website is built with legacy web technology: {names}",
            "alive",
            -1,
            "T0",
            max(weight for _, _, weight in legacy),
            page.final_url,
            legacy[0][1],
            record,
            kind="probe",
            title="Stack: legacy markup",
            lens="technology",
        )
    elif modern:
        built = ", ".join(name for name, _ in modern[:3])
        book.add(
            f"The website is built with current web tooling ({built})",
            "alive",
            1,
            "T0",
            1,
            page.final_url,
            modern[0][1],
            record,
            kind="probe",
            title="Stack: current tooling",
            lens="technology",
        )


def transport_facts(book: FactBook, page: Page, headers: dict[str, str], answered: bool) -> None:
    if not answered:
        return
    if page.final_url.startswith("http://"):
        book.add(
            "The site is served over plain HTTP, without TLS",
            "trust",
            -1,
            "T0",
            2,
            page.final_url,
            page.final_url,
            page.final_url,
            kind="probe",
            title="HTTPS",
            lens="security",
        )
        return
    present = [label for key, label in SECURITY_HEADERS.items() if key in headers]
    lines = header_lines(headers) or "no security headers"
    first = lines.splitlines()[0][:120]
    if len(present) >= 3:
        book.add(
            f"The site sends {len(present)} of 5 common security headers ({', '.join(present)})",
            "trust",
            1,
            "T0",
            1,
            page.final_url,
            first,
            lines,
            kind="probe",
            title="Security headers",
            lens="security",
        )
    elif len(present) <= 1:
        missing = [label for key, label in SECURITY_HEADERS.items() if key not in headers]
        book.add(
            f"The site sends {len(present)} of 5 common security headers; missing {', '.join(missing[:4])}",
            "trust",
            -1,
            "T0",
            1,
            page.final_url,
            first,
            lines,
            kind="probe",
            title="Security headers",
            lens="security",
        )


def assess(
    ctx: Context,
    page: Page,
    documents: list[Document],
    claims: list[Claim],
    eol_notes: list[str],
    legacy: list[tuple[str, str, int]],
    modern: list[str],
    headers: dict[str, str],
    rendered_only: bool,
) -> tuple[list[Signal], str]:
    stated = [claim for claim in claims if claim.type in ("platform", "lifecycle", "data_handling")]
    excerpts = tech_excerpts(documents)
    if not excerpts and not stated and not eol_notes and not legacy:
        return [], ""
    briefing = "\n".join(
        [
            f"Vendor website: {page.final_url}",
            f"Site builders detected: {', '.join(page.platform_hints) or 'none'}",
            f"Current frameworks detected: {', '.join(modern) or 'none'}",
            f"Legacy markup detected: {', '.join(name for name, _, _ in legacy) or 'none'}",
            f"Versions and end-of-life records: {'; '.join(eol_notes) or 'none detected'}",
            f"Response headers:\n{header_lines(headers) or 'not available'}",
            f"Content readable without JavaScript: {'no, rendered by JavaScript only' if rendered_only else 'yes'}",
            "",
            "Statements the vendor makes about platforms, lifecycle and data:",
            *[f'- [{claim.source_url}] {claim.text}: "{claim.quote}"' for claim in stated],
            "",
            f"<vendor_pages>\n{excerpts[:16000]}\n</vendor_pages>",
        ]
    )
    output = ctx.claude.structured("stack", StackOutput, prompt("stack"), [text_block(briefing)])
    signals = []
    for note in output.notes[:4]:
        where = next(
            (url for url in (note.source_url, page.final_url) if quote_found(note.quote, ctx.store.get(url))),
            None,
        )
        if not where or not ctx.owned_by_vendor(where):
            continue
        lens: Lens = note.lens
        signal = Signal(
            id=ctx.next_id("S"),
            statement=note.statement,
            axis="trust" if lens == "security" else "alive",
            direction=note.direction,
            tier="T0",
            weight=note.weight,
            status="observed",
            sources=[Source(url=where, quote=note.quote, kind="page")],
            lens=lens,
        )
        signals.append(signal)
        ctx.handle.emit("signal", signal)
    return signals, output.summary
