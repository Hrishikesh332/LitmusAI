import re
from dataclasses import dataclass, field
from typing import Any, Literal

from agent.context import Context
from models import AxisName, Claim, CompanyProfile, Finding, Tier
from services.tavily import PR_WIRES

REGISTERS = [
    "northdata.de",
    "northdata.com",
    "opencorporates.com",
    "find-and-update.company-information.service.gov.uk",
    "unternehmensregister.de",
    "handelsregister.de",
    "firmenwissen.de",
    "moneyhouse.ch",
    "firmenbuchgrundbuch.at",
]

MARKETPLACES = [
    "appexchange.salesforce.com",
    "marketplace.atlassian.com",
    "ecosystem.hubspot.com",
    "appsource.microsoft.com",
    "apps.shopify.com",
    "zapier.com",
    "slack.com",
    "workspace.google.com",
    "aws.amazon.com",
    "store.sap.com",
]

REVIEW_SITES = [
    "g2.com",
    "capterra.com",
    "capterra.de",
    "omr.com",
    "trustradius.com",
    "gartner.com",
    "getapp.com",
    "softwareadvice.com",
]

TRUST_PORTALS = [
    "trust.vanta.com",
    "app.vanta.com",
    "trust.drata.com",
    "app.drata.com",
    "safebase.io",
    "trustcenter.io",
    "conveyor.com",
]

JOB_BOARDS = [
    "linkedin.com",
    "stepstone.de",
    "indeed.com",
    "indeed.de",
    "join.com",
    "greenhouse.io",
    "lever.co",
    "personio.de",
    "workable.com",
]

SourceType = Literal[
    "register",
    "marketplace",
    "review_site",
    "app_store",
    "code_host",
    "directory",
    "news",
    "customer",
    "community",
    "job_ad",
    "analyst",
    "vendor",
    "other",
]

TIER_OF: dict[str, Tier] = {
    "register": "T2",
    "marketplace": "T2",
    "review_site": "T2",
    "app_store": "T2",
    "code_host": "T2",
    "directory": "T2",
    "news": "T3",
    "customer": "T3",
    "community": "T3",
    "job_ad": "T3",
    "analyst": "T3",
    "vendor": "T0",
    "other": "T2",
}


@dataclass
class Search:
    query: str
    depth: str = "basic"
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class Task:
    key: str
    question: str
    axis: AxisName
    priority: int
    ladder: list[Search]
    risk: bool = False
    allow_vendor: bool = False
    title: str = ""
    claim: Claim | None = None
    finding: Finding | None = None


def quoted(text: str) -> str:
    return '"' + text.replace('"', "").strip() + '"'


