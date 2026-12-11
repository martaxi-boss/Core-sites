"""Validate owner-supplied aggregate Search Console observations locally.

An aggregate screenshot is not a joint query/page export. Never fabricate rows
or forward private baseline observations into public reports.
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit

from .profiles import sitemap_policy


def _count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Invalid count")
    return value


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Invalid ISO date")
    return value


def load_baseline(path: Path, site: dict) -> dict:
    """Return a strictly projected private snapshot, with no synthetic GSC rows."""
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    host = urlsplit(site["home"]).hostname or ""
    domain = host.removeprefix("www.")
    property_name = site.get("gsc_property", "sc-domain:" + domain)
    primary, txt, aliases, advertised = sitemap_policy(site)
    endpoints = {"xml": advertised}
    if txt is not None:
        endpoints["txt"] = txt
    if (raw.get("schema_version") != 1 or raw.get("site") != site["id"]
            or raw.get("property") != property_name
            or raw.get("source") != "owner_search_console_screenshots"):
        raise ValueError("Baseline schema, property or site mismatch")
    captured = _day(raw["captured_on"])
    perf, idx = raw["performance"], raw["indexing"]
    clicks, impressions = _count(perf["clicks"]), _count(perf["impressions"])
    if clicks > impressions:
        raise ValueError("Invalid performance counts")
    period = perf["period_label"]
    if period not in {"24 hours", "7 days", "28 days", "3 months"}:
        raise ValueError("Unsupported screenshot period")
    queries = perf.get("observed_queries", [])
    if not isinstance(queries, list) or len(queries) > 100 or any(
            not isinstance(q, str) or not q.strip() or len(q) > 500 for q in queries):
        raise ValueError("Invalid query observations")
    indexed, excluded = _count(idx["indexed"]), _count(idx["not_indexed"])
    idx_day = _day(idx["updated_on"])
    if idx_day > captured or idx["sitemap"] not in [primary, *aliases, txt]:
        raise ValueError("Indexing scope mismatch")
    sitemaps = {}
    for kind, url in endpoints.items():
        entry = raw["sitemaps"][kind]
        observed_on = _day(entry["last_reported_read"])
        status = entry["status"]
        if observed_on > captured or status not in {"success", "could_not_fetch"}:
            raise ValueError("Invalid sitemap observation")
        sitemaps[kind] = {"url": url,
                          "status": status, "last_reported_read": observed_on,
                          "discovered": _count(entry["discovered"])}
    total = indexed + excluded
    return {
        "schema_version": 1, "site": site["id"], "property": raw["property"],
        "source": raw["source"], "captured_on": captured,
        "performance": {"period_label": period, "clicks": clicks,
                        "impressions": impressions,
                        "ctr_percent": round(100 * clicks / impressions, 4) if impressions else None,
                        "observed_queries": list(dict.fromkeys(queries)),
                        "average_position": None},
        "indexing": {"sitemap": idx["sitemap"], "updated_on": idx_day,
                     "indexed": indexed, "not_indexed": excluded,
                     "coverage_percent": round(100 * indexed / total, 4) if total else None},
        "sitemaps": sitemaps,
        "limitations": [
            "Aggregate screenshot and unquantified query names only.",
            "No joint page/query rows, market attribution or ranking positions supplied by this baseline.",
            "Do not infer missing query metrics, compare unequal periods or turn observations into GscRow objects.",
            "Sitemap index coverage is dated, not a live Google index guarantee.",
        ],
    }
