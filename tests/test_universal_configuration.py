"""External profile contract and independence from real sites."""
import json
from pathlib import Path
import tempfile
import unittest

from growth_engine.profiles import load_config, validate_site, sitemap_policy
from growth_engine.planner import preferred_order
from growth_engine.commercial import inspect_cards

ROOT = Path(__file__).resolve().parents[1]


class UniversalConfigurationTests(unittest.TestCase):
    def test_examples_are_distinct_and_not_live_targets(self):
        sites = load_config(ROOT / "examples/site-config.example.json")
        self.assertEqual(len(sites), 2)
        self.assertNotEqual(sites[0]["home"], sites[1]["home"])
        self.assertTrue(all(s["home"].endswith(".invalid") for s in sites))
        self.assertFalse((ROOT / "sites.json").exists())
        self.assertIsNone(sitemap_policy(sites[1])[1])
        self.assertEqual(sites[0]["commercial_cards"]["currency"], "USD")

    def test_explicit_preferences_and_no_default_commercial_policy(self):
        sites = load_config(ROOT / "examples/site-config.example.json")
        self.assertLess(preferred_order(sites[0]["home"] + "/en/catalog/", sites[0]),
                        preferred_order(sites[0]["home"] + "/fr/catalog/", sites[0]))
        self.assertIsNone(inspect_cards("<p>Example</p>", sites[1]["home"] + "/guides/a/"))

    def test_invalid_profiles_are_rejected(self):
        site = {"id": "test", "home": "https://example.invalid",
                "sitemap": "https://example.invalid/map.xml"}
        for changes in ({"id": "../escape"}, {"max_pages": 2501},
                        {"sitemap": "https://foreign.invalid/map.xml"},
                        {"locale_prefixes": {"/bad/": "unknown language"}}):
            with self.assertRaises(ValueError):
                validate_site({**site, **changes})
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sites.json"
            path.write_text(json.dumps({"sites": [site, site]}))
            with self.assertRaises(ValueError):
                load_config(path)
