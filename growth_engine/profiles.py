"""External, site-neutral configuration and reusable URL policy."""
from __future__ import annotations

import json
from pathlib import Path
import re
from urllib.parse import urlsplit

MAX_PAGES = 2500
MAX_PAGINATION_PATHS = 80
MAX_PAGINATION_PAGES = 250
MAX_SITES = 8


def root_slash(url):
    """Normalize only a bare HTTPS origin; never collapse internal routes."""
    parts = urlsplit(url)
    if (parts.scheme == "https" and parts.netloc and not parts.path
            and url == "https://" + parts.netloc):
        return url + "/"
    return url


def canonical_url(value, home):
    if not isinstance(value, str) or not isinstance(home, str):
        raise ValueError("Expected HTTPS URL")
    u, h = urlsplit(value), urlsplit(home)
    if (u.scheme != "https" or h.scheme != "https" or not h.hostname
            or u.netloc != h.netloc or u.username or u.password
            or u.port is not None or (u.path and not u.path.startswith("/"))
            or u.query or u.fragment):
        raise ValueError("Expected canonical same-origin HTTPS URL")
    return value


def path_prefixes(values, limit=40):
    if not isinstance(values, list) or len(values) > limit or any(
        not isinstance(v, str) or not v.startswith("/") or v.startswith("//")
        or "?" in v or "#" in v or len(v) > 200 for v in values
    ):
        raise ValueError("Invalid path prefixes")
    return values


def matching_prefix(path, prefixes):
    return next((p for p in sorted(prefixes, key=len, reverse=True)
                 if path.startswith(p)), None)


def locale_for(url, site):
    return matching_prefix(urlsplit(url).path, site.get("locale_prefixes", {}))


def preferred_order(url, site):
    path = urlsplit(url).path
    prefixes = site.get("preferred_path_prefixes", [])
    return next((i for i, p in enumerate(prefixes) if path.startswith(p)), len(prefixes))


def editorial_in_scope(url, site):
    """An opt-in editorial allowlist, independent of crawl/index coverage."""
    prefixes = site.get("editorial_path_prefixes")
    return prefixes is None or any(urlsplit(url).path.startswith(p) for p in prefixes)


def sitemap_policy(site):
    home = site["home"].rstrip("/")
    primary = canonical_url(site["sitemap"], home)
    policy = site.get("sitemap_readiness", {})
    if not isinstance(policy, dict):
        raise ValueError("Invalid sitemap policy")
    txt = policy.get("text_sitemap")
    aliases = policy.get("xml_aliases", [])
    advertised = policy.get("advertised_xml", primary)
    if not isinstance(aliases, list) or len(aliases) > 3:
        raise ValueError("Invalid XML aliases")
    endpoints = [primary, *aliases] + ([txt] if txt is not None else [])
    for url in endpoints:
        canonical_url(url, home)
    if len(set(endpoints)) != len(endpoints) or advertised not in [primary, *aliases]:
        raise ValueError("Invalid XML aliases or advertised XML endpoint")
    return primary, txt, aliases, advertised


