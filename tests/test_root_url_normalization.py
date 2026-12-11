"""Regression tests for the HTTPS origin / empty-path equivalence."""
import unittest
from unittest.mock import patch

import seo_growth_core as core
from growth_engine import live_seo_qa as qa, seo_readiness as readiness
from growth_engine.profiles import canonical_url, validate_site, root_slash
from growth_engine.robots import RobotsPolicy

HOME = "https://example.invalid"
SITE = {"id": "sample", "home": HOME, "sitemap": HOME + "/map.xml",
        "sitemap_readiness": {"text_sitemap": HOME + "/map.txt"}}


def xml(urls):
    return ("<urlset>" + "".join("<url><loc>" + u + "</loc></url>" for u in urls)
            + "</urlset>").encode()


def html(canonical, alternates=""):
    return ('<html lang="en"><meta name="viewport" content="width=device-width">'
            '<link rel="canonical" href="' + canonical + '">' + alternates
            + '</html>').encode()


class RootURLTests(unittest.TestCase):
    def test_root_is_normalized_and_nonroot_paths_are_distinct(self):
        for url in (HOME, HOME + "/"):
            self.assertEqual(core.safe_url(url, "example.invalid"), HOME + "/")
            self.assertEqual(root_slash(url), HOME + "/")
            canonical_url(url, HOME)
        for path in ("/category", "/category/", "/?a=b", "/#a"):
            self.assertEqual(root_slash(HOME + path), HOME + path)
        self.assertNotEqual(root_slash(HOME + "/category"), root_slash(HOME + "/category/"))

    def test_root_does_not_weaken_host_and_scheme_checks(self):
        for url in ("http://example.invalid", "https://foreign.invalid",
                    "https://name:password@example.invalid", "https://example.invalid:444"):
            self.assertIsNone(core.safe_url(url, "example.invalid"))
            with self.assertRaises(ValueError):
                canonical_url(url, HOME)
        for url in (HOME + "?a=b", HOME + "#a"):
            with self.assertRaises(ValueError):
                canonical_url(url, HOME)

    def test_crawler_keeps_root_and_normalizes_to_one_page(self):
        with patch.object(core, "get", return_value=(200, SITE["sitemap"],
                xml([HOME, HOME + "/", HOME + "/catalog"]), "application/xml", "")):
            self.assertEqual(core.list_sitemap(SITE["sitemap"], "example.invalid"),
                             [HOME + "/", HOME + "/catalog"])

    def test_readiness_xml_txt_parity_with_root_spelling_difference(self):
        def probe(url, host):
            if url == SITE["sitemap"]:
                return xml([HOME, HOME + "/catalog"]), "application/xml"
            if url == HOME + "/map.txt":
                return (HOME + "/\n" + HOME + "/catalog\n").encode(), "text/plain"
            return ("User-agent: *\nAllow: /\nSitemap: " + SITE["sitemap"]
                    + "\nSitemap: " + HOME + "/map.txt\n").encode(), "text/plain"
        crawl = {"site": "sample", "partial_scan": False, "pages_scanned": 2,
                 "page_signals": [{"url": HOME + "/"}, {"url": HOME + "/catalog"}]}
        with patch.object(readiness, "public_probe", side_effect=probe):
            result = readiness.inspect(SITE, crawl)
        self.assertEqual(result["status"], "pass", result["errors"])

    def test_xml_root_duplicates_and_query_remain_errors(self):
        for urls in ([HOME, HOME + "/"], [HOME + "?a=b"], [HOME + "#a"],
                     [HOME + "/catalog?x=y"], ["https://foreign.invalid"]):
            with self.subTest(urls=urls), self.assertRaises(ValueError):
                readiness.expand_xml(SITE["sitemap"], "example.invalid", xml(urls))

    def test_canonical_and_hreflang_root_only(self):
        alt = '<link rel="alternate" hreflang="en" href="' + HOME + '">'
        site = {**SITE, "live_qa": {"hreflang_groups": [{"en": HOME}]}}
        validate_site(site)
        self.assertEqual(qa.evaluate_public_page(HOME + "/", html(HOME, alt),
                                               site=site)["errors"], [])
        self.assertIn("canonical_missing_or_not_self",
                      qa.evaluate_public_page(HOME + "/catalog/", html(HOME + "/catalog"))["errors"])
        self.assertIn("canonical_missing_or_not_self",
                      qa.evaluate_public_page(HOME + "/", html(HOME + "?x=y"))["errors"])

    def test_live_audit_accepts_root_response_and_sample_spelling(self):
        robots = RobotsPolicy("User-agent: *\nAllow: /")
        site = {**SITE, "live_qa": {"googlebot_samples": ["/"]}}
        with patch.object(core, "list_sitemap", return_value=[HOME + "/"]), \
             patch.object(core, "robot_policy", return_value=(robots, None)), \
             patch.object(core, "get", return_value=(200, HOME, html(HOME), "text/html", "")), \
             patch.object(qa, "googlebot_sample", return_value={"status": 200,
                          "final_url": HOME, "errors": []}):
            self.assertEqual(qa.perform(site, pause=0)["status"], "pass")
