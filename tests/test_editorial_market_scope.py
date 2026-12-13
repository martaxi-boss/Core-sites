"""Synthetic evidence for opt-in market scope without limiting technical QA."""
import unittest

from growth_engine.gsc import GscRow
from growth_engine.planner import plan
from growth_engine.profiles import validate_site


HOME = "https://example.invalid"
ACTIVE = HOME + "/fr/catalog/alpha/"
PREPARED = HOME + "/de/catalog/alpha/"
ROOT = HOME + "/catalog/beta/"
SITE = {
    "id": "example", "home": HOME, "sitemap": HOME + "/map.xml",
    "locale_prefixes": {"/fr/": "fr-FR", "/de/": "de-DE"},
    "focus_path_contains": ["/catalog/"],
    "editorial_path_prefixes": ["/fr/"], "gsc_country": "fra",
}


def report(ideas=True):
    pages = [{"url": url, "title": "Synthetic category", "incoming_links": 1,
              "outbound_internal": []} for url in (ACTIVE, PREPARED, ROOT)]
    return {"page_signals": pages, "growth_opportunities": pages if ideas else [],
            "findings": [{"level": "important", "url": PREPARED,
                          "problem": "Missing canonical", "recommendation": "Review"}],
            "partial_scan": False}


class EditorialMarketTests(unittest.TestCase):
    def test_strict_scope_preserves_technical_coverage(self):
        rows = [GscRow(ACTIVE, "active", 0, 40, 9, "fra"),
                GscRow(PREPARED, "larger", 0, 900, 8, "fra"),
                GscRow(ROOT, "root", 0, 700, 8, "fra"),
                GscRow(ACTIVE, "foreign", 0, 1000, 7, "deu")]
        result = plan(report(), SITE, rows)
        self.assertEqual([x["url"] for x in result["briefs"]], [ACTIVE])
        self.assertEqual(result["briefs"][0]["gsc_query"], "active")
        self.assertIsNone(result["briefs"][0]["internal_link_suggestion"])
        self.assertTrue(any(x["url"] == PREPARED and x["kind"] == "technical"
                            for x in result["priority_queue"]))
        self.assertEqual(result["editorial_scope"]["path_prefixes"], ["/fr/"])

    def test_no_country_or_outside_country_does_not_invent_demand(self):
        rows = [GscRow(ACTIVE, "missing country", 0, 100, 8),
                GscRow(ACTIVE, "foreign", 0, 200, 8, "deu")]
        self.assertEqual(plan(report(False), SITE, rows)["briefs"], [])

    def test_no_fallback_to_prepared_or_default_paths(self):
        data = report()
        data["growth_opportunities"] = [p for p in data["growth_opportunities"]
                                        if p["url"] != ACTIVE]
        self.assertEqual(plan(data, SITE)["briefs"], [])
        other = {k: v for k, v in SITE.items() if k != "editorial_path_prefixes"}
        self.assertTrue(plan(data, other)["briefs"])

    def test_configuration_rejects_empty_or_ambiguous_scope(self):
        self.assertEqual(validate_site(SITE)["editorial_path_prefixes"], ["/fr/"])
        for bad in ([], ["/"], ["/fr"], ["/fr/", "/fr/"], ["/fr/../"]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_site({**SITE, "editorial_path_prefixes": bad})


if __name__ == "__main__":
    unittest.main()
