"""Synthetic accessibility and bounded pagination evidence regressions."""
import unittest
from unittest.mock import patch
from email.message import Message

import seo_growth_core as core
from growth_engine.profiles import validate_site
from growth_engine.robots import RobotsPolicy

HOME = "https://example.invalid"
ROOT = HOME + "/listing"
PRODUCT = HOME + "/item/42"
PAGE2 = ROOT + "?page=2"
PAGE3 = ROOT + "?page=3"
SITE = {"id": "sample", "home": HOME, "sitemap": HOME + "/map.xml",
        "max_pages": 10, "pagination": {"paths": ["/listing"],
        "query_parameter": "page", "max_pages": 10}}
PAGES = [HOME + "/", ROOT, PRODUCT]
ROBOTS = RobotsPolicy("User-agent: *\nAllow: /\nDisallow: /private/")


def html(url, links="", images=""):
    return ('<html><title>' + url + '</title><meta name="description" content="' + url
            + '"><link rel="canonical" href="' + url + '"><h1>Example</h1>'
            + links + images + (" text" * 150) + '</html>').encode()


def run_audit(site=SITE, robots=ROBOTS, fail=False):
    responses = {PAGES[0]: html(PAGES[0], '<a href="/listing">Listing</a>'),
                 ROOT: html(ROOT, '<a href="?page=2">Next</a><a href="?page=2&sort=name">Filter</a>'
                                 '<a href="/private/?page=2">Private</a><a href="https://else.invalid/listing?page=2">Other</a>'
                                 '<a href="?page=02">Noncanonical</a>'),
                 PAGE2: html(PAGE2, '<a href="?page=3">Next</a>'),
                 PAGE3: html(PAGE3, '<a href="/item/42">Product</a><a href="?page=2">Back</a>'),
                 PRODUCT: html(PRODUCT, images='<img alt="" src="/decoration.png">')}
    called = []
    def fetch(url, **kwargs):
        called.append(url)
        if url not in responses:
            raise AssertionError("Unexpected target: " + url)
        if "?" in url:
            assert kwargs["opener"] is core.PAGINATION_OPENER
        if fail and url == PAGE2:
            raise ValueError("fetch failed")
        return 200, url, responses[url], "text/html", ""
    with patch.object(core, "list_sitemap", return_value=PAGES), \
         patch.object(core, "robot_policy", return_value=(robots, None)), \
         patch.object(core, "get", side_effect=fetch):
        result = core.audit(site, pause=0)
    return result, called


class PaginationAltTests(unittest.TestCase):
    def test_explicit_empty_is_distinct_from_missing_and_whitespace(self):
        p = core.PageParser()
        p.feed('<img src="a"><img alt="" src="b"><img alt="Meaningful" src="c">'
               '<img alt=" " src="d">')
        self.assertEqual(p.image_count, 4)
        self.assertEqual(p.missing_image_alt, 2)
        self.assertEqual(p.empty_image_alt, 1)

    def test_opt_in_pagination_resolves_real_incoming_link(self):
        validate_site(SITE)
        report, called = run_audit()
        self.assertEqual(called, PAGES + [PAGE2, PAGE3])
        self.assertEqual(report["pages_scanned"], 3)
        self.assertEqual(report["link_audit"]["pages_scanned"], 2)
        self.assertTrue(report["link_audit"]["complete"])
        signals = {x["url"]: x for x in report["page_signals"]}
        self.assertEqual(signals[PRODUCT]["incoming_links"], 1)
        self.assertEqual(signals[PRODUCT]["empty_image_alt"], 1)
        self.assertEqual(signals[PRODUCT]["missing_image_alt"], 0)
        self.assertFalse(any("No incoming links" in x["problem"] for x in report["findings"]))
        self.assertFalse(any("lack alt" in x["problem"] for x in report["findings"]))

    def test_no_opt_in_does_not_fetch_any_query(self):
        site = {k:v for k,v in SITE.items() if k != "pagination"}
        report, called = run_audit(site)
        self.assertEqual(called, PAGES)
        self.assertFalse(report["link_audit"]["enabled"])
        self.assertTrue(any(x["url"] == PRODUCT and "No incoming links" in x["problem"]
                            for x in report["findings"]))

    def test_cap_robots_and_failed_fetch_are_not_full_link_coverage(self):
        blocked = RobotsPolicy("User-agent: *\nAllow: /\nDisallow: /listing?page=")
        cases = [({**SITE,"pagination":{**SITE["pagination"],"max_pages":1}},ROBOTS,False),
                 (SITE,blocked,False),(SITE,ROBOTS,True)]
        for site, robots, fail in cases:
            report, _ = run_audit(site, robots, fail)
            self.assertFalse(report["link_audit"]["complete"])
            self.assertTrue(any("pagination link audit incomplete" in x["problem"] for x in report["findings"]))
            self.assertFalse(any("No incoming links" in x["problem"] for x in report["findings"]))

    def test_exact_numeric_query_and_no_redirects(self):
        for href in ("?page=2&sort=x", "?page=01", "?page=1", "?page=-2",
                     "?page=2#x", "https://else.invalid/listing?page=2",
                     "https://example.invalid:443/listing?page=2", "/private/?page=2"):
            self.assertIsNone(core.pagination_target(href, ROOT, "example.invalid", {"/listing"}, "page"))
        self.assertEqual(core.pagination_target("?page=2",ROOT,"example.invalid",{"/listing"},"page"),PAGE2)
        self.assertIsNone(core.direct_link("?filter=x","example.invalid",ROOT))
        self.assertEqual(core.direct_link("/item/42#detail","example.invalid",ROOT),PRODUCT)
        with self.assertRaises(ValueError):
            core.NoPaginationRedirect().redirect_request(core.Request(PAGE2),None,302,"Found",Message(),HOME+"/private/")

    def test_invalid_configurations_are_rejected(self):
        for override in ({"max_pages":101},{"max_pages":True},{"paths":[]},
                         {"paths":["/listing?token=x"]},{"query_parameter":"page&secret"}):
            with self.assertRaises(ValueError):
                validate_site({**SITE,"pagination":{**SITE["pagination"],**override}})
