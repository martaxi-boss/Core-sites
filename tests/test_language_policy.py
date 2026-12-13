import copy
import json
from pathlib import Path
import unittest

from growth_engine.language_policy import validate_language_routing, resolve_language, localized_path
from growth_engine.geo_country import CountryTable, public_client_ip, trusted_country
from growth_engine.profiles import load_config, validate_site

ROOT = Path(__file__).resolve().parents[1]
VECTORS = json.loads((ROOT / "examples/language-routing-vectors.json").read_text())


class UniversalLanguageTests(unittest.TestCase):
    def test_shared_contract(self):
        for path, country, lang, source, prefix, root, cache, *enabled in VECTORS["cases"]:
            with self.subTest(path=path, country=country, enabled=enabled):
                policy = {**VECTORS["policy"], "enabled": enabled[0] if enabled else True}
                self.assertEqual(resolve_language(policy, path, country), {
                    "language": lang, "source": source, "prefix": prefix,
                    "base_path": root, "cache_control": cache,
                })
        for prefix, path, expected in VECTORS["paths"]:
            self.assertEqual(localized_path(VECTORS["policy"], prefix, path), expected)

    def test_invalid_profiles(self):
        p = VECTORS["policy"]
        for changes in (
            {"fallback_language": "xx"},
            {"country_languages": {"ca": "fr"}},
            {"country_languages": {"CA\n": "fr"}},
            {"locale_prefixes": {"/en/": "en\n", "/fr/": "fr"}},
            {"country_languages": {"CA": "xx"}},
            {"locale_prefixes": {"/en/": "en", "/en/us/": "en"}},
            {"locale_prefixes": {"/": "en"}},
            {"public_paths": ["//foreign.invalid"]},
            {"public_prefixes": ["/"]},
            {"public_paths": ["/en/catalog"]},
            {"public_paths": ["/", "/accueil"]},
            {"excluded_prefixes": None},
            {"localized_home_paths": {"/fr/": "/it/start"}},
            {"enabled": 1},
            {"unknown_key": True},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_language_routing({**p, **changes})

    def test_different_consumer_and_seo_independence(self):
        a,b = load_config(ROOT / "examples/site-config.example.json")
        self.assertIn("language_routing", a)
        self.assertNotIn("language_routing", b)
        self.assertEqual(a["locale_prefixes"], {"/en/": "en", "/fr/": "fr"})
        policy = copy.deepcopy(VECTORS["policy"])
        policy.update(country_languages={"JP":"ja"}, locale_prefixes={"/ja/":"ja","/en/":"en"},
                      localized_home_paths={}, default_language="ja", fallback_language="en")
        self.assertEqual(resolve_language(policy,"/catalog","JP")["language"],"ja")
        self.assertEqual(resolve_language(VECTORS["policy"],"/catalog","JP")["language"],"en")
        with self.assertRaises(ValueError):
            validate_site({**a, "language_routing": {**policy, "fallback_language":"xx"}})

    def test_local_ip_trust(self):
        # Synthetic addresses, no connection or actual location assertion.
        self.assertEqual(str(public_client_ip("8.8.8.8","1.1.1.1")), "8.8.8.8")
        self.assertIsNone(public_client_ip("127.0.0.1","8.8.8.8"))
        self.assertEqual(str(public_client_ip("127.0.0.1","8.8.8.8",trusted_proxies=("127.0.0.1",))), "8.8.8.8")
        self.assertIsNone(public_client_ip("127.0.0.1","8.8.8.8, 1.1.1.1",trusted_proxies=("127.0.0.1",)))
        self.assertIsNone(public_client_ip("127.0.0.1","10.0.0.1",trusted_proxies=("127.0.0.1",)))
        self.assertIsNone(public_client_ip("224.0.0.1"))
        self.assertIsNone(trusted_country("8.8.8.8","CA",trusted_proxies=("127.0.0.1",)))
        self.assertEqual(trusted_country("::1","CA",trusted_proxies=("::1",)), "CA")
        self.assertIsNone(trusted_country("::1","CA,FR",trusted_proxies=("::1",)))

    def test_offline_country_ranges(self):
        rows = [("8.8.8.0","8.8.8.255","CA"),
                ("9.9.9.0","9.9.9.255","IT"),
                ("2001:4860::","2001:4860::ff","CA")]
        table = CountryTable(rows, ("CA",))
        self.assertEqual(table.lookup("8.8.8.8"),"CA")
        self.assertEqual(table.lookup("2001:4860::1"),"CA")
        self.assertEqual(table.lookup("::ffff:8.8.8.8"),"CA")
        self.assertIsNone(table.lookup("9.9.9.9"))
        self.assertIsNone(table.lookup("10.0.0.1"))
        self.assertEqual(table.nginx_geo_lines(),("8.8.8.0/24 CA;","2001:4860::/120 CA;"))
        for bad in (rows[:2], rows + [rows[0]], [("9.9.9.0","8.8.8.0","CA"),rows[2]]):
            with self.assertRaises(ValueError):
                CountryTable(bad,("CA",))
        with self.assertRaises(ValueError):
            CountryTable(rows,("ZZ",))
        with self.assertRaises(ValueError):
            CountryTable([rows[0],("::ffff:8.8.8.0","::ffff:8.8.8.255","CA")],("CA",))


if __name__ == "__main__":
    unittest.main()