def validate_site(site, require_sitemap=True):
    if not isinstance(site, dict) or not isinstance(site.get("id"), str) or not re.fullmatch(
        r"[a-z0-9][a-z0-9-]{0,39}", site["id"]
    ):
        raise ValueError("Invalid site identifier")
    home = site.get("home", "")
    h = urlsplit(home)
    if (h.scheme != "https" or not h.hostname or h.username or h.password
            or h.port is not None or h.path not in ("", "/") or h.query or h.fragment
            or h.hostname != h.netloc or "." not in h.hostname
            or h.hostname.endswith((".localhost", ".local", ".internal"))):
        raise ValueError("Expected external canonical HTTPS origin")
    if require_sitemap:
        sitemap_policy(site)
    if type(site.get("max_pages", 180)) is not int or not 1 <= site.get("max_pages", 180) <= MAX_PAGES:
        raise ValueError("Invalid page cap")
    for key in ("focus_path_contains", "preferred_path_prefixes", "category_path_prefixes",
                "excluded_path_prefixes"):
        path_prefixes(site.get(key, []))
    if "editorial_path_prefixes" in site:
        prefixes = path_prefixes(site["editorial_path_prefixes"])
        if (not prefixes or len(set(prefixes)) != len(prefixes)
                or any(p == "/" or not p.endswith("/") or "//" in p
                       or any(part in (".", "..") for part in p.split("/")) for p in prefixes)):
            raise ValueError("Editorial scope requires distinct explicit directory prefixes")
    if "pagination" in site:
        pagination = site["pagination"]
        if not isinstance(pagination, dict) or set(pagination) != {"paths", "query_parameter", "max_pages"}:
            raise ValueError("Invalid pagination policy")
        paths = path_prefixes(pagination["paths"], MAX_PAGINATION_PATHS)
        if (not paths or len(set(paths)) != len(paths)
                or any(not re.fullmatch(r"/[a-zA-Z0-9/_-]*", p) or "//" in p for p in paths)):
            raise ValueError("Pagination paths must be explicit, distinct public paths")
        parameter = pagination["query_parameter"]
        if not isinstance(parameter, str) or not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,39}", parameter):
            raise ValueError("Invalid pagination query parameter")
        if type(pagination["max_pages"]) is not int or not 1 <= pagination["max_pages"] <= MAX_PAGINATION_PAGES:
            raise ValueError("Invalid pagination crawl cap")
    locales = site.get("locale_prefixes", {})
    if not isinstance(locales, dict):
        raise ValueError("Invalid locale configuration")
    path_prefixes(list(locales))
    if any(not p.endswith("/") or p == "/" or not isinstance(v, str)
           or not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", v)
           for p, v in locales.items()):
        raise ValueError("Invalid locale prefix or language")
    if "language_routing" in site:
        from .language_policy import validate_language_routing
        validate_language_routing(site["language_routing"])
    if "content_localization" in site:
        from .content_localization import validate_content_localization
        validate_content_localization(site["content_localization"])
    cards = site.get("commercial_cards")
    if cards is not None:
        if not isinstance(cards, dict) or not path_prefixes(cards.get("path_prefixes", [])):
            raise ValueError("Commercial card scope must be explicit")
        if not re.fullmatch(r"[A-Z]{3}", cards.get("currency", "")):
            raise ValueError("Invalid configured currency")
        template = cards.get("purchase_path_template", "")
        if not re.fullmatch(r"/[a-zA-Z0-9/_-]*\{id\}/?", template):
            raise ValueError("Invalid configured purchase route")
        path_prefixes(cards.get("price_review_path_prefixes", []))
    for key in ("editorial_sections", "ignored_title_terms"):
        values = site.get(key, [])
        if not isinstance(values, list) or len(values) > 40 or any(
            not isinstance(v, str) or not v.strip() or len(v) > 300 for v in values
        ):
            raise ValueError("Invalid editorial policy")
    live = site.get("live_qa", {})
    if not isinstance(live, dict):
        raise ValueError("Invalid live QA policy")
    if type(live.get("response_header_audit", False)) is not bool:
        raise ValueError("Invalid response header audit opt-in")
    for key in ("robots_exclusions", "googlebot_samples"):
        path_prefixes(live.get(key, []))
    aliases = live.get("retired_aliases", {})
    if not isinstance(aliases, dict) or len(aliases) > 40:
        raise ValueError("Invalid retired alias policy")
    forbidden = tuple(site.get("excluded_path_prefixes", [])) + tuple(live.get("robots_exclusions", []))
    for source, target in aliases.items():
        if any(not isinstance(p, str) or len(p) > 200
               or not re.fullmatch(r"/[a-zA-Z0-9/_~-]*", p) or "//" in p
               or p.startswith(forbidden) for p in (source, target)):
            raise ValueError("Retired aliases require exact public paths")
        if source == target or target in aliases:
            raise ValueError("Retired aliases must have distinct final targets and no chains")
    groups = live.get("hreflang_groups", [])
    if not isinstance(groups, list) or len(groups) > MAX_PAGES:
        raise ValueError("Invalid alternate language groups")
    seen = set()
    for group in groups:
        if not isinstance(group, dict) or not 1 <= len(group) <= 30:
            raise ValueError("Invalid alternate language group")
        for label, url in group.items():
            if not re.fullmatch(r"(?:[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*|x-default)", label):
                raise ValueError("Invalid hreflang label")
            canonical_url(url, home)
        urls = {root_slash(url) for url in group.values()}
        if seen & urls:
            raise ValueError("Ambiguous alternate language groups")
        seen.update(urls)
    return site


def load_config(path, require_sitemap=True):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    sites = raw.get("sites")
    if not isinstance(sites, list) or not 1 <= len(sites) <= MAX_SITES:
        raise ValueError("Supply 1 to 8 authorized external site configurations")
    for site in sites:
        validate_site(site, require_sitemap)
    if len({s["id"] for s in sites}) != len(sites):
        raise ValueError("Duplicate site identifiers")
    return sites
