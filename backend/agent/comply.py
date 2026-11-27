import json
import re
import socket
import ssl
from datetime import UTC, datetime
from urllib.parse import urlparse

from agent.context import Context, host_of, registrable_domain
from agent.factbook import FactBook
from cache import cache
from models import Check, Link, Page, Signal
from runs import Cancelled

TRACKERS: dict[str, str] = {
    "Google Analytics": r"google-analytics\.com|analytics\.google\.com",
    "Google Tag Manager": r"googletagmanager\.com",
    "Google Ads": r"doubleclick\.net|googleadservices\.com|googlesyndication\.com",
    "Meta Pixel": r"connect\.facebook\.net|facebook\.com/tr",
    "LinkedIn Insight": r"snap\.licdn\.com|px\.ads\.linkedin\.com",
    "Hotjar": r"hotjar\.(?:com|io)",
    "Microsoft Clarity": r"clarity\.ms",
    "Microsoft Ads": r"bat\.bing\.com",
    "HubSpot tracking": r"js\.hs-analytics\.net|js\.hs-scripts\.com|track\.hubspot\.com",
    "Segment": r"cdn\.segment\.(?:com|io)",
    "Mixpanel": r"mixpanel\.com",
    "Amplitude": r"amplitude\.com",
    "TikTok Pixel": r"analytics\.tiktok\.com",
    "X Ads": r"static\.ads-twitter\.com|analytics\.twitter\.com",
}

CONSENT_TOOLS: dict[str, str] = {
    "Cookiebot": r"cookiebot",
    "OneTrust": r"onetrust|cookielaw\.org",
    "Usercentrics": r"usercentrics",
    "Didomi": r"didomi|privacy-center\.org",
    "iubenda": r"iubenda",
    "CookieYes": r"cookieyes",
    "Borlabs Cookie": r"borlabs",
    "Klaro": r"klaro",
    "Complianz": r"complianz",
    "consentmanager": r"consentmanager\.net",
    "Termly": r"termly\.io",
    "Osano": r"osano\.com",
    "TrustArc": r"trustarc",
    "Axeptio": r"axeptio",
    "HubSpot cookie banner": r"hs-banner\.com",
    "CookieFirst": r"cookiefirst",
    "Cookie Script": r"cookie-script\.com",
    "Google Consent Mode": r"gtag\(\s*['\"]consent['\"]",
    "IAB consent framework": r"__tcfapi",
    "Google consent management": r"fundingchoicesmessages\.google\.com|fundingchoices\.google",
    "WordPress consent plugin": r"cookie-law-info|cookie-notice|real-cookie-banner|moove_gdpr|cmplz",
}

TRACKING_COOKIE = re.compile(
    r"^(_ga|_gid|_gat|_gcl_|_fbp|_fbc|_hj|_clck|_clsk|_uet|hubspotutk|__hstc|__hssc|_ttp|ajs_|mp_|amp_|_pin_unauth|_rdt_uuid|muid$)",
    re.IGNORECASE,
)

LEGAL_LINKS: dict[str, re.Pattern[str]] = {
    "privacy": re.compile(r"privacy|datenschutz|data-protection|privacy-notice|confidentialite", re.I),
    "legal": re.compile(r"impressum|imprint|legal-notice|site-notice|mentions-legales", re.I),
    "terms": re.compile(
        r"^https?://(agb|terms|legal)\.|"
        r"/(terms|tos|agb|eula|nutzungsbedingungen|terms-of-service|terms-and-conditions|legal/terms)(/|$|\.|-)",
        re.I,
    ),
    "dpa": re.compile(r"\bdpa\b|data-processing|subprocessor|sub-processor|auftragsverarbeitung|/avv(/|$|\.)", re.I),
    "trust": re.compile(
        r"/(security|trust|trust-center|trust-centre|compliance)(/|$|\.)|^https?://(trust|security)\.|safebase\.io|trust\.vanta|drata\.com/trust",
        re.I,
    ),
}

