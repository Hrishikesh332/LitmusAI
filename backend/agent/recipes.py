import re
from dataclasses import dataclass, field
from typing import Any, Literal

from agent.context import Context
from models import AxisName, Claim, CompanyProfile, Finding, Lens, Tier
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

COMMUNITY = [
    "reddit.com",
    "news.ycombinator.com",
    "stackoverflow.com",
    "superuser.com",
    "serverfault.com",
    "github.com",
    "community.spiceworks.com",
    "lobste.rs",
]

COMPANY_PROFILES = [
    "linkedin.com",
    "crunchbase.com",
    "northdata.com",
    "northdata.de",
    "tracxn.com",
    "pitchbook.com",
    "zoominfo.com",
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
    lens: Lens | None = None
    title: str = ""
    claim: Claim | None = None
    finding: Finding | None = None


def quoted(text: str) -> str:
    return '"' + text.replace('"', "").strip() + '"'


def build_tasks(ctx: Context, profile: CompanyProfile, claims: list[Claim], findings: list[Finding]) -> list[Task]:
    name = profile.name or ctx.domain
    bare = re.sub(r"\s*\([^)]*\)", "", name).strip()
    name = bare if len(bare) >= 4 else name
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
                lens="reputation",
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
            lens="business",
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
                lens="security",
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
                lens="product",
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
                lens="product",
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
            lens="reputation",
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
                lens="business",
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
                lens="reputation",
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
                lens="business" if claim.type == "funding" else "reputation",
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
            title="Any regulator findings against it?",
            question=f"Does this source report a regulator, data-protection authority or court finding, fine, order or settlement against {name} ({ctx.domain}), for example for deceptive claims or misuse of data? Supports = yes, it reports such a finding.",
            lens="security",
            axis="trust",
            priority=1,
            risk=True,
            ladder=[
                Search(
                    f'{vendor} FTC OR regulator OR "data protection authority" OR GDPR OR deceptive OR settlement',
                    "advanced",
                    {"exclude_domains": [ctx.domain], "max_results": 6, "chunks_per_source": 3},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="sanctions",
            title="Still doing business in Russia?",
            question=f"Does this source report that {name} ({ctx.domain}) kept doing business in Russia or Belarus after the 2022 invasion of Ukraine (for example on the Yale CELI list or another exit tracker), or that it is under sanctions? Supports = yes, it reports such exposure.",
            axis="trust",
            priority=1,
            risk=True,
            ladder=[
                Search(
                    f"{vendor} still operating in Russia after 2022 invasion Yale list",
                    params={"exclude_domains": [ctx.domain], "max_results": 6},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="history",
            title=f"Who owns {name} now, and has it been renamed?",
            question=f"Does this source report who owns {name} ({ctx.domain}) or its product, a change of ownership (acquisition, private equity, divestment, carve-out), a rename or rebrand, a leadership change, or that the product is legacy, superseded or end-of-life? Supports = yes. Set reassuring to false when the change adds continuity, licensing or roadmap risk.",
            lens="business",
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
            key="lineage",
            title=f"Whose hands has {name} passed through?",
            question=f"Does this source give the history of {name}: who founded it, each owner or parent it passed through (acquisitions, mergers, divestments, carve-outs, spin-offs) and its former names, with years? Supports = yes. Set reassuring to false when it changed hands or names several times, was called non-core, or was sold soon after being bought.",
            lens="business",
            axis="trust",
            priority=2,
            ladder=[
                Search(
                    f'{vendor} history "acquired by" OR "sold to" OR "formerly known as" OR "spun off" OR divested',
                    params={"exclude_domains": [ctx.domain], "max_results": 6},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="alive",
            title="Is the company active this year?",
            question=f"Does this independent source show {name} active in the last 12 months (product releases, hiring, funding, customers, events)? Supports = yes, active.",
            lens="business",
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
            lens="reputation",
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
            lens="business",
            axis="alive",
            priority=3,
            ladder=[Search(f"{vendor} jobs OR hiring OR careers", params={"include_domains": JOB_BOARDS, "time_range": "year"})],
        )
    )
    features = [claim.text for claim in by_type.get("feature", [])[:2]]
    tasks.append(
        Task(
            key="features",
            lens="product",
            title=f"Do users say {name}'s features work?",
            question=f"Does this independent source (a user review, community thread, test or comparison) describe hands-on use of {name} and whether its main features work as advertised? Supports = it describes real use. Set reassuring to true when the features work as claimed, false when users report missing, broken or overstated features, poor reliability or outages.",
            axis="real",
            priority=2,
            ladder=[
                Search(
                    f"{vendor} review {' '.join(features)}".strip(),
                    params={"include_domains": REVIEW_SITES + COMMUNITY},
                ),
                Search(
                    f'{vendor} "not working" OR bug OR outage OR "does not work" OR complaints',
                    params={"exclude_domains": independent},
                ),
            ],
        )
    )
    tasks.append(
        Task(
            key="lifecycle",
            lens="product",
            title="Is the product current, legacy or ending?",
            question=f"Does this source state the lifecycle status of {name}'s product at {ctx.url}: actively developed and sold, or discontinued, end-of-life, end-of-sale, legacy, superseded by a successor, maintenance-only, or not launched yet? Supports = it states the status clearly. Set reassuring to true only when the product is actively developed and sold; false for every other status.",
            axis="alive",
            priority=1,
            allow_vendor=True,
            ladder=[
                Search(
                    f'{vendor} "end of life" OR discontinued OR "end of support" OR deprecated OR "replaced by" OR successor OR legacy',
                    "advanced",
                    {"max_results": 6},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="platform",
            lens="technology",
            title="Does it run on today's platforms?",
            question=f"Does this source state which operating systems, CPU architectures, browsers, runtimes or deployment models {name} supports or needs (for example Windows on ARM, Apple Silicon, 64-bit, cloud or on-premises, mobile apps), or that it depends on outdated or unsupported technology (32-bit only, Internet Explorer, Flash, Java applets, Windows 7, an abandoned library)? Supports = it states this. Set reassuring to true when platform support is current, false when the product relies on outdated technology or does not run on current hardware.",
            axis="alive",
            priority=2,
            allow_vendor=True,
            ladder=[
                Search(
                    f'{vendor} "system requirements" OR "supported platforms" OR ARM OR "Apple Silicon" OR "64-bit" OR "Windows 11"',
                    params={"max_results": 5},
                )
            ],
        )
    )
    tasks.append(
        Task(
            key="community",
            lens="reputation",
            title=f"What do practitioners say about {name}?",
            question=f"Is this a community discussion (forum, Reddit, Hacker News, Stack Overflow, GitHub issue) where practitioners talk about using {name} ({ctx.domain})? Supports = yes. Set reassuring to true for a broadly positive or neutral experience, false for warnings, scam reports, complaints or regret.",
            axis="real",
            priority=3,
            ladder=[Search(vendor, params={"include_domains": COMMUNITY, "max_results": 6})],
        )
    )
    claimed_scale = "; ".join(claim.text for claim in scale_claims[:3]) or "no scale numbers"
    tasks.append(
        Task(
            key="size",
            lens="reputation",
            title="Does the company's size fit its claims?",
            question=f"How many employees or followers does this source show for {name} ({ctx.domain})? The vendor claims: {claimed_scale}. Supports = the source gives a size for this company. Set reassuring to false when the size is far too small for the claimed customers, users or enterprise reach (for example hundreds of millions of users with about twenty staff, or a page of paying customers next to a one-person company profile); true when it fits.",
            axis="real",
            priority=2,
            ladder=[Search(f"{vendor} employees", params={"include_domains": COMPANY_PROFILES, "max_results": 5})],
        )
    )
    tasks.append(
        Task(
            key="incident",
            lens="security",
            title="Any security incident, and how was it handled?",
            question=f"Does this source describe a security incident, compromise or supply-chain attack at {name} ({ctx.domain}) or in its software, and how the vendor handled it? Supports = it describes such an incident. Set reassuring to true only when the vendor disclosed it promptly and in detail (forensics, root cause, remediation); false when it was hidden, downplayed, mentioned only on a status page, or its handling is unknown.",
            axis="trust",
            priority=1,
            allow_vendor=True,
            ladder=[
                Search(
                    f'{vendor} "security incident" OR compromised OR hacked OR "supply chain attack" OR malware OR "incident report"',
                    "advanced",
                    {"max_results": 6, "chunks_per_source": 3},
                )
            ],
        )
    )
    if not certifications:
        tasks.append(
            Task(
                key="compliance",
                lens="security",
                title="Is security independently certified or audited?",
                question=f"Does this source show that {name} holds an independent security certification or audit (ISO 27001, SOC 2, BSI C5, TISAX, an external penetration test or code audit), or runs a trust centre on a platform such as Vanta, Drata or SafeBase? Supports = it shows a certificate, audit or trust portal for this company. Set reassuring to true when a current certification or audit is shown, false when the source says none is held or planned.",
                axis="trust",
                priority=2,
                allow_vendor=True,
                ladder=[
                    Search(f'{vendor} "ISO 27001" OR "SOC 2" OR "trust center" OR audit OR certified', params={"max_results": 5})
                ],
            )
        )
    tasks.append(
        Task(
            key="owner",
            lens="business",
            title="What happens to products this owner acquires?",
            question=f"Does this source describe what the owner or parent company of {name} does with the products it acquires or owns: layoffs, price increases, slimmer free plans, stopped development, shut-downs, or continued investment? Supports = yes. Set reassuring to false when the pattern is cutting teams, raising prices or stopping development; true when it keeps investing.",
            axis="trust",
            priority=3,
            ladder=[
                Search(
                    f'{vendor} "acquired by" layoffs OR "price increase" OR "after the acquisition"',
                    params={"exclude_domains": independent, "max_results": 5},
                )
            ],
        )
    )
    return tasks
