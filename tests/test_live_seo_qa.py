"""Synthetic, multi-language live-audit regressions."""
import unittest
from unittest.mock import patch

from growth_engine import live_seo_qa as qa
from growth_engine.robots import RobotsPolicy
from growth_engine.profiles import validate_site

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

    def test_configured_sitemap_coverage_does_not_fetch_omitted_urls(self):
        robots = RobotsPolicy("User-agent: *\nAllow: /")
        other = HOME + "/about/"
        group = {"en": GROUP["en"], "x-default": GROUP["en"], "fr": GROUP["fr"]}
        for case, groups, urls, counts in (
            ("all", [group], [GROUP["en"], GROUP["fr"]], (2, 2, 0, 0, 0)),
            ("partial", [group], [GROUP["en"]], (2, 1, 1, 1, 0)),
            ("absent", [group], [other], (2, 0, 2, 0, 1)),
            ("removed from policy", [{"en": GROUP["en"]}], [GROUP["en"]], (1, 1, 0, 0, 0)),
            ("no policy", None, [other], None),
        ):
            with self.subTest(case=case):
                site = {**SITE, "live_qa": {"hreflang_groups": groups} if groups is not None else {}}
                def fetch(url):
                    self.assertIn(url, urls)
                    alternates = next((g for g in groups or [] if url in g.values()), {})
                    return 200, url, page(url, "fr" if url == GROUP["fr"] else "en",
                                          alternates), "text/html", ""
                with patch.object(qa.core, "list_sitemap", return_value=urls), \
                     patch.object(qa.core, "robot_policy", return_value=(robots, None)), \
                     patch.object(qa.core, "get", side_effect=fetch) as get:
                    result = qa.perform(site, pause=0)
                self.assertEqual(result["status"], "pass")
                self.assertEqual([c.args[0] for c in get.call_args_list], urls)
                if counts is None:
                    self.assertNotIn("configured_hreflang_sitemap", result)
                else:
                    keys = ("configured_urls", "listed_urls", "missing_urls",
                            "partial_groups", "absent_groups")
                    self.assertEqual(result["configured_hreflang_sitemap"], dict(zip(keys, counts)))
                warnings = [w for w in result["warnings"]
                            if w["problem"] == "configured_hreflang_urls_outside_sitemap"]
                self.assertEqual(len(warnings), int(bool(counts and counts[2])))

    def test_partial_live_audit_never_reports_pass(self):
        urls = list(GROUP.values())
        robots = RobotsPolicy("User-agent: *\nAllow: /\nDisallow: /private/")
        with patch.object(qa.core, "list_sitemap", return_value=urls), \
             patch.object(qa.core, "robot_policy", return_value=(robots, None)), \
             patch.object(qa.core, "get", side_effect=lambda u: (
                 200, u, page(u), "text/html", "")):
            result = qa.perform({**SITE, "max_pages": 1}, pause=0)
        self.assertEqual(result["status"], "fail")

    def test_retired_alias_redirect_contract(self):
        target = HOME + "/en/catalog/"
        alias = HOME + "/old-catalog/"
        site = {**SITE, "live_qa": {"retired_aliases": {"/old-catalog/": "/en/catalog/"}}}
        robots = RobotsPolicy("User-agent: *\nAllow: /")
        for status, locations, expected in (
            (301, ["/en/catalog/"], []),
            (308, [target], []),
            (200, [], ["retired_alias_not_permanent_redirect"]),
            (302, [target], ["retired_alias_not_permanent_redirect"]),
            (301, ["/other/"], ["retired_alias_wrong_redirect_target"]),
            (301, ["https://elsewhere.invalid/en/catalog/"], ["retired_alias_wrong_redirect_target"]),
            (308, [target + "?extra=1"], ["retired_alias_wrong_redirect_target"]),
            (301, [target, target], ["retired_alias_wrong_redirect_target"]),
        ):
            with self.subTest(status=status, locations=locations):
                with patch.object(qa.core, "list_sitemap", return_value=[target]), \
                     patch.object(qa.core, "robot_policy", return_value=(robots, None)), \
                     patch.object(qa.core, "get", return_value=(200, target, page(target, "en", {}), "text/html", "")) as fetch, \
                     patch.object(qa, "retired_alias_probe", return_value=(status, locations)) as probe:
                    result = qa.perform(site, pause=0)
                fetch.assert_called_once_with(target)
                probe.assert_called_once_with(alias)
                self.assertEqual(result["retired_aliases"][0]["errors"], expected)
                self.assertEqual(result["status"], "fail" if expected else "pass")

    def test_retired_alias_probe_does_not_follow_location(self):
        from email.message import Message
        from io import BytesIO
        from urllib.error import HTTPError
        headers = Message()
        headers["Location"] = "https://other.invalid/private/"
        response = HTTPError(HOME + "/old/", 301, "Moved", headers, BytesIO())
        with patch.object(qa.ALIAS_OPENER, "open", side_effect=response) as request:
            self.assertEqual(qa.retired_alias_probe(HOME + "/old/"), (301, [headers["Location"]]))
        self.assertEqual(request.call_count, 1)
        self.assertIsNone(qa._NoAliasRedirect().redirect_request(None, None, 301, "", headers, headers["Location"]))

    def test_retired_alias_skips_blocked_and_unconfigured(self):
        target = HOME + "/en/catalog/"
        alias = HOME + "/old-catalog/"
        site = {**SITE, "live_qa": {"retired_aliases": {"/old-catalog/": "/en/catalog/"}}}
        robots = RobotsPolicy("User-agent: *\nDisallow: /old-catalog/")
        with patch.object(qa, "retired_alias_probe") as probe:
            self.assertEqual(qa.audit_retired_aliases(SITE, [], [], robots, 0), [])
            result = qa.audit_retired_aliases(site, [alias], [], robots, 0)
        probe.assert_not_called()
        self.assertIn("retired_alias_in_sitemap", result[0]["errors"])
        self.assertIn("retired_alias_target_not_audited_indexable", result[0]["errors"])
        self.assertIn("retired_alias_robots_disallowed", result[0]["errors"])

    def test_retired_alias_config_rejects_unsafe_paths_and_chains(self):
        for aliases in (
            {"/old/": "https://other.invalid/new/"},
            {"/old/": "/new/?private=1"},
            {"/../old/": "/new/"},
            {"/old/": "/old/"},
            {"/a/": "/b/", "/b/": "/c/"},
            {"/private/old/": "/new/"},
        ):
            with self.subTest(aliases=aliases), self.assertRaises(ValueError):
                validate_site({**SITE, "live_qa": {"retired_aliases": aliases, "robots_exclusions": ["/private/"]}})


if __name__ == "__main__":
    unittest.main()
