import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

from agent.context import Context
from agent.factbook import FactBook, parse_moment, years_since
from models import CompanyProfile, Document, Page, Signal

MONTHS = {
    name: index
    for index, names in enumerate(
        [
            ("january", "jan", "januar"),
            ("february", "feb", "februar"),
            ("march", "mar", "märz", "maerz"),
            ("april", "apr"),
            ("may", "mai"),
            ("june", "jun", "juni"),
            ("july", "jul", "juli"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct", "oktober", "okt"),
            ("november", "nov"),
            ("december", "dec", "dezember", "dez"),
        ],
        start=1,
    )
    for name in names
}

DATE_PATTERNS = [
    (re.compile(r"\b(20\d\d)-(\d{2})-(\d{2})\b"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(20\d\d)\b"), lambda m: (int(m[3]), int(m[2]), int(m[1]))),
    (
        re.compile(r"\b([A-Za-zä]{3,9})\.? (\d{1,2}),? (20\d\d)\b"),
        lambda m: (int(m[3]), MONTHS.get(m[1].lower(), 0), int(m[2])),
    ),
    (
        re.compile(r"\b(\d{1,2})\.? ([A-Za-zä]{3,9}) (20\d\d)\b"),
        lambda m: (int(m[3]), MONTHS.get(m[2].lower(), 0), int(m[1])),
    ),
]

AUTH_SUBDOMAINS = ("app.", "login.", "portal.", "dashboard.", "my.", "console.", "auth.", "account.")


def latest_date(text: str) -> tuple[date, str] | None:
    today = date.today()
    best: tuple[date, str] | None = None
    for pattern, parts in DATE_PATTERNS:
        for match in pattern.finditer(text):
            try:
                found = date(*parts(match))
            except ValueError:
                continue
            if found <= today and (best is None or found > best[0]):
                best = (found, match.group(0))
    return best


def age_weight(years: float) -> tuple[int, int]:
    if years < 1:
        return -1, 3
    if years < 3:
        return -1, 1
    if years < 5:
        return 1, 1
    if years < 10:
        return 1, 2
    return 1, 3


def gather(ctx: Context, page: Page, profile: CompanyProfile, documents: list[Document]) -> list[Signal]:
    ctx.status("Checking the records: domain age, archives, breaches")
    book = FactBook(ctx, "facts")
    github_owner = profile.github_org or next(
        (
            match[1]
            for link in page.links
            if (match := re.match(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]+)(?:/|$)", link))
            and match[1].lower() not in {"features", "about", "pricing", "login", "join", "topics"}
        ),
        "",
    )
    jobs: dict[str, Callable[[], Any]] = {
        "rdap": lambda: ctx.records.rdap(ctx.domain),
        "wayback": lambda: ctx.wayback.history(ctx.domain),
        "certificates": lambda: ctx.records.certificates(ctx.domain),
        "breaches": lambda: ctx.records.breaches(ctx.domain),
        "dmarc": lambda: ctx.records.txt_records(f"_dmarc.{ctx.domain}"),
        "github": lambda: ctx.records.github(github_owner) if github_owner else None,
        "apps": lambda: ctx.records.apps(profile.name, ctx.domain) if profile.name else [],
        "cves": lambda: ctx.records.vulnerabilities(ctx.domain.split(".")[0], profile.name) if profile.name else [],
        "security_txt": lambda: ctx.site.fetch(f"https://{ctx.domain}/.well-known/security.txt"),
    }
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = {name: pool.submit(job) for name, job in jobs.items()}
        found = {name: safe_result(future) for name, future in futures.items()}

    availability_facts(book, page)
    domain_age(book, found["rdap"], found["wayback"])
    certificate_facts(book, found["certificates"])
    breach_facts(book, found["breaches"], ctx.domain)
    vulnerability_facts(book, found["cves"], ctx.domain.split(".")[0])
    activity_facts(book, found["github"], found["apps"])
    hygiene_facts(book, found["dmarc"], found["security_txt"])
    freshness_facts(book, documents)
    link_facts(ctx, book, page)
    return book.signals


def safe_result(future: Any) -> Any:
    try:
        return future.result()
    except Exception:
        return None


def availability_facts(book: FactBook, page: Page) -> None:
    error = page.meta.get("capture_error", "")
    if not page.via_archive or "blocked" in error:
        return
    stamp = page.url.split("/web/")[-1][:8] if "/web/" in page.url else ""
    when = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}" if len(stamp) == 8 else "an earlier date"
    book.add(
        f"The live site did not load during the check; the agent had to read the archived copy from {when}",
        "alive",
        -1,
        "T1",
        3,
        page.url,
        "",
        f"{error}\n{page.url}",
        kind="archive",
        title="Site availability",
    )


def domain_age(book: FactBook, rdap: dict | None, wayback: dict | None) -> None:
    created = parse_moment((rdap or {}).get("created"))
    if created:
        direction, weight = age_weight(years_since(created))
        stamp = rdap["created"][:10]
        book.add(
            f"Domain registered on {stamp} ({years_since(created):.1f} years ago)",
            "real",
            direction,
            "T1",
            weight,
            rdap["url"],
            stamp,
            rdap["record"],
            title="RDAP domain record",
        )
    first = parse_moment((wayback or {}).get("first_timestamp"))
    if first:
        direction, weight = age_weight(years_since(first))
        book.add(
            f"First archived copy of the site is from {first.date().isoformat()}",
            "real",
            direction,
            "T1",
            weight if not created else max(1, weight - 1),
            wayback["first_url"],
            "",
            wayback["record"],
            kind="archive",
            title="Wayback Machine",
        )


def certificate_facts(book: FactBook, certificates: dict | None) -> None:
    if not certificates:
        return
    app_hosts = [name for name in certificates["subdomains"] if name.startswith(AUTH_SUBDOMAINS)]
    if app_hosts:
        book.add(
            f"Runs application hosts such as {', '.join(app_hosts[:3])}",
            "real",
            1,
            "T1",
            2,
            certificates["url"],
            app_hosts[0],
            certificates["record"],
            title="Certificate transparency log",
        )
    first = parse_moment(certificates.get("first_seen"))
    if first and years_since(first) >= 5:
        book.add(
            f"TLS certificates issued since {first.date().isoformat()}",
            "real",
            1,
            "T1",
            1,
            certificates["url"],
            certificates["first_seen"][:10],
            certificates["record"],
            title="Certificate history",
        )


def breach_facts(book: FactBook, breaches: list[dict] | None, domain: str) -> None:
    if not breaches:
        url = f"https://haveibeenpwned.com/PwnedWebsites?domain={domain}"
        book.add(
            f"No breaches on record for {domain} in Have I Been Pwned",
            "trust",
            1,
            "T2",
            1,
            url,
            "",
            "No breaches",
            title="Have I Been Pwned",
            state="clear",
        )
    for breach in breaches or []:
        when = parse_moment(breach["date"])
        recent = when is not None and years_since(when) < 3
        weight = 3 if recent or breach["count"] > 1_000_000 else 2
        book.add(
            f"Data breach on {breach['date']}: {breach['count']:,} accounts exposed ({', '.join(breach['classes'][:4])})",
            "trust",
            -1,
            "T2",
            weight,
            breach["url"],
            breach["date"],
            breach["record"],
            title=f"Have I Been Pwned: {breach['title']}",
            risk="breach",
        )


def vulnerability_facts(book: FactBook, cves: list[dict] | None, vendor: str) -> None:
    if not cves:
        url = f"https://nvd.nist.gov/vuln/search/results?query={vendor}"
        book.add(
            "No critical CVEs filed against this vendor in the last two years",
            "trust",
            1,
            "T2",
            1,
            url,
            "",
            "No critical CVEs",
            title="NVD",
            state="clear",
        )
    for cve in (cves or [])[:3]:
        book.add(
            f"Critical vulnerability {cve['id']} published {cve['published'][:10]}",
            "trust",
            -1,
            "T2",
            1,
            cve["url"],
            cve["description"][:80],
            cve["record"],
            title=f"NVD {cve['id']}",
            risk="security",
        )


def activity_facts(book: FactBook, github: dict | None, apps: list[dict] | None) -> None:
    pushed = parse_moment((github or {}).get("last_push"))
    if github and pushed:
        months = years_since(pushed) * 12
        if months <= 3:
            direction, weight = 1, 2
        elif months <= 12:
            direction, weight = 1, 1
        else:
            direction, weight = -1, 1
        book.add(
            f"Public GitHub activity: last push on {github['last_push'][:10]}",
            "alive",
            direction,
            "T2",
            weight,
            github["url"],
            github["last_push"][:10],
            github["record"],
            title="GitHub",
        )
    for app in (apps or [])[:2]:
        released = parse_moment(app["released"])
        if not released:
            continue
        fresh = years_since(released) < 0.5
        book.add(
            f"App '{app['name']}' last updated {app['released'][:10]} with {app['ratings']:,} ratings",
            "alive",
            1 if fresh else -1,
            "T2",
            2 if fresh else 1,
            app["url"],
            app["released"][:10],
            app["record"],
            title="App Store",
        )


def hygiene_facts(book: FactBook, dmarc: dict | None, security_txt: Any) -> None:
    if dmarc is not None:
        policy = next((record for record in dmarc["records"] if record.lower().startswith("v=dmarc1")), "")
        if policy:
            book.add(
                "Publishes a DMARC email-security policy",
                "trust",
                1,
                "T1",
                1,
                dmarc["url"],
                policy[:60],
                dmarc["record"],
                title="DNS",
            )
        else:
            note = f"No DMARC TXT record answered for this name. Raw answer: {dmarc['record']}"
            book.add(
                "No DMARC email-security policy published",
                "trust",
                -1,
                "T1",
                1,
                dmarc["url"],
                "No DMARC TXT record",
                note,
                title="DNS",
            )
    if security_txt is not None and security_txt.ok and "contact:" in security_txt.text.lower():
        book.add(
            "Publishes a security.txt contact for vulnerability reports",
            "trust",
            1,
            "T0",
            1,
            security_txt.final_url,
            "Contact:",
            security_txt.text,
            kind="probe",
            title="security.txt",
        )


def freshness_facts(book: FactBook, documents: list[Document]) -> None:
    newest: tuple[date, str, str] | None = None
    for document in documents:
        if document.page_type not in ("blog", "changelog"):
            continue
        found = latest_date(document.text[:30000])
        if found and (newest is None or found[0] > newest[0]):
            newest = (found[0], found[1], document.url)
    if not newest:
        return
    age_days = (date.today() - newest[0]).days
    if age_days <= 90:
        book.add(
            f"Newest blog or release entry is dated {newest[1]}",
            "alive",
            1,
            "T0",
            1,
            newest[2],
            newest[1],
            "",
            kind="page",
            title="Freshness",
        )
    elif age_days > 540:
        book.add(
            f"Newest blog or release entry is dated {newest[1]}, over 18 months ago",
            "alive",
            -1,
            "T0",
            2,
            newest[2],
            newest[1],
            "",
            kind="page",
            title="Freshness",
        )


def link_facts(ctx: Context, book: FactBook, page: Page) -> None:
    internal = [link.split("#")[0] for link in page.links if ctx.owned_by_vendor(link) and not link.startswith("mailto:")]
    preferred = [link for link in internal if re.search(r"help|support|docs|legal|impressum|privacy|blog|changelog", link, re.I)]
    ordered = list(dict.fromkeys(preferred + internal))[:20]
    if not ordered:
        return
    ctx.status(f"Checking {len(ordered)} links for dead ends")
    checked = ctx.site.check_links(ordered)
    dead = [result for result in checked if result.status in (0, 404, 410) or result.status >= 500]
    if len(dead) >= 2 or any(re.search(r"help|support|docs", result.url, re.I) for result in dead):
        first = dead[0]
        record = f"HTTP {first.status} for {first.url}"
        book.add(
            f"{len(dead)} of {len(checked)} checked site links are broken, including {first.url}",
            "alive",
            -1,
            "T0",
            2 if len(dead) >= 4 else 1,
            first.url,
            record,
            record,
            kind="probe",
            title="Link check",
        )
