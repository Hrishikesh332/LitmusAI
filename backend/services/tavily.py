import math
import threading
from collections.abc import Callable
from typing import Any

from tavily import (
    InvalidAPIKeyError,
    MissingAPIKeyError,
    TavilyClient,
    UsageLimitExceededError,
)

from cache import cache
from config import settings
from runs import Tally

PR_WIRES = [
    "prnewswire.com",
    "businesswire.com",
    "einpresswire.com",
    "globenewswire.com",
    "openpr.de",
    "openpr.com",
    "presseportal.de",
    "pressebox.de",
    "accesswire.com",
]

PRIORITY_SHARE = {1: 1.0, 2: 0.85, 3: 0.7}

gate = threading.Semaphore(settings.tavily_concurrency)


class TavilyUnavailable(Exception):
    pass


class TavilyService:
    def __init__(self, tally: Tally, checkpoint: Callable[[], None] = lambda: None) -> None:
        self.checkpoint = checkpoint
        self.client = TavilyClient(api_key=settings.tavily_api_key or None)
        self.tally = tally
        self.lock = threading.Lock()
        self.reserved = 0.0

    def reserve(self, estimate: float, priority: int) -> bool:
        limit = settings.tavily_credit_cap * PRIORITY_SHARE.get(priority, 0.7)
        with self.lock:
            if self.tally.value("tavily_credits") + self.reserved + estimate > limit:
                return False
            self.reserved += estimate
            return True

    def settle(self, estimate: float, spent: float) -> None:
        with self.lock:
            self.reserved -= estimate
        self.tally.add("tavily_credits", spent)

    def call(self, endpoint: str, estimate: float, priority: int, params: dict[str, Any]) -> dict[str, Any]:
        self.checkpoint()
        key = {"endpoint": endpoint, **params}
        cached = cache.get("tavily", key)
        if cached is not None:
            return cached
        if not self.reserve(estimate, priority):
            return {"skipped": True, "results": []}
        try:
            with gate:
                self.checkpoint()
                response = getattr(self.client, endpoint)(**params)
        except (InvalidAPIKeyError, MissingAPIKeyError) as error:
            self.settle(estimate, 0)
            raise TavilyUnavailable(f"Tavily rejected the API key: {error}") from error
        except UsageLimitExceededError as error:
            self.settle(estimate, 0)
            raise TavilyUnavailable(f"Tavily credits are used up: {error}") from error
        except Exception as error:
            self.settle(estimate, 0)
            return {"error": str(error), "results": []}
        spent = (response.get("usage") or {}).get("credits", estimate)
        self.settle(estimate, float(spent))
        cache.put("tavily", key, response)
        return response

    def search(
        self,
        query: str,
        priority: int = 2,
        depth: str = "basic",
        raw: bool = True,
        max_results: int = 5,
        **params: Any,
    ) -> list[dict[str, Any]]:
        request = {
            "query": query,
            "search_depth": depth,
            "auto_parameters": False,
            "include_answer": False,
            "include_usage": True,
            "include_favicon": True,
            "max_results": max_results,
            **({"include_raw_content": "markdown"} if raw else {}),
            **{name: value for name, value in params.items() if value is not None},
        }
        estimate = 2 if depth == "advanced" else 1
        return self.call("search", estimate, priority, request).get("results", [])

    def extract(self, urls: list[str], priority: int = 1, depth: str = "basic", **params: Any) -> dict[str, Any]:
        if not urls:
            return {"results": [], "failed_results": []}
        request = {
            "urls": urls[:20],
            "extract_depth": depth,
            "format": "markdown",
            "include_usage": True,
            "include_favicon": True,
            **{name: value for name, value in params.items() if value is not None},
        }
        estimate = math.ceil(len(request["urls"]) / 5) * (2 if depth == "advanced" else 1)
        return self.call("extract", estimate, priority, request)

    def map(self, url: str, priority: int = 1, limit: int = 150, **params: Any) -> list[str]:
        request = {
            "url": url,
            "max_depth": params.pop("max_depth", 2),
            "max_breadth": params.pop("max_breadth", 40),
            "limit": limit,
            "include_usage": True,
            **{name: value for name, value in params.items() if value is not None},
        }
        estimate = math.ceil(limit / 10)
        return self.call("map", estimate, priority, request).get("results", [])
