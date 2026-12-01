"""Private, ordinary Search Console Pages CSV/ZIP intake.

Never join a marginal Pages table to Queries. No synthetic queries or
country attribution; no network requests or publication of private metrics.
"""
from __future__ import annotations

import csv
import math
from io import StringIO
from pathlib import Path, PurePosixPath
import unicodedata
from urllib.parse import urlsplit
from zipfile import ZipFile

from .gsc import column_name, number

MAX_BYTES = 2_000_000


def plain(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(c)).strip()


def read_page_table(path: Path) -> str:
    if path.suffix.casefold() == ".zip":
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("Search Console ZIP exceeds limit")
        with ZipFile(path) as archive:
            members = archive.infolist()
            if len(members) > 30:
                raise ValueError("Too many archive entries")
            candidates = [m for m in members if not m.is_dir()
                          and PurePosixPath(m.filename).suffix.casefold() == ".csv"
                          and plain(PurePosixPath(m.filename).stem) in {
                              "pages", "page", "top pages", "paginas", "pagina",
                              "paginas principais", "principais paginas"}]
            if len(candidates) != 1 or candidates[0].file_size > MAX_BYTES:
                raise ValueError("A unique bounded Pages CSV is required")
            with archive.open(candidates[0]) as stream:
                raw = stream.read(MAX_BYTES + 1)
    else:
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Page export is empty or too large")
    return raw.decode("utf-8-sig")


def page_header(value: str) -> str:
    if plain(value or "") in {"paginas principais", "principais paginas", "top pages"}:
        return "page"
    return column_name(value)


def review_pages(path: Path, site: dict, audit: dict, scope: str) -> dict:
    """Match exact observed canonical URLs; preserve metrics in a private report."""
    if not isinstance(scope, str) or not scope.strip() or len(scope) > 240:
        raise ValueError("Explicit export scope is required")
    text = read_page_table(path)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(StringIO(text), dialect=dialect)
    header = [page_header(c) for c in (reader.fieldnames or [])]
    required = {"page", "clicks", "impressions", "position"}
    if not required.issubset(header) or len(header) != len(set(header)):
        raise ValueError("Pages export requires distinct page, clicks, impressions, position")
    if set(header) & {"query", "country", "device", "date"}:
        raise ValueError("Use one aggregate row per page, not mixed dimensions")
    host = urlsplit(site["home"]).hostname
    audited = {p["url"] for p in audit.get("page_signals", [])
               if isinstance(p.get("url"), str) and urlsplit(p["url"]).hostname == host}
    found, conflicts, rejected = {}, set(), 0
    for raw in reader:
        if None in raw or any(v is None for v in raw.values()):
            rejected += 1
            continue
        row = {page_header(k): v.strip() for k, v in raw.items()}
        try:
            url = row["page"]
            if url not in audited:
                raise ValueError("Not an observed sitemap URL")
            p = urlsplit(url)
            if p.scheme != "https" or p.netloc != host or p.query or p.fragment:
                raise ValueError("Unexpected URL")
            c, i, pos = (number(row[k]) for k in ("clicks", "impressions", "position"))
            if not all(math.isfinite(x) for x in (c, i, pos)):
                raise ValueError("Nonfinite metric")
            if c != int(c) or i != int(i) or not 0 <= c <= i or i <= 0 or not 1 <= pos <= 1000:
                raise ValueError("Invalid metric")
            entry = {"page": url, "clicks": int(c), "impressions": int(i),
                     "position": pos, "ctr_percent": round(100 * c / i, 4)}
            if url in found and found[url] != entry:
                conflicts.add(url)
            found.setdefault(url, entry)
        except (ValueError, KeyError, TypeError):
            rejected += 1
    for url in conflicts:
        found.pop(url, None)
    if not found:
        raise ValueError("No unambiguous rows match audited public URLs")
    focus = site.get("focus_path_contains", [])
    rows = sorted(found.values(), key=lambda r: (-r["impressions"], r["page"]))
    commercial = [r for r in rows if any(x in urlsplit(r["page"]).path for x in focus)]
    proposals = []
    for r in commercial:
        if r["impressions"] >= 20 and r["clicks"] == 0 and 1 <= r["position"] <= 35:
            reason = "Rever título e descrição com a intenção comercial real; confirmar consultas antes de editar."
        elif r["impressions"] >= 10 and r["clicks"] == 0:
            reason = "Sinal de procura inicial; estudar as consultas e adequação do conteúdo antes de alterar."
        elif r["clicks"] > 0:
            reason = "Priorizar revisão do percurso de compra; não inferir conversão sem métricas próprias."
        else:
            continue
        proposals.append({"page": r["page"], "action": reason,
                          "evidence": "aggregate page export only; not query-level attribution"})
    return {
        "source": "owner-supplied Search Console Pages export",
        "scope_owner_declared": scope.strip(),
        "matched_pages": len(rows), "rejected_rows": rejected,
        "conflicting_pages": len(conflicts),
        "rows": rows, "commercial_review": proposals[:5],
        "limitations": [
            "Page-level aggregates only; do not join to independent query tables.",
            "No country or device attribution beyond the owner-declared filter.",
            "Missing rows are unknown, not zero; do not sum rows to infer site totals.",
            "Heuristic review priorities; no claim of improved ranking or sales.",
        ],
    }
