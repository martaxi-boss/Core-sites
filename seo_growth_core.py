#!/usr/bin/env python3
"""Small, bounded, read-only SEO growth core for owned websites.

No synthetic traffic, search-engine scraping, or site mutations.
Only public same-host sitemap pages and explicitly authorized linked pagination are fetched.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from growth_engine.robots import RobotsPolicy
import xml.etree.ElementTree as ET

from growth_engine.commercial import inspect_cards, issues as card_issues
from growth_engine.profiles import MAX_PAGES, load_config, preferred_order, root_slash

AGENT = "SEO-Growth-Core/1.0 (read-only sitemap audit)"
MAX_BYTES = 2_000_000
TIMEOUT = 12
SEVERITY = {"critical": 0, "important": 1, "opportunity": 2}


def origin_host(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError("Only HTTPS public site addresses are permitted")
    return parts.hostname.lower()


def safe_url(raw: str, host: str, base: str = "") -> str | None:
    url = urljoin(base, raw)
    parsed = urlsplit(url)
    if parsed.scheme != "https" or (parsed.hostname or "").lower() != host:
        return None
    if parsed.username or parsed.password or parsed.port not in (None, 443):
        return None
    if parsed.path and not parsed.path.startswith("/"):
        return None
    return urlunsplit(("https", parsed.netloc.lower(), parsed.path or "/", "", ""))


def comparable(url: str) -> str:
    parsed = urlsplit(url)
    return (parsed.scheme.lower() + "://" + parsed.netloc.lower()
            + (parsed.path.rstrip("/") or "/"))


class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A crawler must not follow a public site's redirects to another site or private service.
        target = urljoin(req.full_url, newurl)
        if safe_url(target, origin_host(req.full_url)) is None:
            raise ValueError("Redirect outside audited HTTPS host blocked")
        return super().redirect_request(req, fp, code, msg, headers, target)


OPENER = build_opener(SameHostRedirect)


class NoPaginationRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Pagination redirect rejected")


PAGINATION_OPENER = build_opener(NoPaginationRedirect)


def get(url: str, *, opener=OPENER, include_response_headers=False):
    req = Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,application/xml,text/xml,text/plain"})
    with opener.open(req, timeout=TIMEOUT) as response:
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("Response exceeds safe size cap")
        result = (response.status, response.geturl(), body, response.headers.get("Content-Type", ""),
                  ", ".join(response.headers.get_all("X-Robots-Tag", [])))
        if include_response_headers:
            from growth_engine.operational_checks import HEADER_NAMES
            return (*result, {name: response.headers.get(name, "") for name in HEADER_NAMES})
        return result


def xml_locs(data: bytes) -> tuple[str, list[str]]:
    root = ET.fromstring(data)
    tag = root.tag.rsplit("}", 1)[-1]
    if tag not in ("urlset", "sitemapindex"):
        raise ValueError("Unsupported sitemap XML root")
    urls = []
    for entry in root:
        for child in entry:
            if child.tag.rsplit("}", 1)[-1] == "loc" and child.text:
                urls.append(child.text.strip())
                break
    return tag, urls


def list_sitemap(sitemap: str, host: str) -> list[str]:
    pending = [sitemap]
    seen_sitemaps = set()
    pages = []
    seen_pages = set()
    while pending and len(seen_sitemaps) < 8:
        candidate = pending.pop(0)
        if candidate in seen_sitemaps:
            continue
        seen_sitemaps.add(candidate)
        _, target, body, _, _ = get(candidate)
        if safe_url(target, host) is None:
            raise ValueError("Cross-host sitemap redirect rejected")
        kind, found = xml_locs(body)
        for raw in found:
            url = safe_url(raw, host)
            if url is None:
                continue
            if kind == "sitemapindex":
                if url not in seen_sitemaps and url not in pending:
                    pending.append(url)
            elif url not in seen_pages:
                pages.append(url)
                seen_pages.add(url)
    if pending:
        raise ValueError("Sitemap index exceeds the eight-file audit limit; incomplete coverage must not be reported as complete")
    if not pages:
        raise ValueError("No same-host URLs found in the sitemap")
    return pages


class PageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_fragments: list[str] = []
        self.h1: list[str] = []
        self._h1_fragments: list[str] | None = None
        self.description = ""
        self.robots = ""
        self.canonical = ""
        self.alternates: list[tuple[str, str]] = []
        self.html_lang = ""
        self.links: list[str] = []
        self.text: list[str] = []
        self._title = False
        self._hidden = 0
        self.image_count = 0
        self.missing_image_alt = 0
        self.empty_image_alt = 0
        self.structured_data = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {key.lower(): (value or "") for key, value in attrs}
        if tag == "html":
            self.html_lang = a.get("lang", "").lower()
        if tag in ("script", "style", "noscript"):
            self._hidden += 1
            if tag == "script" and a.get("type", "").lower() == "application/ld+json":
                self.structured_data = True
        if tag == "title":
            self._title = True
        if tag == "h1":
            self._h1_fragments = []
        if tag == "meta":
            if a.get("name", "").lower() == "description":
                self.description = a.get("content", "")
            if a.get("name", "").lower() in ("robots", "googlebot"):
                self.robots += " " + a.get("content", "")
        if tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonical = a.get("href", "")
        if tag == "link" and "alternate" in a.get("rel", "").lower().split() and a.get("hreflang"):
            self.alternates.append((a["hreflang"].lower(), a.get("href", "")))
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])
        if tag == "img":
            self.image_count += 1
            if "alt" not in a or (a["alt"] and not a["alt"].strip()):
                self.missing_image_alt += 1
            elif a["alt"] == "":
                # An explicit empty alternative is valid for decorative or redundant images.
                # Count it separately; HTML alone cannot prove its semantic suitability.
                self.empty_image_alt += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._title = False
        if tag == "h1" and self._h1_fragments is not None:
            self.h1.append(" ".join("".join(self._h1_fragments).split()))
            self._h1_fragments = None
        if tag in ("script", "style", "noscript"):
            self._hidden = max(0, self._hidden - 1)

    def handle_data(self, data: str) -> None:
        if self._title:
            self.title_fragments.append(data)
        if self._h1_fragments is not None:
            self._h1_fragments.append(data)
        if not self._hidden:
            self.text.append(data)

    @property
    def title(self) -> str:
        return " ".join("".join(self.title_fragments).split())

    @property
    def word_count(self) -> int:
        return len(re.findall(r"\w+", " ".join(self.text), re.UNICODE))


def robot_policy(home: str, host: str) -> tuple[RobotsPolicy | None, str | None]:
    try:
        code, final, raw, _, _ = get(home.rstrip("/") + "/robots.txt")
        if code != 200 or safe_url(final, host) is None:
            return None, "robots.txt unavailable"
        parser = RobotsPolicy(raw.decode("utf-8", errors="replace"))
        return parser, None
    except (HTTPError, URLError, TimeoutError, ValueError):
        return None, "robots.txt unavailable; crawl safety cannot be confirmed"


def add(items: list[dict], level: str, url: str, problem: str, recommendation: str) -> None:
    items.append({"level": level, "url": url, "problem": problem, "recommendation": recommendation})


def direct_link(raw, host, base):
    """Do not turn filtered/query links into evidence for a different URL."""
    try:
        if urlsplit(urljoin(base, raw)).query:
            return None
        return safe_url(raw, host, base)
    except ValueError:
        return None


def pagination_target(raw, base, host, roots, parameter):
    """Only follow an exact page-number query on an approved sitemap route."""
    try:
        target = urlsplit(urljoin(base, raw))
        if (target.scheme != "https" or target.netloc != host
                or target.path not in roots or target.fragment):
            return None
        match = re.fullmatch(re.escape(parameter) + r"=([1-9][0-9]{0,2})", target.query)
        if not match or int(match.group(1)) < 2:
            return None
        return urlunsplit((target.scheme, target.netloc, target.path, target.query, ""))
    except ValueError:
        return None


def pagination_links(site, records, robots, host, pause):
    """Bounded, opt-in link evidence; never add query pages to sitemap coverage."""
    policy = site.get("pagination")
    info = {"enabled": bool(policy), "pages_attempted": 0, "pages_scanned": 0,
            "complete": None, "errors": []}
    if not policy:
        return {}, info
    roots = {urlsplit(r["url"]).path for r in records
             if urlsplit(r["url"]).path in policy["paths"]}
    excluded = tuple(site.get("excluded_path_prefixes", []))
    roots = {path for path in roots if not path.startswith(excluded)}
    parameter = policy["query_parameter"]
    cap = policy["max_pages"]
    seen, pending, edges = set(), [], {}

    def discover(base, links):
        for raw in links:
            candidate = pagination_target(raw, base, host, roots, parameter)
            if candidate and candidate not in seen:
                seen.add(candidate)
                # Retain only bounded evidence plus one overflow marker.
                if len(seen) <= cap + 1:
                    pending.append(candidate)

    for record in records:
        discover(record["url"], record["raw_links"])
    while pending and info["pages_attempted"] < cap:
        url = pending.pop(0)
        info["pages_attempted"] += 1
        if robots is None or not all(robots.can_fetch(agent, url) for agent in (AGENT, "Googlebot")):
            info["errors"].append({"url": url, "problem": "robots_disallowed"})
            continue
        try:
            status, final, body, content_type, x_robots = get(url, opener=PAGINATION_OPENER)
            if status != 200 or final != url or "html" not in content_type.lower():
                raise ValueError("Unexpected pagination response")
            parser = PageParser()
            parser.feed(body.decode("utf-8", errors="replace"))
            if re.search(r"\b(?:nofollow|none)\b", parser.robots + " " + x_robots, re.I):
                raise ValueError("Pagination page disallows following links")
            edges[url] = {dest for raw in parser.links
                          if (dest := direct_link(raw, host, url)) is not None}
            info["pages_scanned"] += 1
            discover(url, parser.links)
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            info["errors"].append({"url": url, "problem": type(exc).__name__})
        if pause:
            time.sleep(pause)
    if pending or len(seen) > cap:
        info["errors"].append({"problem": "page_cap_incomplete_link_audit"})
    info["complete"] = not info["errors"]
    return edges, info


def reciprocal_language_groups(records, host):
    """Treat identical metadata as one content group only after verifying all
    published language variants. Incomplete/invalid groups never hide duplicates."""
    by_url = {root_slash(r["url"]): r for r in records}
    maps = {}
    for url, row in by_url.items():
        labels = {}
        valid = not re.search(r"\b(?:noindex|none)\b", row.get("robots", ""), re.I)
        valid = valid and root_slash(row.get("canonical", "")) == url
        for label, href in row.get("alternates", []):
            target = safe_url(href, host)
            if (not re.fullmatch(r"(?:[a-z]{2,3}(?:-[a-z0-9]{2,8})*|x-default)", label)
                    or label in labels or not target or root_slash(href) != target):
                valid = False
                break
            labels[label] = target
        # A default may point to a real language. Actual language variants
        # must still be distinct and return the entire reciprocal set.
        localized = {k: v for k, v in labels.items() if k != "x-default"}
        if not valid or len(labels) < 2 or len(set(localized.values())) != len(localized):
            continue
        if url not in labels.values() or any(v not in by_url for v in labels.values()):
            continue
        own = next((k for k, v in localized.items() if v == url), "x-default")
        if own != "x-default" and row.get("html_lang", "").split("-")[0] != own.split("-")[0]:
            continue
        maps[url] = tuple(sorted(labels.items()))
    groups = {}
    for url, labels in maps.items():
        if all(maps.get(target) == labels for _, target in labels):
            groups[url] = ("hreflang", labels)
    return groups


def metadata_group_counts(records, field, groups):
    counts = {}
    for row in records:
        value = row.get(field, "").strip().casefold()
        if not value:
            continue
        url = root_slash(row["url"])
        counts.setdefault(value, set()).add(groups.get(url, ("url", url)))
    return {value: len(group_ids) for value, group_ids in counts.items()}


def audit(site: dict, page_cap_override: int | None = None, pause: float = 0.15) -> dict:
    name = site["id"]
    home = site["home"].rstrip("/")
    host = origin_host(home)
    sitemap = site["sitemap"]
    if safe_url(sitemap, host) != sitemap:
        raise ValueError("Sitemap must use the site HTTPS host")
    max_pages = min(MAX_PAGES, page_cap_override or int(site.get("max_pages", 180)))
    pages = list_sitemap(sitemap, host)
    robots, robots_warning = robot_policy(home, host)
    records = []
    findings: list[dict] = []
    failed_pages: set[str] = set()
    if robots_warning:
        add(findings, "important", home, robots_warning, "Inspect public robots.txt before relying on this scan")
    for url in pages[:max_pages]:
        if any(urlsplit(url).path.startswith(p) for p in site.get("excluded_path_prefixes", [])):
            add(findings, "critical", url, "Excluded route in public sitemap", "Remove unintended private or commercial redirect route")
            continue
        if robots is None:
            # No unrestricted crawler behavior if robots policy cannot be checked.
            continue
        if not robots.can_fetch("Googlebot", url):
            add(findings, "critical", url, "Googlebot blocked by robots.txt",
                "Confirm intended Google indexing and correct the Googlebot directive if accidental")
        if not robots.can_fetch(AGENT, url):
            add(findings, "important", url, "robots.txt disallows this audit user-agent", "Verify intentional crawler exclusions")
            continue
        try:
            status, final_url, html, content_type, x_robots = get(url)
            if safe_url(final_url, host) is None:
                add(findings, "critical", url, "Page redirects outside the canonical host", "Review the redirect and its canonical")
                continue
            if status != 200:
                add(findings, "critical", url, f"HTTP {status}", "Restore or remove the broken URL from the sitemap")
                continue
            if "html" not in content_type.lower():
                add(findings, "important", url, "Sitemap URL is not HTML", "Check page content type")
                continue
            parser = PageParser()
            decoded = html.decode("utf-8", errors="replace")
            parser.feed(decoded)
            rec = {
                "url": url, "title": parser.title, "description": parser.description,
                "canonical": parser.canonical, "h1": parser.h1,
                "robots": parser.robots + " " + x_robots, "words": parser.word_count,
                "alternates": parser.alternates, "html_lang": parser.html_lang,
                "missing_image_alt": parser.missing_image_alt,
                "empty_image_alt": parser.empty_image_alt,
                "raw_links": parser.links,
                "structured_data": parser.structured_data,
                "outbound_internal": sorted({s for href in parser.links if
                    (s := direct_link(href, host, url)) is not None}),
            }
            if site.get("commercial_cards"):
                metrics = inspect_cards(decoded, url, site["commercial_cards"])
                if metrics is not None:
                    rec["commercial_cards"] = metrics
                    for level, problem, action in card_issues(metrics):
                        add(findings, level, url, problem, action)
            records.append(rec)
            if not rec["title"]:
                add(findings, "critical", url, "Missing HTML title", "Write a unique, descriptive title")
            if "noindex" in rec["robots"].lower():
                add(findings, "critical", url, "Noindex present on a sitemap page", "Confirm indexing is intended; remove contradictory metadata if accidental")
            canonical = safe_url(rec["canonical"], host, url) if rec["canonical"] else None
            if not canonical or comparable(canonical) != comparable(url):
                add(findings, "important", url, "Canonical missing or not self-referencing", "Review canonical versus the declared sitemap URL")
            if not rec["description"]:
                add(findings, "important", url, "Missing meta description", "Write a useful, non-duplicated description")
            if len(rec["h1"]) != 1:
                add(findings, "important", url, f"{len(rec['h1'])} H1 headings", "Review the primary page heading")
            if rec["missing_image_alt"] > 0:
                add(findings, "opportunity", url, "Some images lack alt text", "Add factual alternative text to meaningful images")
            if rec["words"] < 100:
                add(findings, "opportunity", url, "Low visible text volume (heuristic, not a ranking score)", "Check whether the page offers distinctive guidance for shoppers")
        except (HTTPError, URLError, TimeoutError, ValueError) as ex:
            failed_pages.add(url)
            detail = f"HTTP {ex.code}" if isinstance(ex, HTTPError) else f"Fetch failed ({type(ex).__name__})"
            add(findings, "critical", url, detail, "Verify live availability, links and server logs")
        if pause > 0:
            time.sleep(pause)

    groups = reciprocal_language_groups(records, host)
    counts = metadata_group_counts(records, "title", groups)
    desc_counts = metadata_group_counts(records, "description", groups)
    by_url = {record["url"]: record for record in records}
    inbound = Counter()
    for record in records:
        for dest in record["outbound_internal"]:
            if dest in by_url and comparable(dest) != comparable(record["url"]):
                inbound[dest] += 1
    paginated_edges, link_audit = pagination_links(site, records, robots, host, pause)
    for source, destinations in paginated_edges.items():
        for dest in destinations:
            if dest in by_url and dest != source:
                inbound[dest] += 1
    full_link_sample = (len(pages) <= max_pages and len(records) == len(pages)
                        and link_audit["complete"] is not False)
    if link_audit["complete"] is False:
        add(findings, "important", home, "Configured pagination link audit incomplete",
            "Check link_audit errors before interpreting missing incoming links")
    for record in records:
        if record["title"] and counts[record["title"].strip().casefold()] > 1:
            add(findings, "important", record["url"], "Duplicate title among scanned pages", "Differentiate page title and search intent")
        if record["description"] and desc_counts[record["description"].strip().casefold()] > 1:
            add(findings, "important", record["url"], "Duplicate description among scanned pages", "Give the page an original description suited to its search intent")
        for dest in record["outbound_internal"]:
            if dest in failed_pages:
                add(findings, "important", record["url"], "Links to a sitemap URL that failed the same scan", "Check the internal link and target page")
        # Never infer orphans from a deliberately truncated sitemap sample.
        if (full_link_sample and inbound[record["url"]] == 0 and len(records) > 2 and
                comparable(record["url"]) != comparable(home)):
            scope = ("audited sitemap and pagination pages" if link_audit["enabled"]
                     else "scanned sitemap pages")
            add(findings, "opportunity", record["url"], "No incoming links from " + scope,
                "Add a relevant contextual internal link; validate against a full site crawl")

    # No blind article production: a commercial URL alone is NOT evidence of a gap.
    # The thresholds below are screening heuristics, not Google ranking factors.
    candidate_paths = site.get("focus_path_contains", [])
    commercial = [r for r in records if any(p in urlsplit(r["url"]).path for p in candidate_paths)]
    needs_review = [
        r for r in commercial if r["words"] < 350
        or (full_link_sample and inbound[r["url"]] == 0)
    ]
    needs_review.sort(key=lambda r: (preferred_order(r["url"], site),
                                    inbound[r["url"]], r["words"], r["url"]))
    ideas = [
        {"url": r["url"], "title": r["title"], "incoming_links": inbound[r["url"]],
         "suggestion": "Review thin visible content or missing internal links before proposing a new guide",
         "evidence": "visible-text and/or internal-link screening heuristic; Google demand unverified"}
        for r in needs_review[:5]
    ]
    findings.sort(key=lambda x: (SEVERITY[x["level"]], x["url"], x["problem"]))
    signals = [
        {"url": r["url"], "title": r["title"], "words": r["words"],
         "has_structured_data": r["structured_data"], "incoming_links": inbound[r["url"]],
         "missing_image_alt": r["missing_image_alt"], "empty_image_alt": r["empty_image_alt"],
         "outbound_internal": r["outbound_internal"],
         **({"commercial_cards": r["commercial_cards"]} if "commercial_cards" in r else {})}
        for r in records
    ]
    return {
        "site": name, "home": home, "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "sitemap_urls": len(pages), "pages_scanned": len(records),
        "pages_skipped": min(len(pages), max_pages) - len(records),
        "partial_scan": len(pages) > max_pages or robots is None or len(records) != len(pages),
        "commercial_pages_scanned": len(commercial),
        "findings": findings, "growth_opportunities": ideas,
        "link_audit": link_audit,
        "page_signals": signals,
        "limits": "Public on-page audit only: not Search Console index coverage, rankings, sales, or unique visitors.",
    }


def markdown(report: dict) -> str:
    f = report["findings"]
    tally = Counter(x["level"] for x in f)
    out = [
        f"# SEO Growth Core - {report['site']}",
        "", f"Checked (UTC): {report['checked_at_utc']}",
        f"Sitemap: {report['sitemap_urls']} URLs | audited: {report['pages_scanned']} | skipped: {report['pages_skipped']}",
        f"Findings: critical {tally['critical']} | important {tally['important']} | opportunities {tally['opportunity']}",
        "", "**Important:** This does not measure Google rank, organic clicks or purchases.",
        "It does not generate fake users, scrape SERPs, or modify a live site.", "",
        "## Highest-priority corrections", "",
    ]
    if not f:
        out.append("No issues detected in this bounded audit.")
    for item in f[:20]:
        out.append(f"- **{item['level'].upper()}** [{item['url']}]({item['url']}): {item['problem']}. "
                   f"Next: {item['recommendation']}.")
    out.extend(["", "## Buyer-intent improvement queue", ""])
    for idea in report["growth_opportunities"]:
        out.append(f"- [{idea['title'] or idea['url']}]({idea['url']}): {idea['suggestion']} "
                   f"(sampled inbound links: {idea['incoming_links']}).")
    if not report["growth_opportunities"]:
        out.append("No obvious thin-content/internal-link gaps among sampled commercial pages. Demand evidence from Search Console is still needed; do not invent extra guides.")
    cards = [p for p in report.get("page_signals", []) if "commercial_cards" in p]
    if cards:
        out.extend(["", "## Commercial buying-path readiness", "",
                    "Observed HTML only; no affiliate routes or image URLs requested. "
                    "Localized pages are separate observations, not additional products."])
        for page in cards:
            m = page["commercial_cards"]
            out.append(f"- [{page['url']}]({page['url']}): {m['cards']} cards; "
                       f"{m['price_cards']} observed configured-currency prices, {m['image_cards']} image references, "
                       f"{m['affiliate_cta_cards']} sponsored purchase links; "
                       f"{m['old_price_notices']} visible old-price notices.")
        if not cards:
            out.append("No commercial markup observations in this sample; coverage unknown.")
        out.append("Buy-path markup does not prove stock, delivery, product equivalence, real clicks or sales.")
    out.extend(["", "## Next autonomous phase", "",
        "1. Read real Google Search Console query/page data when a permitted read-only connector exists.",
        "2. Prepare targeted content/internal-link PRs for explicit review; never mass-publish unverified claims.",
        "3. Track impact using impressions, qualified clicks and outbound affiliate clicks, not bot visits.",
        "", f"Coverage caveat: {report['limits']}", ""])
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--max-pages", type=int, default=None)
    parser.add_argument("--pause", type=float, default=0.15)
    args = parser.parse_args()
    if args.max_pages is not None and not 1 <= args.max_pages <= MAX_PAGES:
        parser.error(f"--max-pages must be in 1..{MAX_PAGES}")
    if not 0 <= args.pause <= 5:
        parser.error("--pause must be in 0..5")
    sites = load_config(args.config)
    output_dir = Path(args.out)
    output_dir.mkdir(parents=True, exist_ok=True)
    failures = 0
    for site in sites:
        name = site["id"]
        if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", name):
            raise ValueError("Invalid site id: use only lowercase letters, numbers and hyphens")
        try:
            result = audit(site, args.max_pages, args.pause)
        except (ValueError, HTTPError, URLError, TimeoutError, ET.ParseError) as ex:
            failures += 1
            result = {"site": name, "home": site["home"],
                      "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                      "sitemap_urls": 0, "pages_scanned": 0, "pages_skipped": 0,
                      "partial_scan": True, "findings": [{"level": "critical",
                      "url": site["home"], "problem": f"Site audit failed ({type(ex).__name__})",
                      "recommendation": "Check sitemap and hosting"}],
                      "growth_opportunities": [], "page_signals": [],
                      "limits": "Audit failed. This result says nothing about ranking or indexation."}
        (output_dir / f"{name}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (output_dir / f"{name}.md").write_text(markdown(result), encoding="utf-8")
        print(f"{name}: pages={result['pages_scanned']} findings={len(result['findings'])}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
