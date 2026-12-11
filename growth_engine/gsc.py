"""Read-only import of a *joint page + query* Search Console CSV export.

Not an API client. Actual GSC data must be exported with both dimensions.
Never save CSVs, credentials or search-query reports to a public GitHub repository.
"""
from __future__ import annotations

import csv
from datetime import date
import math
from dataclasses import dataclass
from io import StringIO
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class GscRow:
    page: str
    query: str
    clicks: int
    impressions: int
    position: float
    country: str | None = None


def number(value: str) -> float:
    raw = str(value).strip().replace("\u00a0", "").replace(" ", "").replace("%", "")
    if not raw:
        raise ValueError("Empty Search Console metric")
    if "," in raw and "." in raw:
        raw = raw.replace(".", "").replace(",", ".") if raw.rfind(",") > raw.rfind(".") else raw.replace(",", "")
    elif "," in raw:
        raw = raw.replace(",", ".")
    return float(raw)


def column_name(key: str) -> str:
    key = (key or "").lstrip("\ufeff").strip().casefold()
    return {
        "pages": "page", "page": "page", "top pages": "page", "página": "page", "páginas": "page",
        "query": "query", "queries": "query", "top queries": "query", "consulta": "query",
        "consultas": "query", "pesquisa": "query",
        "clicks": "clicks", "cliques": "clicks",
        "impressions": "impressions", "impressões": "impressions",
        "position": "position", "posição": "position",
        "country": "country", "país": "country",
    }.get(key, key)


def country_key(value: str | None) -> str:
    key = (value or "").strip().casefold()
    if key in {"pt", "prt", "portugal"}:
        return "prt"
    if key in {"es", "esp", "spain", "españa", "espanha"}:
        return "esp"
    return key


