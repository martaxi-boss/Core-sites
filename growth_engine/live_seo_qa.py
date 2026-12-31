"""Reusable public indexability and language checks; no private route requests."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html.parser import HTMLParser
import json
from pathlib import Path
import time
from urllib.parse import urljoin, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import seo_growth_core as core
from .profiles import load_config, validate_site, locale_for, root_slash, MAX_PAGES
from .operational_checks import evaluate_response_headers

SIMULATED_GOOGLEBOT = "Googlebot/2.1 (+http://www.google.com/bot.html)"

class Metadata(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.html_lang = ""
        self.viewport = False
        self.robots_meta = []
        self.canonicals = []
        self.alternates = []
        self.ld_blocks = []
        self._ld = False
        self._fragments = []

    def handle_starttag(self, tag, attrs):
        d = {key.lower(): (val or "") for key, val in attrs}
        if tag == "html":
            self.html_lang = d.get("lang", "").lower()
        if tag == "meta" and d.get("name", "").lower() == "viewport":
            self.viewport = "width=device-width" in d.get("content", "").lower()
        if tag == "meta" and d.get("name", "").lower() in ("robots", "googlebot"):
            self.robots_meta.append(d.get("content", ""))
        if tag == "link":
            rel = d.get("rel", "").lower().split()
            if "canonical" in rel:
                self.canonicals.append(d.get("href", ""))
            if "alternate" in rel and d.get("hreflang"):
                self.alternates.append((d["hreflang"].lower(), d.get("href", "")))
        if tag == "script" and d.get("type", "").lower() == "application/ld+json":
            self._ld = True
            self._fragments = []

    def handle_data(self, data):
        if self._ld:
            self._fragments.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._ld:
            self.ld_blocks.append("".join(self._fragments))
            self._ld = False
            self._fragments = []


def expected_hreflang(url, site=None):
    for group in (site or {}).get("live_qa", {}).get("hreflang_groups", []):
        if root_slash(url) in {root_slash(value) for value in group.values()}:
            return {key.lower(): value for key, value in group.items()}
    return {}


def configured_sitemap_coverage(groups, sitemap):
    """Report only membership of configured URLs, without fetching or inferring alternates."""
    listed = {root_slash(url) for url in sitemap}
    configured = missing = partial = absent = 0
    for group in groups:
        # x-default and a language may legitimately use the same canonical.
        expected = {root_slash(url) for url in group.values()}
        omitted = len(expected - listed)
        configured += len(expected)
        missing += omitted
        partial += 0 < omitted < len(expected)
        absent += omitted == len(expected)
    return {"configured_urls": configured, "listed_urls": configured - missing,
            "missing_urls": missing, "partial_groups": partial, "absent_groups": absent}


def evaluate_public_page(url, html, x_robots="", site=None):
    site = site or {}
    meta = Metadata()
    meta.feed(html.decode("utf-8", errors="replace"))
    errors, warnings = [], []
    if [root_slash(value) for value in meta.canonicals] != [root_slash(url)]:
        errors.append("canonical_missing_or_not_self")
    if not meta.viewport:
        errors.append("missing_mobile_viewport")
    directives = " ".join(meta.robots_meta + [x_robots]).lower()
    import re
    if re.search(r"\b(?:noindex|none)\b", directives):
        errors.append("noindex_on_public_sitemap_url")
    observed = {}
    for key, href in meta.alternates:
        if key in observed:
            errors.append("duplicate_hreflang_" + key)
        observed[key] = href
        try:
            u = urlsplit(href)
            if u.scheme != "https" or not u.hostname or u.username or u.password:
                errors.append("invalid_hreflang_url")
        except ValueError:
            errors.append("invalid_hreflang_url")
    for key, href in expected_hreflang(url, site).items():
        if root_slash(observed.get(key, "")) != root_slash(href):
            errors.append("hreflang_" + key + "_wrong_or_missing")
    if observed and root_slash(url) not in {root_slash(value) for value in observed.values()}:
        errors.append("missing_hreflang_self_reference")
    locale = locale_for(url, site)
    if locale:
        expected = site["locale_prefixes"][locale].lower().split("-")[0]
        if meta.html_lang.split("-")[0] != expected:
            errors.append("document_language_inconsistent_with_explicit_locale")
    if not meta.ld_blocks:
        warnings.append("no_jsonld_on_page")
    for raw in meta.ld_blocks:
        try:
            json.loads(raw)
        except json.JSONDecodeError:
            errors.append("invalid_jsonld_syntax")
    return {"url": url, "language": meta.html_lang,
            "canonical": meta.canonicals[0] if meta.canonicals else None,
            "hreflang": observed, "jsonld_blocks": len(meta.ld_blocks),
            "errors": sorted(set(errors)), "warnings": sorted(set(warnings))}


def googlebot_sample(url, site):
    """Compare HTTP with a simulated UA; not verified search-engine access."""
    req = Request(url, headers={"User-Agent": SIMULATED_GOOGLEBOT, "Accept": "text/html"})
    try:
        with core.OPENER.open(req, timeout=core.TIMEOUT) as resp:
            body = resp.read(core.MAX_BYTES + 1)
            if len(body) > core.MAX_BYTES:
                raise ValueError("excessive response")
            result = evaluate_public_page(url, body, ", ".join(
                resp.headers.get_all("X-Robots-Tag", [])), site)
            return {"url": url, "status": resp.status, "final_url": resp.geturl(),
                    "errors": result["errors"]}
    except (HTTPError, URLError, TimeoutError, ValueError) as exc:
        return {"url": url, "status": getattr(exc, "code", None),
                "errors": [type(exc).__name__]}


class _NoAliasRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Record the original response only. Never fetch a Location from this probe.
        return None


ALIAS_OPENER = build_opener(_NoAliasRedirect)


def retired_alias_probe(url):
    """Read the status and the first hop without following any redirect."""
    req = Request(url, headers={"User-Agent": core.AGENT, "Accept": "text/html"})
    try:
        with ALIAS_OPENER.open(req, timeout=core.TIMEOUT) as resp:
            return resp.status, resp.headers.get_all("Location", [])
    except HTTPError as exc:
        try:
            return exc.code, exc.headers.get_all("Location", []) if exc.headers else []
        finally:
            exc.close()


def audit_retired_aliases(site, sitemap, public, robots, pause=0.20):
    """Opt-in, bounded same-origin checks of retired URLs outside the sitemap.

    A canonical hint on an alias returning 200 is not a permanent redirect.
    This checks a consumer's declared migration contract; it does not prove Google's
    chosen canonical or require every locale-aware entry point to be retired.
    """
    home = site["home"].rstrip("/")
    listed = {root_slash(url) for url in sitemap}
    audited = {root_slash(page["url"]): page for page in public}
    results = []
    for source, target in site.get("live_qa", {}).get("retired_aliases", {}).items():
        url, destination = home + source, home + target
        problems = []
        status = None
        if url in listed:
            problems.append("retired_alias_in_sitemap")
        if destination not in listed or destination not in audited or audited[destination]["errors"]:
            problems.append("retired_alias_target_not_audited_indexable")
        if not all(robots.can_fetch(agent, url) for agent in (core.AGENT, "Googlebot")):
            problems.append("retired_alias_robots_disallowed")
        else:
            try:
                status, locations = retired_alias_probe(url)
                if status not in (301, 308):
                    problems.append("retired_alias_not_permanent_redirect")
                elif len(locations) != 1 or urljoin(url, locations[0]) != destination:
                    problems.append("retired_alias_wrong_redirect_target")
            except (URLError, TimeoutError, ValueError, OSError) as exc:
                problems.append("retired_alias_probe_" + type(exc).__name__)
            if pause:
                time.sleep(pause)
        results.append({"url": url, "expected_target": destination, "status": status,
                        "errors": problems})
    return results


def perform(site, pause=0.20):
    validate_site(site)
    home = site["home"].rstrip("/")
    host = core.origin_host(home)
    sitemap = core.list_sitemap(site["sitemap"], host)
    policy = site.get("live_qa", {})
    cap = min(MAX_PAGES, site.get("max_pages", 180))
    robots, warning = core.robot_policy(home, host)
    if robots is None:
        raise ValueError("Cannot confirm public crawl policy")
    errors, warnings, public, exclusions, samples = [], [], [], [], []
    coverage = None
    if groups := policy.get("hreflang_groups"):
        coverage = configured_sitemap_coverage(groups, sitemap)
        if coverage["missing_urls"]:
            warnings.append({"url": site["sitemap"], "problem": "configured_hreflang_urls_outside_sitemap"})
    if len(sitemap) > cap:
        errors.append({"url": site["sitemap"], "problem": "page_cap_incomplete_audit"})
    forbidden = tuple(site.get("excluded_path_prefixes", [])) + tuple(policy.get("robots_exclusions", []))
    for url in sitemap[:cap]:
        if (urlsplit(url).path.startswith(forbidden)
                or not robots.can_fetch(core.AGENT, url)
                or not robots.can_fetch("Googlebot", url)):
            errors.append({"url": url, "problem": "public_sitemap_url_excluded_or_robots_disallow"})
            continue
        try:
            headers = None
            if policy.get("response_header_audit", False):
                status, final, body, content_type, x_robots, headers = core.get(url, include_response_headers=True)
            else:
                status, final, body, content_type, x_robots = core.get(url)
            if status != 200 or root_slash(final) != root_slash(url) or "html" not in content_type.lower():
                errors.append({"url": url, "problem": "unexpected_http_status_redirect_or_type"})
                continue
            page = evaluate_public_page(url, body, x_robots, site)
            if headers is not None:
                page["response_headers"] = evaluate_response_headers(headers)
                warnings.extend({"url": url, "problem": "security_header_" + finding["state"] + ":" + finding["header"]}
                                for finding in page["response_headers"]["findings"])
            public.append(page)
            errors.extend({"url": url, "problem": e} for e in page["errors"])
            warnings.extend({"url": url, "problem": w} for w in page["warnings"])
        except (HTTPError, URLError, TimeoutError, ValueError) as exc:
            errors.append({"url": url, "problem": type(exc).__name__})
        if pause:
            time.sleep(pause)
    for path in policy.get("robots_exclusions", []):
        blocked = not robots.can_fetch("Googlebot", home + path)
        exclusions.append({"path": path, "googlebot_disallowed": blocked})
        if not blocked:
            errors.append({"url": home + path, "problem": "configured_exclusion_not_blocked"})
    # Only compare reciprocity between pages actually audited; do not fetch alternates.
    by_url = {root_slash(p["url"]): p for p in public}
    for page in public:
        for alt in page["hreflang"].values():
            key = root_slash(alt)
            if key in by_url and root_slash(page["url"]) not in {
                root_slash(value) for value in by_url[key]["hreflang"].values()
            }:
                errors.append({"url": page["url"], "problem": "hreflang_not_reciprocal"})
    for path in policy.get("googlebot_samples", []):
        url = home + path
        if url not in by_url:
            errors.append({"url": url, "problem": "googlebot_sample_not_audited_public_url"})
            continue
        result = googlebot_sample(url, site)
        samples.append(result)
        if result.get("status") != 200 or root_slash(result.get("final_url") or "") != root_slash(url) or result.get("errors"):
            errors.append({"url": url, "problem": "googlebot_user_agent_public_sample_difference"})
        if pause:
            time.sleep(pause)
    aliases = audit_retired_aliases(site, sitemap, public, robots, pause)
    errors.extend({"url": alias["url"], "problem": error}
                  for alias in aliases for error in alias["errors"])
    if len(public) != len(sitemap):
        errors.append({"url": site["sitemap"], "problem": "incomplete_public_page_audit"})
    return {"site": site["id"], "date_utc": datetime.now(timezone.utc).isoformat(),
            "status": "pass" if not errors else "fail", "sitemap_urls": len(sitemap),
            "public_pages_fetched": len(public), "public": public,
            **({"configured_hreflang_sitemap": coverage} if coverage is not None else {}),
            **({"retired_aliases": aliases} if aliases else {}),
            "private_robots": exclusions, "simulated_googlebot": samples,
            "errors": errors, "warnings": warnings,
            "limits": "Public HTTP only; simulated crawler UA, not indexing or ranking evidence."}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = False
    for site in load_config(args.config):
        result = perform(site)
        name = site["id"]
        (out / f"{name}.live-seo.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
        lines = [f"# Live SEO — {name}: {result['status'].upper()}",
                 f"Pages: {result['public_pages_fetched']} / {result['sitemap_urls']}",
                 *[f"- {e['url']}: {e['problem']}" for e in result["errors"]],
                 result["limits"]]
        if aliases := result.get("retired_aliases"):
            lines.append(f"Retired aliases compliant: {sum(not a['errors'] for a in aliases)} / {len(aliases)}.")
        if coverage := result.get("configured_hreflang_sitemap"):
            lines.append("Configured hreflang URLs in sitemap: "
                         f"{coverage['listed_urls']} / {coverage['configured_urls']}; "
                         f"partially absent groups: {coverage['partial_groups']}; "
                         f"entirely absent groups: {coverage['absent_groups']}.")
        (out / f"{name}.live-seo.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
        print(f"LIVE_SEO_QA={result['status'].upper()} site={name}")
        failed |= result["status"] != "pass"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