DACH = re.compile(r"\.(de|at|ch)$", re.I)
MIXED = re.compile(r"<(?:script|img|iframe|source|video|audio|embed)\b[^>]*?\ssrc=[\"'](http://[^\"']+)", re.I)
SCRIPTS = re.compile(r"<script\b[^>]*>.*?</script>|<script\b[^>]*/>|<noscript\b.*?</noscript>", re.I | re.S)
FOREIGN_POLICIES = (
    "google.com",
    "youtube.com",
    "facebook.com",
    "linkedin.com",
    "x.com",
    "twitter.com",
    "apple.com",
    "microsoft.com",
)
OLD_TLS = {"TLSv1", "TLSv1.1", "SSLv3"}


def comply(ctx: Context, page: Page, sections: dict[str, list[str]], language: str) -> list[Signal]:
    ctx.status("Running security and compliance checks on the site")
    book = FactBook(ctx, "comply")
    checks = [
        lambda: tls_facts(ctx, book, page),
        lambda: legal_facts(ctx, book, page, sections, language),
        lambda: consent_facts(ctx, book, page),
        lambda: mixed_content_facts(ctx, book, page),
        lambda: spf_facts(ctx, book),
    ]
    for check in checks:
        try:
            check()
        except Cancelled:
            raise
        except Exception:
            continue
    return book.signals


def passed(ctx: Context, key: str, title: str, question: str, outcome: str, url: str) -> None:
    ctx.report(
        Check(
            id=f"comply:{key}",
            step="comply",
            title=question,
            state="confirmed",
            axis="trust",
            lens="security",
            sources=[Link(url=url, title=title)],
            outcome=outcome,
        )
    )


def handshake(host: str) -> dict | None:
    key = {"host": host}
    cached = cache.get("tls", key)
    if cached is not None:
        return cached
    context = ssl.create_default_context()
    try:
        with socket.create_connection((host, 443), timeout=8) as raw, context.wrap_socket(raw, server_hostname=host) as tls:
            certificate = tls.getpeercert() or {}
            version = tls.version() or ""
    except ssl.SSLCertVerificationError as error:
        result = {"valid": False, "error": error.verify_message or str(error)}
        cache.put("tls", key, result)
        return result
    except (OSError, ssl.SSLError):
        return None
    issuer = dict(item[0] for item in certificate.get("issuer", ()) if item)
    expires = datetime.fromtimestamp(ssl.cert_time_to_seconds(certificate["notAfter"]), UTC)
    result = {
        "valid": True,
        "expires": expires.isoformat(),
        "issuer": issuer.get("organizationName") or issuer.get("commonName") or "unknown issuer",
        "version": version,
    }
    cache.put("tls", key, result)
    return result


def tls_facts(ctx: Context, book: FactBook, page: Page) -> None:
    if page.via_archive or not page.final_url.startswith("https://"):
        return
    host = urlparse(page.final_url).hostname or ctx.domain
    ctx.site.count_visit()
    found = handshake(host)
    if not found:
        return
    report = f"https://www.ssllabs.com/ssltest/analyze.html?d={host}"
    if not found["valid"]:
        record = f"TLS handshake with {host} failed certificate validation: {found['error']}"
        book.add(
            f"The TLS certificate for {host} did not validate for a standard client ({found['error']})",
            "trust",
            -1,
            "T0",
            1,
            report,
            "failed certificate validation",
            record,
            kind="probe",
            title="TLS certificate",
            lens="security",
        )
        return
    expires = datetime.fromisoformat(found["expires"])
    days = (expires - datetime.now(UTC)).days
    record = f"TLS handshake with {host}: {found['version']}, certificate issued by {found['issuer']}, valid until {expires.date().isoformat()}"
    if days < 21:
        book.add(
            f"The TLS certificate for {host} expires on {expires.date().isoformat()}, in {max(days, 0)} days",
            "trust",
            -1,
            "T0",
            1,
            report,
            expires.date().isoformat(),
            record,
            kind="probe",
            title="TLS certificate",
            lens="security",
        )
    elif found["version"] in OLD_TLS:
        book.add(
            f"{host} still negotiates {found['version']}, a TLS version browsers no longer accept",
            "trust",
            -1,
            "T0",
            1,
            report,
            found["version"],
            record,
            kind="probe",
            title="TLS certificate",
            lens="security",
        )
    else:
        passed(
            ctx,
            "tls",
            "TLS certificate",
            "Is the TLS certificate valid and current?",
            f"Valid certificate from {found['issuer']} until {expires.date().isoformat()}, served over {found['version']}",
            report,
        )