def build_tasks(ctx: Context, profile: CompanyProfile, claims: list[Claim], findings: list[Finding]) -> list[Task]:
    name = profile.name or ctx.domain
    vendor = quoted(name)
    legal = quoted(profile.legal_name) if profile.legal_name else vendor
    independent = [ctx.domain, *PR_WIRES]
    german = profile.language.lower().startswith("de") or profile.country.lower() in {
        "germany",
        "deutschland",
        "austria",
        "österreich",
        "switzerland",
        "schweiz",
        "de",
        "at",
        "ch",
    }
    tasks: list[Task] = []
    by_type: dict[str, list[Claim]] = {}
    for claim in claims:
        by_type.setdefault(claim.type, []).append(claim)

    customers: dict[str, tuple[Claim | None, Finding | None]] = {}
    for claim in by_type.get("customer", []):
        customers.setdefault(claim.text.lower(), (claim, None))
    for finding in findings:
        if finding.kind == "logo":
            customer = finding.label.split(":")[-1].strip()
            if customer and customer.lower() not in customers:
                customers[customer.lower()] = (None, finding)
    for label, (claim, finding) in list(customers.items())[:6]:
        customer = claim.text if claim else finding.label.split(":")[-1].strip()
        customer = re.sub(r"(?i)^(customer|client|logo)\s*:?\s*", "", customer)[:60]
        tasks.append(
            Task(
                key=f"customer:{label}",
                title=f"Does {customer} really use {name}?",
                question=f"The vendor presents {customer} as a customer. Does this source show {customer} actually uses or works with {name}?",
                axis="real",
                priority=1,
                claim=claim,
                finding=finding,
                ladder=[
                    Search(f"{vendor} {quoted(customer)}", params={"exclude_domains": independent}),
                    Search(f"{quoted(ctx.domain)} {quoted(customer)}", params={"exclude_domains": independent}),
                    Search(f"{vendor} {customer} case study OR customer OR uses", "advanced", {"exclude_domains": independent}),
                ],
            )
        )

    register_claims = by_type.get("legal_entity", []) + by_type.get("founding_year", []) + by_type.get("address", [])
    tasks.append(
        Task(
            key="register",
            title=f"Is there a registered company behind {name}?",
            question=f"Does this source show a registered legal entity behind {name} ({ctx.domain})? Note founding date, register number, address and officers.",
            axis="real",
            priority=1,
            claim=register_claims[0] if register_claims else None,
            ladder=[
                Search(legal, params={"include_domains": REGISTERS}),
                Search(
                    f"{vendor} {profile.city} {'Handelsregister' if german else 'company register'}".strip(),
                    params={"include_domains": REGISTERS},
                ),
                Search(f"{legal} company founded registered", "advanced", {"exclude_domains": independent}),
            ],
        )
    )

    certifications = [(claim, None) for claim in by_type.get("certification", [])]
    certifications += [(None, finding) for finding in findings if finding.kind == "badge"]
    for claim, finding in certifications[:3]:
        label = claim.text if claim else finding.label
        tasks.append(
            Task(
                key=f"certification:{label.lower()}",
                title=f"Is the {label} claim real?",
                question=f"The vendor claims '{label}'. Does this source confirm {name} holds it?",
                axis="trust",
                priority=2,
                claim=claim,
                finding=finding,
                ladder=[
                    Search(f"{vendor} {label}", params={"include_domains": TRUST_PORTALS}),
                    Search(
                        f"{vendor} {quoted(label)} certificate OR certified OR audit", params={"exclude_domains": independent}
                    ),
                ],
            )
        )

    for claim in by_type.get("integration", [])[:4]:
        tasks.append(
            Task(
                key=f"integration:{claim.text.lower()}",
                title=f"Are there really {claim.text}?"
                if any(char.isdigit() for char in claim.text)
                else f"Does the {claim.text} integration exist?",
                question=f"The vendor claims an integration: '{claim.text}'. Does this source show the integration exists?",
                axis="real",
                priority=2,
                claim=claim,
                ladder=[
                    Search(f"{vendor} {claim.text}", params={"include_domains": MARKETPLACES}),
                    Search(f"{vendor} {claim.text} integration", params={"exclude_domains": independent}),
                ],
            )
        )

    for claim in by_type.get("feature", [])[:3]:
        tasks.append(
            Task(
                key=f"feature:{claim.text.lower()}",
                title=f"Is '{claim.text}' documented?",
                question=f"The vendor claims the feature '{claim.text}'. Does this documentation or source show it really exists and how it works?",
                axis="real",
                priority=3,
                claim=claim,
                allow_vendor=True,
                ladder=[Search(f"{name} {claim.text} documentation how to", params={"include_domains": [ctx.domain]})],
            )
        )

    scale_claims = by_type.get("customer_count", []) + by_type.get("employee_count", [])
    scale_finding = next((finding for finding in findings if finding.kind == "stat"), None)
    tasks.append(
        Task(
            key="reviews",
            title=f"Do real users review {name}?",
            question=f"Do independent review sites show real users reviewing {name}? Note the number of reviews, rating and how recent they are.",
            axis="real",
            priority=2,
            claim=scale_claims[0] if scale_claims else None,
            finding=scale_finding,
            ladder=[
                Search(f"{vendor} reviews", params={"include_domains": REVIEW_SITES}),
                Search(f"{quoted(ctx.domain)} reviews", params={"include_domains": REVIEW_SITES}),
            ],
        )
    )

    for claim in by_type.get("team_member", [])[:2]:
        tasks.append(
            Task(
                key=f"team:{claim.text.lower()}",
                title=f"What is {claim.text.split(',')[0]}'s track record?",
                question=f"Does this source confirm {claim.text} works at {name} and show their track record?",
                axis="real",
                priority=3,
                claim=claim,
                ladder=[Search(f"{quoted(claim.text.split(',')[0])} {vendor}", params={"exclude_domains": [ctx.domain]})],
            )
        )

    for claim in by_type.get("testimonial", [])[:2]:
        words = " ".join(claim.quote.split()[:12])
        tasks.append(
            Task(
                key=f"testimonial:{words.lower()}",
                title="Is this testimonial original?",
                question=f"This testimonial appears on {name}'s site: '{words}'. Does this source show the SAME text on another company's site (borrowed), or the named person confirming it?",
                axis="real",
                priority=3,
                claim=claim,
                ladder=[Search(quoted(words), params={"exclude_domains": [ctx.domain], "exact_match": True})],
            )
        )

    for claim in (by_type.get("funding", []) + by_type.get("award_or_partner", []))[:2]:
        tasks.append(
            Task(
                key=f"claim:{claim.id}",
                title=f"Can anyone confirm: {claim.text}?",
                question=f"The vendor claims: '{claim.text}'. Does this independent source confirm it?",
                axis="real",
                priority=3,
                claim=claim,
                ladder=[Search(f"{vendor} {claim.text}", params={"exclude_domains": independent})],
            )
        )

    risk_terms = "breach OR leak OR lawsuit OR fine OR acquired OR discontinued OR insolvency OR layoffs"
    tasks.append(
        Task(
            key="risk",
            title="Any breaches, lawsuits, fines or layoffs?",
            question=f"Does this source report a data breach, security incident, lawsuit, regulatory fine, acquisition, product discontinuation, insolvency or layoffs involving {name} ({ctx.domain})? Supports = yes, it reports such an event.",
            axis="trust",
            priority=1,
            risk=True,
            ladder=[
                Search(
                    f"{vendor} {risk_terms}",
                    "advanced",
                    {"exclude_domains": [ctx.domain], "max_results": 8, "chunks_per_source": 3},
                )
            ],
        )
    )
    if german:
        tasks.append(
            Task(
                key="risk:de",
                title="Any trouble in the German-language press?",
                question=f"Does this source report a data leak, lawsuit, fine, takeover, discontinuation, insolvency or layoffs involving {name} ({ctx.domain})? Supports = yes.",
                axis="trust",
                priority=1,
                risk=True,
                ladder=[
                    Search(
                        f"{vendor} Datenleck OR Klage OR Bußgeld OR übernommen OR eingestellt OR Insolvenz OR Entlassungen",
                        "advanced",
                        {"exclude_domains": [ctx.domain], "country": "germany", "max_results": 6},
                    )
                ],
            )
        )
    tasks.append(
        Task(
            key="regulator",
            title="Any regulator findings or sanctions exposure?",
            question=f"Does this source report a regulator, data-protection authority or court finding, fine, order or settlement against {name} ({ctx.domain}), for example for deceptive claims or misuse of data, or that {name} kept operating in a sanctioned country such as Russia? Supports = yes, it reports such a finding.",
            axis="trust",
            priority=1,
            risk=True,
            ladder=[
                Search(
                    f'{vendor} FTC OR regulator OR "data protection authority" OR GDPR OR deceptive OR settlement OR sanctions OR Russia',
                    "advanced",
                    {"exclude_domains": [ctx.domain], "max_results": 6, "chunks_per_source": 3},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="history",
            title=f"Who owns {name} now, and has it been renamed?",
            question=f"Does this source report who owns {name} ({ctx.domain}) or its product, a change of ownership (acquisition, private equity, divestment, carve-out), a rename or rebrand, a leadership change, or that the product is legacy, superseded or end-of-life? Supports = yes. Set good_for_buyer to false when the change adds continuity, licensing or roadmap risk.",
            axis="trust",
            priority=2,
            ladder=[
                Search(
                    f'{vendor} acquired OR acquisition OR "private equity" OR formerly OR renamed OR rebrand OR CEO',
                    params={"exclude_domains": independent, "max_results": 6},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="alive",
            title="Is the company active this year?",
            question=f"Does this independent source show {name} active in the last 12 months (product releases, hiring, funding, customers, events)? Supports = yes, active.",
            axis="alive",
            priority=2,
            ladder=[Search(vendor, params={"topic": "news", "time_range": "year", "exclude_domains": independent})],
        )
    )
    tasks.append(
        Task(
            key="mentions",
            title=f"Who else talks about {ctx.domain}?",
            question=f"Is this an independent third party (customer, partner, journalist, community member, job ad) naming or using {name}? Supports = yes.",
            axis="real",
            priority=2,
            ladder=[Search(quoted(ctx.domain), params={"exclude_domains": independent, "max_results": 8})],
        )
    )
    tasks.append(
        Task(
            key="hiring",
            title="Is the company hiring?",
            question=f"Is this a recent job ad from {name}, or from a company asking for experience with {name}? Supports = yes.",
            axis="alive",
            priority=3,
            ladder=[Search(f"{vendor} jobs OR hiring OR careers", params={"include_domains": JOB_BOARDS, "time_range": "year"})],
        )
    )
    return tasks
