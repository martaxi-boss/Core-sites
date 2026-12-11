"""Synthetic, multi-language live-audit regressions."""
import unittest
from unittest.mock import patch

from growth_engine import live_seo_qa as qa
from growth_engine.robots import RobotsPolicy

HOME = "https://www.example.invalid"
GROUP = {"en": HOME + "/en/catalog/", "fr": HOME + "/fr/catalog/",
         "x-default": HOME + "/catalog/"}
SITE = {"id": "example", "home": HOME, "sitemap": HOME + "/map.xml",
        "locale_prefixes": {"/en/": "en", "/fr/": "fr"},
        "live_qa": {"hreflang_groups": [GROUP], "robots_exclusions": ["/private/"]}}


def page(url, lang="en", group=GROUP):
    links = "".join(f'<link rel="alternate" hreflang="{k}" href="{v}">'
                    for k, v in group.items())
    return (f'<html lang="{lang}"><head><meta name="viewport" content="width=device-width">'
            f'<link rel="canonical" href="{url}">{links}'
            '<script type="application/ld+json">{"@type":"WebPage"}</script>'
            '</head><body><h1>Example</h1></body></html>').encode()


class LiveAuditTests(unittest.TestCase):
    def test_explicit_alternates_and_generic_languages(self):
        for label in ("en", "fr"):
            self.assertEqual(qa.expected_hreflang(GROUP[label], SITE), GROUP)
            self.assertEqual(qa.evaluate_public_page(
                GROUP[label], page(GROUP[label], label), site=SITE)["errors"], [])

    def test_missing_alternate_and_invalid_metadata(self):
        u = GROUP["fr"]
        html = page(u, "en", {"fr": u}).replace(b'{"@type":"WebPage"}', b'{bad json')
        result = qa.evaluate_public_page(u, html, "googlebot: noindex", SITE)
        self.assertIn("hreflang_en_wrong_or_missing", result["errors"])
        self.assertIn("document_language_inconsistent_with_explicit_locale", result["errors"])
        self.assertIn("invalid_jsonld_syntax", result["errors"])
        self.assertIn("noindex_on_public_sitemap_url", result["errors"])

    def test_single_language_site_requires_no_invented_alternates(self):
        u = "https://another.example.invalid/"
        self.assertEqual(qa.evaluate_public_page(u, page(u, "de", {}))["errors"], [])

    def test_longest_rule_and_googlebot_group(self):
        robots = RobotsPolicy("User-agent: *\nAllow: /\nDisallow: /private/\n"
                              "User-agent: Googlebot\nDisallow: /\nAllow: /catalog/")
        self.assertFalse(robots.can_fetch("SEO-Growth-Core/1.0", HOME + "/private/a"))
        self.assertTrue(robots.can_fetch("Googlebot", HOME + "/catalog/"))
        self.assertFalse(robots.can_fetch("Googlebot", HOME + "/elsewhere/"))

    def test_wildcard_and_equal_length_allow(self):
        robots = RobotsPolicy("User-agent: *\nDisallow: /temp/*\n"
                              "Allow: /temp/public$\nDisallow: /safe/\nAllow: /safe/")
        self.assertFalse(robots.can_fetch("Googlebot", HOME + "/temp/private"))
        self.assertTrue(robots.can_fetch("Googlebot", HOME + "/temp/public"))
        self.assertTrue(robots.can_fetch("Googlebot", HOME + "/safe/a"))

    def test_live_audit_never_fetches_private_routes_and_checks_reciprocity(self):
        urls = list(GROUP.values())
        robots = RobotsPolicy("User-agent: *\nAllow: /\nDisallow: /private/")
        def fetch(url):
            if url not in urls:
                raise AssertionError("Unexpected network target")
            return 200, url, page(url, "fr" if "/fr/" in url else "en"), "text/html", ""
        with patch.object(qa.core, "list_sitemap", return_value=urls), \
             patch.object(qa.core, "robot_policy", return_value=(robots, None)), \
             patch.object(qa.core, "get", side_effect=fetch) as get:
            result = qa.perform(SITE, pause=0)
        self.assertEqual(result["status"], "pass")
        self.assertEqual(get.call_count, 3)
        self.assertTrue(result["private_robots"][0]["googlebot_disallowed"])

    def test_partial_live_audit_never_reports_pass(self):
        urls = list(GROUP.values())
        robots = RobotsPolicy("User-agent: *\nAllow: /\nDisallow: /private/")
        with patch.object(qa.core, "list_sitemap", return_value=urls), \
             patch.object(qa.core, "robot_policy", return_value=(robots, None)), \
             patch.object(qa.core, "get", side_effect=lambda u: (
                 200, u, page(u), "text/html", "")):
            result = qa.perform({**SITE, "max_pages": 1}, pause=0)
        self.assertEqual(result["status"], "fail")


if __name__ == "__main__":
    unittest.main()
