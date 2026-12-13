"""Offline regression for private property aggregates and aggregation boundaries."""
import contextlib
import copy
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from growth_engine import cli
from growth_engine.property_performance import load_property_performance


SITE = {"id": "test", "home": "https://example.invalid",
        "sitemap": "https://example.invalid/sitemap.xml"}
SCOPE = {"search_type": "web", "country": "all", "device": "all"}
CURRENT = "2026-01-08:2026-01-14"
PREVIOUS = "2026-01-01:2026-01-07"
EVIDENCE = {
    "schema_version": 1, "site": "test", "property": "sc-domain:example.invalid",
    "source": "owner_search_console_property_performance",
    "captured_on": "2026-01-17", "finalized_through": "2026-01-14", "scope": SCOPE,
    "current": {"window": CURRENT, "aggregation": "byProperty", "scope": SCOPE,
                "metrics": {"clicks": 2, "impressions": 70, "position": 11.5},
                "page_rows_sum": {"window": CURRENT, "aggregation": "byPage", "scope": SCOPE,
                                  "clicks": 6, "impressions": 81},
                "daily_property_sum": {"window": CURRENT, "aggregation": "byProperty",
                                       "scope": SCOPE, "clicks": 2, "impressions": 70}},
    "previous": {"window": PREVIOUS, "aggregation": "byProperty", "scope": SCOPE,
                 "metrics": {"clicks": 0, "impressions": 40, "position": 15}},
}
AUDIT = {"site": "test", "page_signals": [{"url": "https://example.invalid/"}],
         "pages_scanned": 1, "sitemap_urls": 1, "partial_scan": False,
         "findings": [], "growth_opportunities": []}


class PropertyPerformanceTests(unittest.TestCase):
    def load(self, data, site=SITE):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "performance.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return load_property_performance(path, site)

    def test_comparison_does_not_replace_property_totals(self):
        result = self.load(EVIDENCE)
        self.assertEqual(result["days_per_window"], 7)
        self.assertEqual(result["current"]["totals"]["clicks"], 2)
        self.assertEqual(result["change"]["impressions_percent"], 75)
        self.assertIsNone(result["change"]["clicks_percent"])
        self.assertEqual(result["change"]["position_change"], -3.5)
        separate = result["current"]["separate_observations"]
        self.assertEqual(separate["page_rows_sum"]["difference_from_property"]["clicks"], 4)
        self.assertEqual(separate["daily_property_sum"]["difference_from_property"]["clicks"], 0)

    def test_absence_and_zero_are_distinct(self):
        data = copy.deepcopy(EVIDENCE)
        data["previous"]["metrics"] = {"clicks": 0, "impressions": 0, "position": None}
        result = self.load(data)
        self.assertIsNone(result["change"]["impressions_percent"])
        self.assertIsNone(result["change"]["position_change"])
        self.assertIsNone(result["previous"]["totals"]["ctr_percent"])
        self.assertEqual(result["previous"]["separate_observations"], {})

    def test_rejects_mismatched_scope_incomplete_or_invalid_periods(self):
        changes = (
            ("property", "sc-domain:other.invalid"),
            ("finalized_through", "2026-01-13"),
            ("captured_on", "2026-01-13"),
            ("current", {**EVIDENCE["current"], "aggregation": "byPage"}),
            ("previous", {**EVIDENCE["previous"], "window": "2026-01-02:2026-01-07"}),
            ("previous", {**EVIDENCE["previous"], "scope": {**SCOPE, "device": "mobile"}}),
            ("current", {**EVIDENCE["current"],
                         "metrics": {"clicks": 3, "impressions": 2, "position": 2}}),
            ("current", {**EVIDENCE["current"],
                         "page_rows_sum": {**EVIDENCE["current"]["page_rows_sum"],
                                           "aggregation": "byProperty"}}),
        )
        for field, value in changes:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.load({**EVIDENCE, field: value})
        with self.assertRaises(ValueError):
            self.load(EVIDENCE, {**SITE, "gsc_country": "Portugal"})

    def test_cli_writes_private_only_and_rejects_ci(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "audit").mkdir()
            (root / "audit/test.json").write_text(json.dumps(AUDIT), encoding="utf-8")
            (root / "sites.json").write_text(json.dumps({"sites": [SITE]}), encoding="utf-8")
            (root / "performance.json").write_text(json.dumps(EVIDENCE), encoding="utf-8")
            args = ["cli", "--config", str(root / "sites.json"), "--audit-dir", str(root / "audit"),
                    "--out", str(root / "public"), "--property-performance-json",
                    str(root / "performance.json"), "--private-out", str(root / "private")]
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}), patch("sys.argv", args):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main(), 0)
                self.assertNotIn(CURRENT, output.getvalue())
            for file in (root / "public").iterdir():
                self.assertNotIn("property_performance_review", file.read_text())
                self.assertNotIn(CURRENT, file.read_text())
            report = json.loads((root / "private/test.private.json").read_text())
            self.assertEqual(report["property_performance_review"]["current"]["totals"]["clicks"], 2)
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), patch("sys.argv", args):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    cli.main()
                self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
