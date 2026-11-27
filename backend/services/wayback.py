import json
import re
from collections import Counter
from typing import Any

import httpx

from cache import cache
from config import settings

CDX = "https://web.archive.org/cdx/search/cdx"
ARCHIVE_URL = re.compile(r"^https?://web\.archive\.org/web/(\d+)[a-z_]*/(https?://.+)$")

http = httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": settings.user_agent})


def snapshot_url(timestamp: str, url: str) -> str:
    return f"https://web.archive.org/web/{timestamp}/{url}"


def playable(url: str) -> str:
    archived = ARCHIVE_URL.match(url)
    return f"https://web.archive.org/web/{archived.group(1)}if_/{archived.group(2)}" if archived else url


class WaybackService:
    def cdx(self, params: dict[str, Any]) -> list[list[str]]:
        def load() -> list[list[str]] | None:
            try:
                response = http.get(CDX, params={"output": "json", **params})
                rows = json.loads(response.text) if response.status_code == 200 and response.text.strip() else []
                return rows[1:] if rows else []
            except (httpx.HTTPError, json.JSONDecodeError):
                return None

        rows, _ = cache.remember("wayback-cdx", params, load)
        return rows or []

    def history(self, domain: str) -> dict[str, Any] | None:
        first = self.cdx({"url": domain, "limit": 1, "fl": "timestamp,original,statuscode"})
        if not first:
            return None
        months = self.cdx(
            {
                "url": domain,
                "fl": "timestamp",
                "collapse": "timestamp:6",
                "filter": "statuscode:200",
                "limit": 600,
            }
        )
        per_year = Counter(row[0][:4] for row in months if row)
        timestamp, original = first[0][0], first[0][1]
        latest = months[-1][0] if months else timestamp
        return {
            "first_timestamp": timestamp,
            "first_url": snapshot_url(timestamp, original),
            "latest_url": snapshot_url(latest, original),
            "months_per_year": dict(sorted(per_year.items())),
            "record": json.dumps({"first": first[0], "months_per_year": per_year}),
        }

    def yearly(self, domain: str) -> list[dict[str, str]]:
        rows = self.cdx(
            {"url": domain, "fl": "timestamp,original", "collapse": "timestamp:4", "filter": "statuscode:200", "limit": 40}
        )
        return [{"year": row[0][:4], "url": snapshot_url(row[0], row[1])} for row in rows if len(row) > 1]

    def available(self, url: str) -> str | None:
        def load() -> dict[str, Any] | None:
            try:
                response = http.get("https://archive.org/wayback/available", params={"url": url})
                return response.json() if response.status_code == 200 else {}
            except (httpx.HTTPError, ValueError):
                return None

        data, _ = cache.remember("wayback-available", url, load)
        closest = ((data or {}).get("archived_snapshots") or {}).get("closest") or {}
        return closest.get("url") if closest.get("available") else None

    def save(self, url: str) -> str | None:
        def load() -> dict[str, Any] | None:
            try:
                response = http.get(f"https://web.archive.org/save/{url}", timeout=35)
                location = response.headers.get("content-location")
                if location:
                    return {"url": f"https://web.archive.org{location}"}
                if response.status_code == 200 and "/web/" in str(response.url):
                    return {"url": str(response.url)}
                return None
            except httpx.HTTPError:
                return None

        data, _ = cache.remember("wayback-save", url, load)
        return (data or {}).get("url")
