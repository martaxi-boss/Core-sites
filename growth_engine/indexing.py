"""Private reconciliation of owner-observed Search Console indexing examples.

Example URLs are not a complete coverage export. The current public audit is
used only to compare exact URL membership, never to infer Google's live state.
"""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from urllib.parse import urlsplit

from .profiles import root_slash


def _day(value: str) -> date:
    if not isinstance(value, str):
        raise ValueError("An ISO date is required")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("An ISO date is required")
    return parsed


def _count(value: int) -> int:
    if type(value) is not int or value < 0:
        raise ValueError("Invalid count")
    return value


def review_indexing(path: Path, site: dict, audit: dict) -> dict:
    """Compare a bounded private GSC example snapshot with a complete audit."""
    if path.stat().st_size > 1_000_000:
        raise ValueError("Indexing evidence exceeds size limit")
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    home = urlsplit(site["home"])
    domain = (home.hostname or "").removeprefix("www.")
    expected_property = site.get("gsc_property", "sc-domain:" + domain)
    if (raw.get("schema_version") != 1 or raw.get("site") != site["id"]
            or raw.get("property") != expected_property
            or raw.get("source") != "owner_search_console_indexing_examples"):
        raise ValueError("Indexing evidence scope mismatch")
    captured, updated = _day(raw["captured_on"]), _day(raw["updated_on"])
    if updated > captured:
        raise ValueError("Indexing update is after capture")
    changed = _day(raw["site_changed_on"]) if raw.get("site_changed_on") else None
    if changed and changed > captured:
        raise ValueError("Site change is after capture")
    signals = audit.get("page_signals", [])
    if (audit.get("site") != site["id"] or audit.get("partial_scan") is not False
            or not isinstance(signals, list)):
        raise ValueError("Complete matching public audit required")
    current = {root_slash(row.get("url")) for row in signals if isinstance(row, dict)
               and isinstance(row.get("url"), str)}
    if (None in current or len(current) != len(signals)
            or audit.get("pages_scanned") != len(current)
            or audit.get("sitemap_urls") != len(current)):
        raise ValueError("Public audit URL set is incomplete")
    groups = raw.get("groups")
    if not isinstance(groups, list) or not 1 <= len(groups) <= 25:
        raise ValueError("Bounded indexing groups required")
    seen: set[str] = set()
    summaries = []
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("Invalid indexing group")
        reason = group.get("reason")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 160:
            raise ValueError("Invalid indexing reason")
        reported = _count(group.get("reported_count"))
        examples = group.get("example_urls")
        if not isinstance(examples, list) or len(examples) > 1000 or len(examples) > reported:
            raise ValueError("Examples must be a bounded subset of the reported count")
        normalized = []
        for url in examples:
            if not isinstance(url, str) or len(url) > 2048:
                raise ValueError("Invalid example URL")
            parsed = urlsplit(url)
            if (parsed.scheme != "https" or parsed.netloc != home.netloc
                    or parsed.query or parsed.fragment or (parsed.path and not parsed.path.startswith("/"))):
                raise ValueError("Foreign, noncanonical or duplicated example URL")
            canonical = root_slash(url)
            if canonical in seen:
                raise ValueError("Duplicated example URL")
            seen.add(canonical)
            normalized.append(canonical)
        matching = sorted(set(normalized) & current)
        outside = sorted(set(normalized) - current)
        summaries.append({
            "reason_owner_observed": reason.strip(), "reported_count": reported,
            "examples_shown": len(examples), "in_current_sitemap": matching,
            "outside_current_sitemap": outside,
        })
    relation = ("predates_site_change" if changed and updated < changed
                else "on_or_after_site_change" if changed else "site_change_not_supplied")
    return {
        "source": raw["source"], "captured_on": captured.isoformat(),
        "updated_on": updated.isoformat(),
        "site_changed_on": changed.isoformat() if changed else None,
        "snapshot_relation": relation, "examples_shown": len(seen),
        "in_current_sitemap": sum(len(x["in_current_sitemap"]) for x in summaries),
        "outside_current_sitemap": sum(len(x["outside_current_sitemap"]) for x in summaries),
        "groups": summaries,
        "limitations": [
            "Search Console example lists may be incomplete; reported counts are not current sitemap counts.",
            "Outside the current sitemap means historical or otherwise excluded, not automatically an error to delete.",
            "A dated indexing report is not a live URL inspection or proof of a current technical block.",
            "No automatic validation requests, redirects, content changes or deployments.",
        ],
    }
