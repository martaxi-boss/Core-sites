"""Compare finalized property-level Search Console observations privately.

Page-aggregated observations are not interchangeable with property totals.
No API calls, synthetic query rows, or automatic publishing.
"""
from __future__ import annotations

from datetime import date
import json
import math
from pathlib import Path
import re
from urllib.parse import urlsplit

from .gsc import country_key, validate_windows


MAX_BYTES = 128_000


def _day(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Invalid ISO date")
    return value


def _counts(raw):
    clicks, impressions = raw["clicks"], raw["impressions"]
    if (type(clicks) is not int or type(impressions) is not int
            or not 0 <= clicks <= impressions):
        raise ValueError("Invalid counts")
    return {"clicks": clicks, "impressions": impressions}


def _scope(raw, site):
    search_type, country, device = (raw[key] for key in ("search_type", "country", "device"))
    if search_type not in {"web", "image", "video", "news"}:
        raise ValueError("Unsupported property aggregation search type")
    if not isinstance(country, str) or not re.fullmatch(r"all|[a-z]{3}", country):
        raise ValueError("Explicit country scope required")
    if device not in {"all", "desktop", "mobile", "tablet"}:
        raise ValueError("Explicit device scope required")
    if site.get("gsc_country") and country_key(site["gsc_country"]) != country:
        raise ValueError("Country scope differs from consumer profile")
    return {"search_type": search_type, "country": country, "device": device}


def _period(raw, finalized, scope):
    start, end = raw["window"].split(":")
    _day(start)
    _day(end)
    if start > end or end > finalized:
        raise ValueError("Period is incomplete or reversed")
    if raw["aggregation"] != "byProperty" or raw["scope"] != scope:
        raise ValueError("Property aggregation and identical explicit scope required")
    totals = _counts(raw["metrics"])
    position = raw["metrics"]["position"]
    impressions = totals["impressions"]
    if impressions:
        if (type(position) not in (int, float) or not math.isfinite(position)
                or position < 1):
            raise ValueError("Invalid observed average position")
    elif position is not None:
        raise ValueError("No position without impressions")
    totals["position"] = position
    totals["ctr_percent"] = round(100 * totals["clicks"] / impressions, 4) if impressions else None
    separate = {}
    for key, aggregation in (("page_rows_sum", "byPage"), ("daily_property_sum", "byProperty")):
        if key not in raw:
            continue
        observation = raw[key]
        if (observation["aggregation"] != aggregation or observation["scope"] != scope
                or observation["window"] != raw["window"]):
            raise ValueError("Breakdown scope or aggregation mismatch")
        counts = _counts(observation)
        delta = {metric: counts[metric] - totals[metric] for metric in counts}
        separate[key] = {
            "aggregation": aggregation, "counts": counts, "difference_from_property": delta,
            "interpretation": (
                "Page row sum is not a property total and can differ by aggregation or coverage."
                if key == "page_rows_sum" else
                "Check completeness or export consistency if the daily property sum differs."
            ),
        }
    return {"window": raw["window"], "totals": totals, "separate_observations": separate}


def load_property_performance(path: Path, site: dict) -> dict:
    """Strictly project owner-declared, comparable, finalized 7/28-day windows."""
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Property performance file empty or too large")
    raw = json.loads(data)
    domain = (urlsplit(site["home"]).hostname or "").removeprefix("www.")
    expected = site.get("gsc_property", "sc-domain:" + domain)
    if (type(raw.get("schema_version")) is not int or raw["schema_version"] != 1
            or raw["site"] != site["id"] or raw["property"] != expected
            or raw["source"] != "owner_search_console_property_performance"):
        raise ValueError("Property, site or evidence schema mismatch")
    captured, finalized = _day(raw["captured_on"]), _day(raw["finalized_through"])
    if finalized > captured:
        raise ValueError("Finalized data cannot postdate capture")
    scope = _scope(raw["scope"], site)
    current = _period(raw["current"], finalized, scope)
    previous = _period(raw["previous"], finalized, scope)
    days = validate_windows(current["window"], previous["window"])
    now, old = current["totals"], previous["totals"]
    delta = {key: now[key] - old[key] for key in ("clicks", "impressions")}
    for key in ("clicks", "impressions"):
        delta[key + "_percent"] = round(100 * delta[key] / old[key], 4) if old[key] else None
    for key in ("ctr_percent", "position"):
        delta[key + "_change"] = (
            round(now[key] - old[key], 4) if now[key] is not None and old[key] is not None else None
        )
    return {
        "schema_version": 1, "site": site["id"], "property": expected,
        "source": raw["source"], "captured_on": captured, "finalized_through": finalized,
        "scope": scope, "days_per_window": days, "current": current, "previous": previous,
        "change": delta,
        "limitations": [
            "Owner-declared filters and finalization; no live API or index inspection.",
            "Property totals are authoritative for this scope; never substitute page or query row sums.",
            "Missing breakdowns are unknown; zero previous denominator has no percentage change.",
            "Position change below zero is higher observed position, not proof of causal SEO impact.",
            "Search clicks do not establish unique visitors, affiliate clicks, orders or revenue.",
        ],
    }
