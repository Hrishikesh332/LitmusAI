from typing import Any, Literal

from pydantic import BaseModel, Field

from agent.context import NOT_EVIDENCE, Context, host_of, quote_found
from agent.recipes import TIER_OF, SourceType
from config import settings
from models import AxisName, Check, CompanyProfile, Lens, Link, Signal, Source
from services.claude import prompt, text_block


class FoundSignal(BaseModel):
    statement: str
    axis: AxisName
    lens: Lens
    direction: Literal[1, -1]
    source_type: SourceType
    strength: int = Field(ge=1, le=3)
    source_url: str
    quote: str


class Investigation(BaseModel):
    signals: list[FoundSignal] = Field(default_factory=list)


def investigate(ctx: Context, profile: CompanyProfile, signals: list[Signal]) -> list[Signal]:
    open_items = [
        signal
        for signal in signals
        if signal.status in ("contradicted", "unverified") or (signal.axis == "trust" and signal.direction < 0)
    ]
    if not open_items:
        return []
    ctx.status("Investigating the open questions")
    seen: dict[str, str] = {}

    def search(arguments: dict[str, Any]) -> str:
        check_id = ctx.next_id("investigate:")
        title = f"Digging deeper: {arguments['query']}"
        ctx.report(Check(id=check_id, step="verify", title=title, state="searching", queries=[arguments["query"]]))
        results = ctx.tavily.search(
            arguments["query"],
            priority=2,
            depth="advanced" if arguments.get("deep") else "basic",
            include_domains=arguments.get("include_domains") or None,
            exclude_domains=arguments.get("exclude_domains") or None,
            topic=arguments.get("topic") or None,
        )
        results = [result for result in results if not host_of(result.get("url", "")).endswith(NOT_EVIDENCE)]
        lines = []
        for result in results[:5]:
            text = result.get("raw_content") or result.get("content") or ""
            ctx.store.put(result["url"], text)
            seen[result["url"]] = result.get("title", "")
            lines.append(f"URL: {result['url']}\nTitle: {result.get('title', '')}\n{text[:1500]}")
        links = [Link(url=result["url"], title=result.get("title", ""), favicon=result.get("favicon")) for result in results[:5]]
        ctx.report(
            Check(
                id=check_id,
                step="verify",
                title=title,
                state="done" if links else "unverified",
                queries=[arguments["query"]],
                sources=links,
                outcome=f"{len(links)} sources read" if links else "Nothing found",
            )
        )
        return "\n\n".join(lines) or "No results."

    def extract(arguments: dict[str, Any]) -> str:
        response = ctx.tavily.extract([arguments["url"]], priority=2)
        for item in response.get("results", []):
            ctx.store.put(item["url"], item.get("raw_content", ""))
            seen[item["url"]] = item.get("title", "")
            return (item.get("raw_content") or "")[:6000]
        return "Could not extract that page."

    def archive(arguments: dict[str, Any]) -> str:
        history = ctx.wayback.history(arguments["domain"])
        if not history:
            return "No archived copies found."
        ctx.store.put(history["first_url"], history["record"])
        seen[history["first_url"]] = "Wayback Machine"
        return f"First archived copy: {history['first_url']} (timestamp {history['first_timestamp']}). Captured months per year: {history['months_per_year']}"

    tools = [
        {
            "name": "search",
            "description": "Search the web through Tavily. Use quotes for exact names. Returns up to 5 results with text.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "include_domains": {"type": "array", "items": {"type": "string"}},
                    "exclude_domains": {"type": "array", "items": {"type": "string"}},
                    "topic": {"type": "string", "enum": ["general", "news"]},
                    "deep": {"type": "boolean"},
                },
                "required": ["query"],
            },
        },
        {
            "name": "extract",
            "description": "Read the full text of one web page.",
            "input_schema": {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
        },
        {
            "name": "archive",
            "description": "Look up the Wayback Machine history of a domain: first archived copy and activity per year.",
            "input_schema": {"type": "object", "properties": {"domain": {"type": "string"}}, "required": ["domain"]},
        },
    ]
    ledger = "\n".join(f"{signal.id} | {signal.status} | {signal.axis} | {signal.statement}" for signal in open_items[:20])
    company = f"{profile.name} (legal name: {profile.legal_name or 'unknown'}, website: {ctx.domain}, city: {profile.city or 'unknown'})"
    output = ctx.claude.tool_loop(
        "investigate",
        Investigation,
        prompt("investigate"),
        [text_block(f"Company under review: {company}\n\nOpen questions:\n{ledger}")],
        tools,
        {"search": search, "extract": extract, "archive": archive},
        max_calls=settings.investigator_max_calls,
    )
    found = []
    for item in output.signals[:8]:
        if item.source_url not in seen or not quote_found(item.quote, ctx.store.get(item.source_url)):
            continue
        tier = "T0" if ctx.owned_by_vendor(item.source_url) else TIER_OF[item.source_type]
        found.append(
            Signal(
                id=ctx.next_id("S"),
                statement=item.statement,
                axis=item.axis,
                direction=item.direction,
                tier=tier,
                weight=item.strength,
                status="confirmed" if item.direction > 0 or item.axis == "trust" else "contradicted",
                sources=[Source(url=item.source_url, title=seen[item.source_url], quote=item.quote, kind="search")],
                lens=item.lens,
            )
        )
    return found