def legal_fit(ctx: Context, link: str, text: str, kind: str, pattern: re.Pattern[str], landed: str) -> bool:
    owned = ctx.owned_by_vendor(link) or registrable_domain(link) == landed
    host = host_of(link)
    if not owned and any(host == name or host.endswith(f".{name}") for name in FOREIGN_POLICIES):
        return False
    by_url = bool(pattern.search(link)) and (owned or kind == "trust")
    return by_url or bool(pattern.search(text))


def legal_links(ctx: Context, page: Page, sections: dict[str, list[str]]) -> dict[str, str]:
    texts = {element.href: (element.text or "") for element in page.elements if element.href}
    links = [link for link in dict.fromkeys([*page.links, *texts]) if link.startswith("http")]
    landed = registrable_domain(page.final_url)
    found: dict[str, str] = {}
    for kind, pattern in LEGAL_LINKS.items():
        from_map = sections.get(kind if kind != "trust" else "security", [])
        match = next((link for link in links if legal_fit(ctx, link, texts.get(link, ""), kind, pattern, landed)), None)
        if match or from_map:
            found[kind] = match or from_map[0]
    return found


def legal_facts(ctx: Context, book: FactBook, page: Page, sections: dict[str, list[str]], language: str) -> None:
    if page.via_archive:
        return
    found = legal_links(ctx, page, sections)
    checked = f"{len(page.links)} homepage links and the site map"
    record = f"Checked {checked} for legal and data-protection pages. Found: " + (
        ", ".join(f"{kind} {url}" for kind, url in found.items()) or "none"
    )
    if "privacy" in found:
        passed(
            ctx,
            "privacy",
            "Privacy policy",
            "Is there a privacy policy?",
            f"Privacy policy published at {found['privacy']}",
            found["privacy"],
        )
    else:
        book.add(
            "No privacy policy was found on the homepage or in the site map",
            "trust",
            -1,
            "T0",
            1,
            page.final_url,
            "no privacy policy",
            f"{record}. Result: no privacy policy link.",
            kind="probe",
            title="Privacy policy",
            lens="security",
        )
    expects_notice = bool(DACH.search(ctx.domain)) or language.lower().startswith("de")
    if "legal" in found:
        passed(
            ctx,
            "legal",
            "Legal notice",
            "Does the site name who is legally responsible?",
            f"Legal notice published at {found['legal']}",
            found["legal"],
        )
    elif expects_notice:
        book.add(
            "No legal notice (Impressum) was found, which German-language business sites are required to publish",
            "trust",
            -1,
            "T0",
            1,
            page.final_url,
            "no legal notice",
            f"{record}. Result: no legal notice link.",
            kind="probe",
            title="Legal notice",
            lens="security",
        )
    if "terms" in found:
        passed(
            ctx,
            "terms",
            "Terms of service",
            "Are terms of service published?",
            f"Terms published at {found['terms']}",
            found["terms"],
        )
    if "dpa" in found:
        passed(
            ctx,
            "dpa",
            "Data processing",
            "Is a data processing agreement or subprocessor list published?",
            f"Data processing terms or subprocessors published at {found['dpa']}",
            found["dpa"],
        )
    if "trust" in found:
        passed(
            ctx,
            "trust",
            "Trust centre",
            "Is there a security or trust page?",
            f"Security or trust page at {found['trust']}",
            found["trust"],
        )


