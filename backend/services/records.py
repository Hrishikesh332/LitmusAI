import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx

from cache import cache
from config import settings

http = httpx.Client(
    timeout=25,
    follow_redirects=True,
    headers={"User-Agent": settings.user_agent, "Accept": "application/json"},
)


def load_json(url: str, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None) -> Any:
    try:
        response = http.get(url, params=params, headers=headers)
    except httpx.HTTPError:
        return None
    if response.status_code == 404:
        return {}
    if response.status_code != 200:
        return None
    try:
        return response.json()
    except ValueError:
        return None


def remembered(namespace: str, url: str, params: dict[str, Any] | None = None) -> Any:
    value, _ = cache.remember(namespace, {"url": url, "params": params}, lambda: load_json(url, params))
    return value


class RecordsService:
    def rdap(self, domain: str) -> dict[str, Any] | None:
        url = f"https://rdap.org/domain/{domain}"
        data = remembered("rdap", url)
        if not data:
            return None
        events = {event.get("eventAction"): event.get("eventDate") for event in data.get("events", [])}
        registrar = ""
        for entity in data.get("entities", []):
            if "registrar" in entity.get("roles", []):
                vcard = (entity.get("vcardArray") or [None, []])[1]
                registrar = next((item[3] for item in vcard if item and item[0] == "fn"), "")
        return {
            "url": url,
            "created": events.get("registration"),
            "updated": events.get("last changed"),
            "registrar": registrar,
            "record": json.dumps({"events": data.get("events", []), "registrar": registrar}),
        }

    def certificates(self, domain: str) -> dict[str, Any] | None:
        url = f"https://crt.sh/?q={domain}"
        rows = remembered("crtsh", "https://crt.sh/", {"q": f"%.{domain}", "output": "json"})
        if not isinstance(rows, list) or not rows:
            return None
        names: set[str] = set()
        first_seen = None
        for row in rows:
            for name in str(row.get("name_value", "")).splitlines():
                name = name.strip().lower().lstrip("*.")
                if name.endswith(domain):
                    names.add(name)
            seen = row.get("not_before")
            if seen and (first_seen is None or seen < first_seen):
                first_seen = seen
        return {
            "url": url,
            "first_seen": first_seen,
            "subdomains": sorted(names)[:400],
            "record": json.dumps({"first_seen": first_seen, "subdomains": sorted(names)[:400]}),
        }

    def breaches(self, domain: str) -> list[dict[str, Any]]:
        data = remembered("hibp", "https://haveibeenpwned.com/api/v3/breaches", {"domain": domain})
        if not isinstance(data, list):
            return []
        return [
            {
                "name": item.get("Name", ""),
                "title": item.get("Title", ""),
                "date": item.get("BreachDate", ""),
                "count": item.get("PwnCount", 0),
                "classes": item.get("DataClasses", []),
                "url": f"https://haveibeenpwned.com/PwnedWebsites#{item.get('Name', '')}",
                "record": json.dumps(item),
            }
            for item in data
        ]

    def vulnerabilities(self, vendor: str, name: str) -> list[dict[str, Any]]:
        since = (datetime.now(UTC) - timedelta(days=720)).strftime("%Y-%m-%d")
        data = remembered(
            "nvd",
            "https://services.nvd.nist.gov/rest/json/cves/2.0",
            {"virtualMatchString": f"cpe:2.3:*:{vendor.lower()}", "cvssV3Severity": "CRITICAL", "resultsPerPage": 50},
        )
        found = []
        for item in (data or {}).get("vulnerabilities", []):
            cve = item.get("cve", {})
            description = next((d.get("value", "") for d in cve.get("descriptions", []) if d.get("lang") == "en"), "")
            if name.lower() not in description.lower() or cve.get("published", "") < since:
                continue
            found.append(
                {
                    "id": cve.get("id", ""),
                    "published": cve.get("published", ""),
                    "description": description,
                    "url": f"https://nvd.nist.gov/vuln/detail/{cve.get('id', '')}",
                    "record": description,
                }
            )
        return found

    def github(self, owner: str) -> dict[str, Any] | None:
        profile = remembered("github", f"https://api.github.com/users/{owner}")
        if not profile:
            return None
        repos = remembered("github", f"https://api.github.com/users/{owner}/repos", {"sort": "pushed", "per_page": 5})
        pushed = [repo.get("pushed_at") for repo in repos or [] if repo.get("pushed_at")]
        return {
            "url": profile.get("html_url", f"https://github.com/{owner}"),
            "created": profile.get("created_at"),
            "public_repos": profile.get("public_repos", 0),
            "last_push": max(pushed) if pushed else None,
            "record": json.dumps({"created_at": profile.get("created_at"), "pushed_at": pushed}),
        }

    def apps(self, name: str, domain: str) -> list[dict[str, Any]]:
        data = remembered("itunes", "https://itunes.apple.com/search", {"term": name, "entity": "software", "limit": 10})
        matches = []
        for item in (data or {}).get("results", []):
            seller = (item.get("sellerUrl") or "").lower()
            if domain not in seller:
                continue
            matches.append(
                {
                    "name": item.get("trackName", ""),
                    "url": item.get("trackViewUrl", ""),
                    "released": item.get("currentVersionReleaseDate", ""),
                    "ratings": item.get("userRatingCount", 0),
                    "record": json.dumps(
                        {"released": item.get("currentVersionReleaseDate"), "ratings": item.get("userRatingCount")}
                    ),
                }
            )
        return matches

    def txt_records(self, name: str) -> dict[str, Any]:
        url = f"https://dns.google/resolve?name={quote(name)}&type=TXT"
        data = remembered("dns", "https://dns.google/resolve", {"name": name, "type": "TXT"}) or {}
        answers = [str(answer.get("data", "")).strip('"') for answer in data.get("Answer", []) or []]
        return {"url": url, "records": answers, "record": json.dumps(answers)}

    def package(self, registry: str, name: str) -> dict[str, Any] | None:
        if registry == "npm":
            data = remembered("npm", f"https://registry.npmjs.org/{name}")
            if not data or "time" not in data:
                return None
            times = {key: value for key, value in data["time"].items() if key not in ("created", "modified")}
            latest = max(times.values()) if times else data["time"].get("modified")
            return {
                "url": f"https://www.npmjs.com/package/{name}",
                "latest": latest,
                "versions": len(times),
                "record": json.dumps({"latest": latest, "versions": len(times)}),
            }
        data = remembered("pypi", f"https://pypi.org/pypi/{name}/json")
        if not data or "releases" not in data:
            return None
        uploads = [file.get("upload_time_iso_8601") for files in data["releases"].values() for file in files]
        uploads = [stamp for stamp in uploads if stamp]
        latest = max(uploads) if uploads else None
        return {
            "url": f"https://pypi.org/project/{name}/",
            "latest": latest,
            "versions": len(data["releases"]),
            "record": json.dumps({"latest": latest, "versions": len(data["releases"])}),
        }

    def end_of_life(self, product: str, version: str) -> dict[str, Any] | None:
        rows = remembered("endoflife", f"https://endoflife.date/api/{product}.json")
        if not isinstance(rows, list) or not version:
            return None
        parts = version.split(".")
        wanted = [".".join(parts[:2]), parts[0]]
        row = next((item for cycle in wanted for item in rows if str(item.get("cycle")) == cycle), None)
        if not row:
            return None
        eol = row.get("eol")
        today = datetime.now(UTC).date().isoformat()
        ended = eol is True or (isinstance(eol, str) and eol <= today)
        line = f"{product} {row.get('cycle')}: eol {eol}, latest {row.get('latest')}"
        return {
            "url": f"https://endoflife.date/{product}",
            "cycle": str(row.get("cycle")),
            "eol": eol,
            "ended": ended,
            "latest": row.get("latest"),
            "line": line,
            "record": f"{line}\n{json.dumps(row)}",
        }
