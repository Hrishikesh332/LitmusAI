import base64
import mimetypes
import re
from datetime import UTC, datetime

from flask import render_template
from markupsafe import Markup, escape
from playwright.sync_api import sync_playwright

from config import settings
from models import Check, Finding, Highlight, Reason, Run

TIERS = [
    ("T0", "The vendor's own site", "Near zero as a positive; strong as a negative when contradicted or when it shows neglect"),
    ("T1", "Time: domain age, archive history, certificates", "Medium"),
    ("T2", "Third-party records: registers, marketplaces, reviews, breach and CVE databases", "Strong"),
    ("T3", "Independent people: customers naming the vendor, journalism, job ads", "Strongest"),
]

STEP_NOTES = {
    "capture": "Full-page desktop and mobile screenshots, every visible element with its position, hidden text aimed at AI.",
    "read": "Mapped the site and read the key pages; listed every specific claim the vendor makes about itself.",
    "look": "Looked over the page and pinned logos, badges, stats, testimonials and red flags.",
    "facts": "Domain registration, archive history, certificate logs, breach and vulnerability databases, app stores.",
    "probe": "Tested whether a real product sits behind the site: login, API, status page, SDKs, documentation.",
    "stack": "Fingerprinted the site's software and checked it against end-of-life records and security headers.",
    "comply": "Checked the TLS certificate, mixed content, SPF, legal and privacy pages, and tracking before cookie consent.",
    "verify": "Searched independent sources for every claim and pin, then dug deeper on the open questions.",
    "judge": "A prosecutor and a defender argued from the evidence; a judge weighed both sides.",
    "prove": "Every reason was checked against its source text, archived, and screenshotted with the quote boxed.",
}


CHECK_ORDER = {"flagged": 0, "contradicted": 0, "unverified": 1}


def compliance_checks(run: Run) -> list[Check]:
    chosen = [check for check in run.checks if check.step == "comply" or (check.lens == "security" and check.step != "verify")]
    chosen += [
        check for check in run.checks if check.step == "verify" and check.lens == "security" and check.state != "searching"
    ]
    return sorted(chosen, key=lambda check: CHECK_ORDER.get(check.state, 2))


def asset_uri(run: Run, path: str | None) -> str | None:
    if not path:
        return None
    file = settings.runs_dir / run.id / "assets" / path.rsplit("/", 1)[-1]
    if not file.exists():
        return None
    media = mimetypes.guess_type(file.name)[0] or "image/jpeg"
    return f"data:{media};base64,{base64.b64encode(file.read_bytes()).decode()}"


def reason_image(run: Run, reason: Reason) -> str | None:
    return asset_uri(run, reason.focus) or asset_uri(run, reason.evidence_shot) or asset_uri(run, reason.crop)


def marker(highlights: list[Highlight]):
    phrases = sorted({item.phrase.strip() for item in highlights if item.phrase.strip()}, key=len, reverse=True)
    tones = {item.phrase.strip().lower(): item.tone for item in highlights}

    def mark(text: str | None) -> Markup:
        plain = text or ""
        lowered = plain.lower()
        taken = [False] * len(plain)
        spans: list[tuple[int, int, str]] = []
        for phrase in phrases:
            needle = phrase.lower()
            start = lowered.find(needle)
            while start != -1:
                end = start + len(needle)
                bounded = (start == 0 or not plain[start - 1].isalnum()) and (end == len(plain) or not plain[end].isalnum())
                if bounded and not any(taken[start:end]):
                    spans.append((start, end, tones[needle]))
                    taken[start:end] = [True] * (end - start)
                start = lowered.find(needle, end)
        html, position = [], 0
        for start, end, tone in sorted(spans):
            html.append(str(escape(plain[position:start])))
            html.append(f'<span class="tag {tone}">{escape(plain[start:end])}</span>')
            position = end
        html.append(str(escape(plain[position:])))
        return Markup("".join(html))

    return mark


def readable(quote: str | None) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)?", r"\1", quote or "")
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"\s*\|\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def domain(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/")[0]


def report_name(run: Run) -> str:
    company = run.verdict.company if run.verdict else run.company or "vendor"
    slug = re.sub(r"[^a-z0-9]+", "-", company.lower()).strip("-") or "vendor"
    return f"{slug}-vendor-report.pdf"


def build_report(run: Run) -> bytes:
    target = settings.runs_dir / run.id / "assets" / "report.pdf"
    record = settings.runs_dir / run.id / "run.json"
    if target.exists() and record.exists() and target.stat().st_mtime >= record.stat().st_mtime:
        return target.read_bytes()
    verdict = run.verdict
    covered = {reason.finding_id for reason in verdict.reasons if reason.finding_id}
    problems: list[Finding] = [finding for finding in run.findings if finding.state == "flag" and finding.id not in covered]
    sources = list(dict.fromkeys(source.url for reason in verdict.reasons for source in reason.sources))
    sources += [link.url for check in run.checks for link in check.sources if link.url not in sources]
    html = render_template(
        "report.html",
        app_name=settings.app_name,
        run=run,
        verdict=verdict,
        label=verdict.label.title(),
        generated=datetime.now(UTC).strftime("%d %B %Y, %H:%M UTC"),
        checked=run.created_at.strftime("%d %B %Y, %H:%M UTC"),
        reasons=[(reason, reason_image(run, reason)) for reason in verdict.reasons],
        problems=[(finding, asset_uri(run, finding.focus) or asset_uri(run, finding.crop)) for finding in problems],
        flags={flag: [reason for reason in verdict.reasons if reason.flag == flag] for flag in ("red", "yellow", "green")},
        evidence=asset_uri(run, run.evidence_image),
        steps=[(step, STEP_NOTES.get(step.id, "")) for step in run.steps],
        checks=run.checks,
        compliance=compliance_checks(run),
        tiers=TIERS,
        sources=sources[:120],
        domain=domain,
        mark=marker(verdict.highlights),
        readable=readable,
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="networkidle", timeout=60000)
            pdf = page.pdf(
                format="A4",
                print_background=True,
                margin={"top": "16mm", "bottom": "18mm", "left": "14mm", "right": "14mm"},
                display_header_footer=True,
                header_template="<span></span>",
                footer_template=(
                    "<div style='font-family:Helvetica,Arial,sans-serif;font-size:8px;color:#6b6b70;width:100%;"
                    f"padding:0 14mm;display:flex;justify-content:space-between'><span>{settings.app_name} vendor report</span>"
                    "<span>Page <span class='pageNumber'></span> of <span class='totalPages'></span></span></div>"
                ),
            )
        finally:
            browser.close()
    target.write_bytes(pdf)
    return pdf