def consent_facts(ctx: Context, book: FactBook, page: Page) -> None:
    if page.via_archive:
        return
    fetched = ctx.site.fetch(page.final_url)
    html = fetched.text if fetched and fetched.ok else ""
    observed = "pre_consent_hosts" in page.meta
    hosts = json.loads(page.meta.get("pre_consent_hosts", "[]"))
    cookies = json.loads(page.meta.get("pre_consent_cookies", "[]"))
    evidence = "\n".join([*SCRIPTS.findall(html[:300000]), *hosts])
    trackers = [name for name, pattern in TRACKERS.items() if re.search(pattern, evidence, re.I)]
    tools = [name for name, pattern in CONSENT_TOOLS.items() if re.search(pattern, evidence, re.I)]
    tracking = [cookie for cookie in cookies if TRACKING_COOKIE.match(cookie.split("@")[0])]
    contacted = [
        name
        for name, pattern in TRACKERS.items()
        if name != "Google Tag Manager" and any(re.search(pattern, host, re.I) for host in hosts)
    ]
    banner = page.meta.get("consent_choice", "")
    record = "\n".join(
        [
            f"Trackers referenced by the homepage: {', '.join(trackers) or 'none'}",
            f"Trackers contacted before any consent choice: {', '.join(contacted) or 'none'}",
            f"Consent tools detected: {', '.join(tools) or 'none'}",
            f"Cookie banner reject option: {banner or 'not found'}",
            f"Cookies set before any consent choice: {', '.join(cookies) or 'none'}",
            "Hosts contacted before any consent choice:",
            *hosts[:80],
        ]
    )
    if tracking:
        names = ", ".join(sorted({cookie.split("@")[0] for cookie in tracking})[:5])
        book.add(
            f"The homepage sets tracking cookies ({names}) before the visitor makes any cookie choice",
            "trust",
            -1,
            "T0",
            1,
            page.final_url,
            tracking[0],
            record,
            kind="probe",
            title="Cookie consent",
            lens="security",
        )
        return
    if contacted and not tools and not banner and observed:
        book.add(
            f"Before any cookie choice, the homepage contacts {', '.join(contacted[:3])}, and no cookie-consent tool or reject option was detected",
            "trust",
            -1,
            "T0",
            1,
            page.final_url,
            contacted[0],
            record,
            kind="probe",
            title="Cookie consent",
            lens="security",
        )
        return
    if trackers or tools or banner:
        how = ", ".join(tools[:2]) or ("a reject option on its cookie banner" if banner else "")
        outcome = f"No tracking cookies before consent; consent handled by {how}" if how else "No tracking cookies before consent"
        passed(ctx, "consent", "Cookie consent", "Does it ask before tracking visitors?", outcome, page.final_url)
    elif hosts or html:
        passed(
            ctx,
            "consent",
            "Cookie consent",
            "Does it ask before tracking visitors?",
            "No known advertising or analytics trackers on the homepage",
            page.final_url,
        )


def mixed_content_facts(ctx: Context, book: FactBook, page: Page) -> None:
    if page.via_archive or not page.final_url.startswith("https://"):
        return
    fetched = ctx.site.fetch(page.final_url)
    html = fetched.text if fetched and fetched.ok else ""
    if not html:
        return
    insecure = list(dict.fromkeys(MIXED.findall(html)))
    if insecure:
        book.add(
            f"The HTTPS homepage loads {len(insecure)} resource{'s' if len(insecure) > 1 else ''} over plain HTTP, such as {host_of(insecure[0])}",
            "trust",
            -1,
            "T0",
            1,
            page.final_url,
            insecure[0],
            "\n".join(insecure[:20]),
            kind="probe",
            title="Mixed content",
            lens="security",
        )
    else:
        passed(
            ctx,
            "mixed",
            "Mixed content",
            "Does every resource load over HTTPS?",
            "No plain-HTTP resources on the homepage",
            page.final_url,
        )


def spf_facts(ctx: Context, book: FactBook) -> None:
    found = ctx.records.txt_records(ctx.domain)
    if not found["records"]:
        return
    policy = next((record for record in found["records"] if record.lower().startswith("v=spf1")), "")
    if policy:
        passed(
            ctx,
            "spf",
            "SPF record",
            "Does it publish an SPF record for its email?",
            f"SPF record published: {policy[:80]}",
            found["url"],
        )
        return
    book.add(
        f"No SPF record for {ctx.domain}, so mail servers cannot tell which senders may use the domain",
        "trust",
        -1,
        "T1",
        1,
        found["url"],
        "No SPF record",
        f"No SPF record in the TXT answer for {ctx.domain}. Raw answer: {found['record']}",
        title="SPF record",
        lens="security",
    )