def load_csv(path: Path, hostname: str, country_filter: str | None = None) -> tuple[list[GscRow], dict]:
    """Return validated rows and import diagnostics; never claim complete GSC coverage."""
    data = path.read_text(encoding="utf-8-sig")
    if not data.strip():
        raise ValueError("Search Console CSV is empty")
    try:
        dialect = csv.Sniffer().sniff(data[:2048], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(StringIO(data), dialect=dialect)
    header = [column_name(col) for col in (reader.fieldnames or [])]
    required = {"page", "query", "clicks", "impressions", "position"}
    missing = required.difference(header)
    if missing:
        raise ValueError("Joint page+query CSV required; missing: " + ", ".join(sorted(missing)))
    if country_filter and "country" not in header:
        raise ValueError("A country filter requires a Country column in the joint export")
    result: list[GscRow] = []
    dropped = 0
    for raw in reader:
        fields = {column_name(k): (v or "").strip() for k, v in raw.items() if k is not None}
        try:
            page = fields["page"].strip()
            p = urlsplit(page)
            if p.scheme != "https" or (p.hostname or "").casefold() != hostname.casefold():
                dropped += 1
                continue
            if p.username or p.password or p.port not in (None, 443):
                dropped += 1
                continue
            query = fields["query"].strip()
            if not query:
                dropped += 1
                continue
            country = fields.get("country") or None
            if country_filter and (not country or country_key(country) != country_key(country_filter)):
                dropped += 1
                continue
            clicks_f, impressions_f = number(fields["clicks"]), number(fields["impressions"])
            position = number(fields["position"])
            if not all(math.isfinite(x) for x in (clicks_f, impressions_f, position)):
                dropped += 1
                continue
            clicks, impressions = int(clicks_f), int(impressions_f)
            if (clicks_f != clicks or impressions_f != impressions or
                    impressions <= 0 or clicks < 0 or clicks > impressions or not 1 <= position <= 1000):
                dropped += 1
                continue
            clean_page = "https://" + p.netloc.lower() + (p.path or "/")
            result.append(GscRow(clean_page, query, clicks, impressions, position, country))
        except (ValueError, KeyError, TypeError):
            dropped += 1
    return result, {
        "source": "user-supplied Search Console joint page+query CSV",
        "rows_accepted": len(result), "rows_rejected": dropped,
        "warning": "Export may omit low-volume/anonymized queries and does not establish full index coverage.",
    }


def _row_key(row: GscRow) -> tuple[str, str, str]:
    return row.page, row.query.strip(), country_key(row.country)


def _unambiguous_rows(rows: list[GscRow]) -> dict[tuple[str, str, str], GscRow]:
    """Collapse exact repeated observations; exclude contradictory dimensions.

    Additional hidden dimensions (e.g. devices) cannot safely be summed here.
    """
    grouped: dict[tuple[str, str, str], GscRow] = {}
    ambiguous = set()
    for row in rows:
        key = _row_key(row)
        old = grouped.get(key)
        if old is not None and (old.clicks, old.impressions, old.position) != (
                row.clicks, row.impressions, row.position):
            ambiguous.add(key)
        else:
            grouped.setdefault(key, row)
    return {key: row for key, row in grouped.items() if key not in ambiguous}


def page_opportunities(rows: list[GscRow], sample_pages: set[str], limit: int = 5,
                       *, early_stage: bool = False) -> list[dict]:
    """Select bounded review proposals, never estimates of future rankings.

    Early signals are explicitly provisional: no CTR judgement on tiny samples.
    The original established threshold remains the default for other sites.
    """
    if limit <= 0:
        return []
    by_page: dict[str, list[dict]] = {}
    for item in _unambiguous_rows(rows).values():
        if item.page not in sample_pages or item.impressions <= 0:
            continue
        ctr = item.clicks / item.impressions
        established = item.impressions >= 20 and 2 <= item.position <= 35 and ctr < 0.03
        early = early_stage and item.clicks == 0 and (
            (item.impressions >= 5 and 4 <= item.position <= 30)
            or (item.impressions >= 10 and 30 < item.position <= 80)
        )
        if not (established or early):
            continue
        signal = "established" if established else "early_signal"
        reason = ("Pesquisa observada com impressões e CTR baixo; avaliar intenção, título e conteúdo"
                  if established else
                  "Sinal inicial de procura; amostra limitada, confirmar com novos dados antes de editar")
        by_page.setdefault(item.page, []).append({
            "page": item.page, "query": item.query, "impressions": item.impressions,
            "clicks": item.clicks, "position": round(item.position, 1),
            "ctr": round(ctr, 4), "signal": signal, "reason": reason,
            "evidence": "observed GSC export row; not a measured ranking uplift",
        })
    def order(item):
        return (item["signal"] != "established", -item["impressions"],
                item["position"], item["page"], item["query"])
    selected = []
    for candidates in by_page.values():
        selected.extend(sorted(candidates, key=order)[:2])
    return sorted(selected, key=order)[:limit]


def query_overlaps(rows: list[GscRow], sample_pages: set[str], limit: int = 5,
                   site: dict | None = None) -> list[dict]:
    """Private same-locale/country review hints, not proof of cannibalization."""
    from .profiles import locale_for
    groups = {}
    for (page, query, market), row in _unambiguous_rows(rows).items():
        if not market or page not in sample_pages or row.impressions < 5 or not 1 <= row.position <= 80:
            continue
        locale = locale_for(page, site or {}) or "default"
        groups.setdefault((query, market, locale), []).append(row)
    result = []
    for (query, market, locale), items in groups.items():
        if len({row.page for row in items}) < 2:
            continue
        # Same fixed language or unprefixed locale only. Never collapse locales.
        ordered = sorted(items, key=lambda row: (-row.impressions, row.page))
        result.append({
            "query": query, "country": market or None, "locale": locale,
            "pages": [{"page": row.page, "impressions": row.impressions,
                       "position": row.position} for row in ordered[:5]],
            "interpretation": "Possible overlap; verify intent and canonical/hreflang before any change.",
        })
    return sorted(result, key=lambda x: (-x["pages"][0]["impressions"], x["query"], x["locale"]))[:max(0, limit)]


def validate_windows(current: str, previous: str) -> int:
    """Require consecutive, inclusive 7- or 28-day periods supplied by the owner."""
    def parse(value):
        parts = value.split(":")
        if len(parts) != 2:
            raise ValueError("Use YYYY-MM-DD:YYYY-MM-DD for both periods")
        start, end = (date.fromisoformat(x) for x in parts)
        return start, end
    start, end = parse(current)
    old_start, old_end = parse(previous)
    days = (end - start).days + 1
    if days not in (7, 28) or (old_end - old_start).days + 1 != days or (start - old_end).days != 1:
        raise ValueError("Periods must be consecutive, non-overlapping and both 7 or 28 days")
    return days


def compare_periods(current: list[GscRow], previous: list[GscRow],
                    sample_pages: set[str], limit: int = 10) -> list[dict]:
    """Compare only matched query/page/country rows, never substitute missing data."""
    now = _unambiguous_rows(current)
    before = _unambiguous_rows(previous)
    results = []
    for key in now.keys() & before.keys():
        row, old = now[key], before[key]
        if row.page not in sample_pages:
            continue
        results.append({
            "page": row.page, "query": row.query, "country": key[2] or None,
            "previous_impressions": old.impressions, "current_impressions": row.impressions,
            "impression_change": row.impressions - old.impressions,
            "click_change": row.clicks - old.clicks,
            "position_change": round(row.position - old.position, 1),
            "interpretation": "Negative position change means higher observed ranking; not causal evidence.",
        })
    return sorted(results, key=lambda x: (-max(x["previous_impressions"], x["current_impressions"]),
                                          x["page"], x["query"], x["country"] or ""))[:max(0, limit)]
