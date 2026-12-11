import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from growth_engine import seo_readiness as readiness


HOME = "https://www.example.invalid"
PAGES = [HOME + "/", HOME + "/pt/", HOME + "/es/"]
SITE = {"id": "example-site", "home": HOME, "sitemap": HOME + "/sitemap.xml",
        "sitemap_readiness": {"text_sitemap": HOME + "/sitemap.txt"}}


def xml(pages):
    locs = "".join("<url><loc>" + url + "</loc></url>" for url in pages)
    return ('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + locs + "</urlset>").encode()


def crawl(pages=None, partial=False):
    items = pages if pages is not None else PAGES
    return {
        "site": "example-site", "sitemap_urls": len(items),
        "pages_scanned": len(items), "partial_scan": partial,
        "findings": [], "page_signals": [{"url": u} for u in items],
    }


def mock_probe(modified_txt=None, modified_robots=None):
    values = {
        "xml": (xml(PAGES), "application/xml"),
        "txt": (("\n".join(PAGES) + "\n").encode(), "text/plain"),
        "robots": ((
            "User-agent: *\nAllow: /\n\n"
            "Sitemap: " + HOME + "/sitemap.xml\n"
            "Sitemap: " + HOME + "/sitemap.txt\n"
        ).encode(), "text/plain"),
    }
    if modified_txt is not None:
        values["txt"] = (modified_txt.encode(), "text/plain")
    if modified_robots is not None:
        values["robots"] = (modified_robots.encode(), "text/plain")

    def callback(url, host):
        if not url.startswith(HOME + "/") or host != "www.example.invalid":
            raise AssertionError("Unexpected URL/host")
        if url.endswith("sitemap.xml"):
            return values["xml"]
        if url.endswith("sitemap.txt"):
            return values["txt"]
        if url.endswith("robots.txt"):
            return values["robots"]
        raise AssertionError("Unexpected URL")
    return callback


class UniversalReadinessTests(unittest.TestCase):
    def test_xml_txt_parity_and_googlebot_pass(self):
        with patch.object(readiness, "public_probe", side_effect=mock_probe()):
            report = readiness.inspect(SITE, crawl())
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["checks"]["xml_txt_parity"]["xml_urls"], 3)
        self.assertTrue(report["checks"]["xml_txt_parity"]["passed"])
        self.assertEqual(report["checks"]["robots"]["googlebot_denied"], 0)
        self.assertEqual(report["search_consoles"]["google"], "not_authenticated_in_this_audit")

    def test_txt_different_from_xml_is_a_real_failure(self):
        with patch.object(readiness, "public_probe",
                          side_effect=mock_probe(modified_txt="\n".join(PAGES[:2]))):
            report = readiness.inspect(SITE, crawl())
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["checks"]["xml_txt_parity"]["passed"])
        self.assertTrue(any("mismatch" in e.lower() for e in report["errors"]))

    def test_googlebot_disallowed_is_a_real_failure(self):
        robots = ("User-agent: Googlebot\nDisallow: /\n"
                  "User-agent: *\nAllow: /\n"
                  "Sitemap: " + HOME + "/sitemap.xml\n"
                  "Sitemap: " + HOME + "/sitemap.txt\n")
        with patch.object(readiness, "public_probe", side_effect=mock_probe(modified_robots=robots)):
            report = readiness.inspect(SITE, crawl())
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["checks"]["robots"]["googlebot_denied"], 3)

    def test_absent_txt_declaration_is_failure(self):
        robots = ("User-agent: *\nAllow: /\n"
                  "Sitemap: " + HOME + "/sitemap.xml\n")
        with patch.object(readiness, "public_probe", side_effect=mock_probe(modified_robots=robots)):
            report = readiness.inspect(SITE, crawl())
        self.assertEqual(report["status"], "fail")
        self.assertTrue(any("does not advertise all" in e for e in report["errors"]))

    def test_incomplete_html_crawl_is_failure(self):
        with patch.object(readiness, "public_probe", side_effect=mock_probe()):
            report = readiness.inspect(SITE, crawl(partial=True))
        self.assertEqual(report["status"], "fail")
        self.assertIn("HTML crawl is partial or incomplete", report["errors"])

    def test_missing_endpoint_never_silently_passes(self):
        def broken(url, host):
            if url.endswith("sitemap.txt"):
                raise TimeoutError("fail")
            return mock_probe()(url, host)
        with patch.object(readiness, "public_probe", side_effect=broken):
            report = readiness.inspect(SITE, crawl())
        self.assertEqual(report["status"], "fail")
        self.assertIsNone(report["checks"]["txt"]["http"])


    def alias_policy(self):
        return {
            **SITE, "sitemap_readiness": {
                "text_sitemap": HOME + "/sitemap.txt",
                "xml_aliases": [HOME + "/sitemap-search.xml"],
                "advertised_xml": HOME + "/sitemap-search.xml",
            },
        }

    def alias_probe(self, alias_pages=PAGES, declare_alias=True):
        advertised = "/sitemap-search.xml" if declare_alias else "/sitemap.xml"
        robots = (
            "User-agent: *\nAllow: /\nSitemap: " + HOME + advertised
            + "\nSitemap: " + HOME + "/sitemap.txt\n"
        )
        def probe(url, host):
            if url == HOME + "/sitemap-search.xml":
                return xml(alias_pages), "application/xml"
            return mock_probe(modified_robots=robots)(url, host)
        return probe

    def test_advertised_xml_alias_is_validated_not_assumed(self):
        with patch.object(readiness, "public_probe", side_effect=self.alias_probe()):
            report = readiness.inspect(self.alias_policy(), crawl())
        self.assertEqual(report["status"], "pass", report["errors"])
        self.assertTrue(report["checks"]["xml_aliases"][0]["passed"])
        self.assertTrue(report["checks"]["robots"]["declares_xml"])
        self.assertFalse(report["checks"]["robots"]["primary_xml_declared"])

    def test_mismatched_advertised_alias_remains_failure(self):
        with patch.object(readiness, "public_probe", side_effect=self.alias_probe(PAGES[:2])):
            report = readiness.inspect(self.alias_policy(), crawl())
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["checks"]["xml_aliases"][0]["passed"])
        self.assertTrue(report["checks"]["xml_txt_parity"]["passed"])

    def test_missing_advertised_alias_declaration_remains_failure(self):
        with patch.object(readiness, "public_probe", side_effect=self.alias_probe(declare_alias=False)):
            report = readiness.inspect(self.alias_policy(), crawl())
        self.assertEqual(report["status"], "fail")
        self.assertFalse(report["checks"]["robots"]["declares_xml"])

    def test_alias_timeout_and_duplicates_are_not_hidden_by_primary(self):
        for pages in (PAGES + [PAGES[0]], []):
            with patch.object(readiness, "public_probe", side_effect=self.alias_probe(pages)):
                report = readiness.inspect(self.alias_policy(), crawl())
            self.assertEqual(report["status"], "fail")
        def broken(url, host):
            if url.endswith("/sitemap-search.xml"):
                raise TimeoutError("unavailable")
            return self.alias_probe()(url, host)
        with patch.object(readiness, "public_probe", side_effect=broken):
            report = readiness.inspect(self.alias_policy(), crawl())
        self.assertEqual(report["status"], "fail")

    def test_reusable_endpoint_policy_rejects_untrusted_aliases(self):
        other = {"id": "future-site", "home": "https://example.test",
                 "sitemap": "https://example.test/map.xml"}
        self.assertIsNone(readiness.sitemap_endpoints(other)[1])
        for bad in ("http://example.test/map2.xml", "https://foreign.test/map2.xml",
                    "https://example.test/map2.xml?key=private", "https://example.test/map.xml"):
            other["sitemap_readiness"] = {"xml_aliases": [bad], "advertised_xml": bad}
            with self.assertRaises(ValueError):
                readiness.sitemap_endpoints(other)

    def test_independent_site_ids_and_optional_txt(self):
        site = {**SITE, "id": "another-site", "sitemap_readiness": {}}
        data = {**crawl(), "site": "another-site"}
        with patch.object(readiness, "public_probe", side_effect=mock_probe()):
            result = readiness.inspect(site, data)
        self.assertEqual(result["status"], "pass")
        self.assertIsNone(result["checks"]["xml_txt_parity"]["passed"])
        self.assertEqual(result["site"], "another-site")

    def test_nested_xml_index_and_duplicate_urls(self):
        child = HOME + "/map-part.xml"
        index = ('<sitemapindex><sitemap><loc>' + child +
                 '</loc></sitemap></sitemapindex>').encode()
        with patch.object(readiness, "public_probe", return_value=(xml(PAGES), "application/xml")):
            self.assertEqual(readiness.expand_xml(SITE["sitemap"], "www.example.invalid", index), PAGES)
        with patch.object(readiness, "public_probe", return_value=(xml(PAGES + PAGES), "application/xml")):
            with self.assertRaises(ValueError):
                readiness.expand_xml(SITE["sitemap"], "www.example.invalid", index)


if __name__ == "__main__":
    unittest.main()
