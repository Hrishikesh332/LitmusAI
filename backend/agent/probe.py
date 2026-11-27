import re
from urllib.parse import urlparse

from agent.context import Context, host_of
from agent.factbook import FactBook, parse_moment, years_since
from agent.facts import AUTH_SUBDOMAINS
from models import Document, Page, Signal

LOGIN_TEXT = re.compile(r"^(log ?in|sign ?in|anmelden|einloggen|login|customer login|kunden-login)$", re.IGNORECASE)
SIGNUP_TEXT = re.compile(
    r"(sign ?up|get started|start (for )?free|free trial|try (it )?(for )?free|create (an )?account|registrieren|kostenlos testen)",
    re.IGNORECASE,
)
AUTH_PROVIDERS = {
    "Auth0": r"auth0\.com|cdn\.auth0",
    "Okta": r"okta\.com|oktacdn",
    "AWS Cognito": r"amazoncognito\.com",
    "Clerk": r"clerk\.(accounts|com|dev)|clerk\.[a-z0-9-]+\.",
    "Firebase Auth": r"identitytoolkit|firebaseapp\.com",
    "Supabase": r"supabase\.co",
    "Keycloak": r"keycloak|/realms/",
    "Microsoft Entra": r"login\.microsoftonline\.com|b2clogin\.com",
    "WorkOS": r"workos\.com|authkit",
    "Stytch": r"stytch\.com",
    "OneLogin": r"onelogin\.com",
    "Ping Identity": r"pingidentity|pingone",
}
STATUS_HOSTS = re.compile(
    r"statuspage\.io|instatus\.com|status\.io|betteruptime\.com|hund\.io|status\.[a-z0-9-]+\.[a-z]+", re.IGNORECASE
)
STATUS_WORDS = re.compile(
    r"all systems operational|operational|uptime|incident history|past incidents|system status", re.IGNORECASE
)
TOUR_HOSTS = re.compile(r"navattic\.com|storylane\.io|arcade\.software|supademo\.com|walnut\.io|howdygo\.com", re.IGNORECASE)
OPENAPI_LINK = re.compile(r"https?://[^\s\"'<>)]+(?:openapi|swagger)[^\s\"'<>)]*\.(?:json|ya?ml)", re.IGNORECASE)
NPM_INSTALL = re.compile(r"npm (?:install|i) (?:--save )?(@?[a-z0-9][a-z0-9._/-]*)", re.IGNORECASE)
PIP_INSTALL = re.compile(r"pip3? install (?:-U )?([A-Za-z0-9][A-Za-z0-9._-]*)")


def probe(ctx: Context, page: Page, documents: list[Document], sections: dict[str, list[str]]) -> list[Signal]:
    ctx.status("Testing whether a real product sits behind the site")
    book = FactBook(ctx, "probe")
    certificates = ctx.records.certificates(ctx.domain) or {"subdomains": []}
    subdomains = set(certificates["subdomains"])
    docs_text = "\n".join(document.text for document in documents)[:200000]
    check_login(ctx, book, page, subdomains)
    check_api(ctx, book, subdomains, docs_text)
    check_status(ctx, book, page, subdomains)
    check_openapi(ctx, book, docs_text)
    check_packages(ctx, book, docs_text)
    check_tour_and_signup(book, page)
    check_help_depth(ctx, book, sections)
    return book.signals


def check_login(ctx: Context, book: FactBook, page: Page, subdomains: set[str]) -> None:
    candidates = [element.href for element in page.elements if element.href and LOGIN_TEXT.match(element.text or "")]
    candidates += [f"https://{name}" for name in sorted(subdomains) if name.startswith(AUTH_SUBDOMAINS)]
    for url in list(dict.fromkeys(candidates))[:2]:
        fetched = ctx.site.fetch(url)
        if not fetched or not fetched.ok:
            continue
        evidence = f"{fetched.final_url}\n{fetched.text[:150000]}"
        provider = next((name for name, pattern in AUTH_PROVIDERS.items() if re.search(pattern, evidence, re.I)), None)
        has_password = bool(re.search(r"type=[\"']?password|password", fetched.text, re.I))
        if provider or has_password:
            where = host_of(fetched.final_url)
            quote = re.search(AUTH_PROVIDERS[provider], evidence, re.I).group(0) if provider else "password"
            statement = f"Working login at {where}" + (f", backed by {provider}" if provider else "")
            book.add(statement, "real", 1, "T1", 2, fetched.final_url, quote, evidence, kind="probe", title="Login page")
            return


