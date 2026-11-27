import logging
import re
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from agent.context import Context, quote_found
from models import Claim, ClaimType, CompanyProfile, Document, Page
from services.claude import ModelUnavailable, prompt, text_block
from services.tavily import TavilyUnavailable

logger = logging.getLogger("taste")

PAGE_TYPES: list[tuple[str, str]] = [
    ("legal", r"/(impressum|imprint|legal-notice|legal/imprint|site-notice|mentions-legales)(/|$|\.)"),
    ("about", r"/(about|about-us|company|ueber-uns|uber-uns|unternehmen|team|who-we-are)(/|$|\.)"),
    ("customers", r"/(customers|case-studies|case_studies|success-stories|kunden|referenzen|testimonials|stories)(/|$|\.)"),
    ("pricing", r"/(pricing|plans|preise|prices)(/|$|\.)"),
    ("security", r"/(security|trust|trust-center|compliance|sicherheit|gdpr|dsgvo)(/|$|\.)"),
    ("careers", r"/(careers|jobs|karriere|join-us|work-with-us|stellenangebote)(/|$|\.)"),
    ("changelog", r"/(changelog|release-notes|releases|whats-new|product-updates|updates)(/|$|\.)"),
    ("blog", r"/(blog|news|newsroom|press|presse|aktuelles|insights)(/|$|\.)"),
    ("integrations", r"/(integrations|apps|marketplace|integrationen|connectors)(/|$|\.)"),
    ("contact", r"/(contact|kontakt|contact-us)(/|$|\.)"),
    ("privacy", r"/(privacy|datenschutz|privacy-policy)(/|$|\.)"),
    (
        "docs",
        r"^https?://(docs|developer|developers|dev|api-docs)\.|/(docs|documentation|developers|api-docs|api-reference)(/|$)",
    ),
    ("help", r"^https?://(help|support|kb|knowledge|hilfe)\.|/(help|support|faq|knowledge-base|hilfe|help-center)(/|$)"),
    ("status", r"^https?://status\."),
]

READ_TYPES = ["legal", "about", "customers", "pricing", "security", "careers", "changelog", "blog", "integrations", "contact"]


class ExtractedClaim(BaseModel):
    type: ClaimType
    text: str
    quote: str
    source_url: str
    concern: bool = Field(
        default=False,
        description="True when the statement itself is a cause for concern, for example an announced end of life or outdated platform",
    )
    ending: bool = Field(
        default=False,
        description="True only when the page announces that this product itself is discontinued or shut down, or that its "
        "development, sale or support ends. False for legacy pages with a successor, renames and products not launched yet",
    )


class ReadOutput(BaseModel):
    profile: CompanyProfile
    claims: list[ExtractedClaim] = Field(default_factory=list)


class ReadResult(BaseModel):
    profile: CompanyProfile
    documents: list[Document]
    claims: list[Claim]
    sections: dict[str, list[str]]
    degraded: bool = False


def classify(urls: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    for url in urls:
        for page_type, pattern in PAGE_TYPES:
            if re.search(pattern, url, re.IGNORECASE):
                sections.setdefault(page_type, []).append(url)
                break
    return {
        page_type: sorted(set(found), key=lambda link: (len(urlparse(link).path), len(link)))
        for page_type, found in sections.items()
    }


def page_type_of(url: str, sections: dict[str, list[str]]) -> str:
    return next((page_type for page_type, found in sections.items() if url in found), "home")


def build_corpus(page: Page, documents: list[Document]) -> str:
    rendered = f"### {page.final_url} (home, as rendered)\n{page.text[:8000]}" if page.text else ""
    extracted = [f"### {doc.url} ({doc.page_type})\n{doc.text[:7000]}" for doc in documents if doc.text]
    return "\n\n".join(part for part in [rendered, *extracted] if part)[:80000]


def read_site(ctx: Context, page: Page) -> ReadResult:
    ctx.status("Mapping the site")
    root = f"{urlparse(page.final_url).scheme}://{urlparse(page.final_url).netloc}"
    mapped = ctx.tavily.map(root, priority=1)
    own_links = [link for link in page.links if ctx.owned_by_vendor(link)]
    candidates = [link for link in dict.fromkeys(mapped + own_links) if ctx.owned_by_vendor(link)]
    sections = classify(candidates)
    targets = [page.final_url] + [sections[name][0] for name in READ_TYPES if sections.get(name)]
    targets = list(dict.fromkeys(targets))[:16]

    ctx.status(f"Reading {len(targets)} key pages")
    documents = extract_documents(ctx, targets, sections)
    ctx.store.put(page.final_url, page.text + "\n" + page.footer_text)

    ctx.status("Listing what the vendor claims about itself")
    corpus = build_corpus(page, documents)
    degraded = False
    try:
        output = ctx.claude.structured(
            "read",
            ReadOutput,
            prompt("read"),
            [
                text_block(
                    f"Vendor website: {page.final_url}\nPage title: {page.title}\n\n<vendor_pages>\n{corpus}\n</vendor_pages>"
                )
            ],
        )
    except ModelUnavailable as error:
        logger.warning("Reading %s without the model: %s", ctx.url, error)
        output = ReadOutput(profile=CompanyProfile(name=ctx.domain.split(".")[0].title()))
        degraded = True
    profile = output.profile.model_copy(update={"domain": ctx.domain})
    claims = [
        Claim(
            id=ctx.next_id("C"),
            type=item.type,
            text=item.text,
            quote=item.quote,
            source_url=item.source_url,
            concern=item.concern,
            ending=item.ending,
        )
        for item in output.claims
        if quote_found(item.quote, ctx.store.get(item.source_url))
    ][:40]
    ctx.handle.run.company = profile.name
    ctx.handle.run.claims = claims
    return ReadResult(profile=profile, documents=documents, claims=claims, sections=sections, degraded=degraded)


def extract_documents(ctx: Context, targets: list[str], sections: dict[str, list[str]]) -> list[Document]:
    try:
        response = ctx.tavily.extract(targets, priority=1, include_images=True, include_published_date=True)
        results = list(response.get("results", []))
        failed = [item.get("url") for item in response.get("failed_results", []) if item.get("url")]
        if failed:
            retry = ctx.tavily.extract(failed, priority=2, depth="advanced", include_published_date=True)
            results.extend(retry.get("results", []))
    except TavilyUnavailable:
        results = []
    documents = []
    for item in results:
        url = item.get("url", "")
        text = item.get("raw_content") or ""
        ctx.store.put(url, text)
        documents.append(
            Document(
                url=url,
                page_type=page_type_of(url, sections),
                title=item.get("title") or "",
                text=text,
                published_date=item.get("published_date"),
                images=[image if isinstance(image, str) else image.get("url", "") for image in item.get("images", [])][:60],
            )
        )
    if not documents:
        for url in targets[:6]:
            fetched = ctx.site.fetch(url)
            if fetched and fetched.ok and fetched.text:
                plain = re.sub(r"<[^>]+>", " ", fetched.text)
                ctx.store.put(url, plain)
                documents.append(Document(url=url, page_type=page_type_of(url, sections), text=plain[:60000]))
    return documents