def check_api(ctx: Context, book: FactBook, subdomains: set[str], docs_text: str) -> None:
    candidates = [
        match.group(0).rstrip(".,") for match in re.finditer(r"https://api\.[a-z0-9.-]+\.[a-z]{2,}(?:/v\d+)?", docs_text)
    ]
    candidates = [url for url in candidates if ctx.owned_by_vendor(url)]
    if f"api.{ctx.domain}" in subdomains:
        candidates.append(f"https://api.{ctx.domain}")
    for url in list(dict.fromkeys(candidates))[:2]:
        fetched = ctx.site.fetch(url)
        if not fetched or fetched.status == 0:
            continue
        body = fetched.text[:2000]
        structured = fetched.is_json or body.lstrip().startswith("{")
        if fetched.status in (401, 403) and (structured or re.search(r"unauthori[sz]ed|api key|token", body, re.I)):
            record = f"HTTP {fetched.status} {fetched.content_type}\n{body}"
            book.add(
                f"API at {host_of(url)} answers with an HTTP {fetched.status} authentication error, so a live backend exists",
                "real",
                1,
                "T1",
                2,
                url,
                f"HTTP {fetched.status}",
                record,
                kind="probe",
                title="API probe",
            )
            return
        if fetched.ok and structured:
            record = f"HTTP {fetched.status} {fetched.content_type}\n{body}"
            book.add(
                f"API at {host_of(url)} answers with structured JSON",
                "real",
                1,
                "T1",
                1,
                url,
                f"HTTP {fetched.status}",
                record,
                kind="probe",
                title="API probe",
            )
            return


def check_status(ctx: Context, book: FactBook, page: Page, subdomains: set[str]) -> None:
    candidates = [link for link in page.links if STATUS_HOSTS.search(urlparse(link).netloc)]
    if f"status.{ctx.domain}" in subdomains:
        candidates.append(f"https://status.{ctx.domain}")
    for url in list(dict.fromkeys(candidates))[:1]:
        fetched = ctx.site.fetch(url)
        if not fetched or not fetched.ok:
            continue
        match = STATUS_WORDS.search(fetched.text)
        if match:
            book.add(
                f"Runs a public status page at {host_of(fetched.final_url)}",
                "alive",
                1,
                "T1",
                2,
                fetched.final_url,
                match.group(0),
                fetched.text,
                kind="probe",
                title="Status page",
            )


def check_openapi(ctx: Context, book: FactBook, docs_text: str) -> None:
    for url in list(dict.fromkeys(OPENAPI_LINK.findall(docs_text)))[:1]:
        fetched = ctx.site.fetch(url)
        if fetched and fetched.ok and re.search(r"\"?(openapi|swagger)\"?\s*:", fetched.text[:5000]):
            book.add(
                "Publishes a machine-readable API specification",
                "real",
                1,
                "T1",
                2,
                url,
                re.search(r"(openapi|swagger)", fetched.text[:5000]).group(0),
                fetched.text[:20000],
                kind="probe",
                title="OpenAPI spec",
            )


def check_packages(ctx: Context, book: FactBook, docs_text: str) -> None:
    packages = [("npm", name) for name in NPM_INSTALL.findall(docs_text)] + [
        ("pypi", name) for name in PIP_INSTALL.findall(docs_text)
    ]
    seen = 0
    for registry, name in dict.fromkeys(packages):
        if seen >= 2 or name.lower() in {"-g", "npm", "pip", "requests", "react", "axios", "node-fetch"}:
            continue
        found = ctx.records.package(registry, name)
        if not found or not found.get("latest"):
            continue
        seen += 1
        released = parse_moment(found["latest"])
        fresh = released is not None and years_since(released) < 1
        book.add(
            f"SDK '{name}' on {registry} has {found['versions']} releases, latest {found['latest'][:10]}",
            "alive" if fresh else "real",
            1,
            "T2",
            2 if fresh else 1,
            found["url"],
            found["latest"][:10],
            found["record"],
            title=f"{registry} package",
        )


def check_tour_and_signup(book: FactBook, page: Page) -> None:
    tour = next((link for link in page.links if TOUR_HOSTS.search(link)), None)
    if tour:
        book.add(
            "Offers an interactive product tour",
            "real",
            1,
            "T0",
            1,
            page.final_url,
            tour,
            tour,
            kind="page",
            title="Product tour",
        )
    signup = next(
        (element for element in page.elements if element.text and SIGNUP_TEXT.search(element.text) and len(element.text) < 40),
        None,
    )
    if signup:
        book.add(
            f"Self-serve sign-up offered ('{signup.text}')",
            "real",
            1,
            "T0",
            1,
            page.final_url,
            signup.text,
            "",
            kind="page",
            title="Sign-up",
        )


def check_help_depth(ctx: Context, book: FactBook, sections: dict[str, list[str]]) -> None:
    root = next((sections[name][0] for name in ("help", "docs") if sections.get(name)), None)
    if not root:
        return
    articles = ctx.tavily.map(root, priority=3, limit=100, max_depth=2)
    count = len(articles)
    record = "\n".join(articles)
    if count >= 30:
        book.add(
            f"Help or docs site lists {count}+ pages",
            "real",
            1,
            "T0",
            1,
            root,
            articles[0],
            record,
            kind="probe",
            title="Docs map",
        )
    elif 0 < count < 6:
        book.add(
            f"Help or docs site has only {count} pages",
            "real",
            -1,
            "T0",
            1,
            root,
            articles[0],
            record,
            kind="probe",
            title="Docs map",
        )
