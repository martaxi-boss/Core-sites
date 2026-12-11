"""Synthetic-only tests for private aggregate evidence intake."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from growth_engine import cli
from growth_engine.baseline import load_baseline

SITE = {"id": "test", "home": "https://www.example.invalid",
        "focus_path_contains": ["/products/"], "gsc_profile": "early_site",
        "sitemap": "https://www.example.invalid/sitemap.xml",
        "sitemap_readiness": {"text_sitemap": "https://www.example.invalid/sitemap.txt"}}
QUERY = "synthetic-secret-query"
SNAPSHOT = {
    "schema_version": 1, "site": "test", "property": "sc-domain:example.invalid",
    "source": "owner_search_console_screenshots", "captured_on": "2026-01-20",
    "performance": {"period_label": "3 months", "clicks": 2, "impressions": 125,
                    "observed_queries": [QUERY, QUERY]},
    "indexing": {"sitemap": SITE["home"] + "/sitemap.txt", "updated_on": "2026-01-19",
                 "indexed": 9, "not_indexed": 1},
    "sitemaps": {"txt": {"status": "success", "last_reported_read": "2026-01-20",
                         "discovered": 10},
                 "xml": {"status": "could_not_fetch", "last_reported_read": "2026-01-18",
                         "discovered": 0}},
}
AUDIT = {"page_signals": [], "findings": [], "growth_opportunities": [],
         "pages_scanned": 10, "sitemap_urls": 10, "partial_scan": False}


class BaselineTests(unittest.TestCase):
    def test_baseline_accepts_only_observations(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "baseline.json"
            path.write_text(json.dumps(SNAPSHOT))
            result = load_baseline(path, SITE)
            self.assertEqual(result["performance"]["ctr_percent"], 1.6)
            self.assertEqual(result["indexing"]["coverage_percent"], 90)
            self.assertIsNone(result["performance"]["average_position"])
            self.assertEqual(result["performance"]["observed_queries"], [QUERY])
            self.assertEqual(result["sitemaps"]["xml"]["status"], "could_not_fetch")

    def test_rejects_bad_scope_and_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "baseline.json"
            for changes in ({"property": "sc-domain:another.invalid"},
                            {"performance": {**SNAPSHOT["performance"], "clicks": 126}},
                            {"indexing": {**SNAPSHOT["indexing"], "indexed": True}},
                            {"indexing": {**SNAPSHOT["indexing"], "updated_on": "2026-01-21"}}):
                path.write_text(json.dumps({**SNAPSHOT, **changes}))
                with self.assertRaises(ValueError):
                    load_baseline(path, SITE)

    def test_baseline_cli_keeps_private_data_out_of_public_reports_and_logs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            audit, public, private = root / "audit", root / "public", root / "private"
            audit.mkdir()
            (audit / "test.json").write_text(json.dumps(AUDIT))
            (root / "sites.json").write_text(json.dumps({"sites": [SITE]}))
            (root / "baseline.json").write_text(json.dumps(SNAPSHOT))
            args = ["cli", "--config", str(root / "sites.json"), "--audit-dir", str(audit),
                    "--out", str(public), "--baseline-json", str(root / "baseline.json"),
                    "--private-out", str(private)]
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}), patch("sys.argv", args):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main(), 0)
                self.assertNotIn(QUERY, output.getvalue())
            for path in public.iterdir():
                self.assertNotIn(QUERY, path.read_text())
                self.assertNotIn("aggregate_baseline", path.read_text())
            report = json.loads((private / "test.private.json").read_text())
            self.assertEqual(report["aggregate_baseline"]["indexing"]["indexed"], 9)
            self.assertEqual(report["plan"]["gsc"]["status"], "not_connected")
            self.assertIsNone(report["possible_query_overlaps"])
            self.assertEqual(report["plan"]["briefs"], [])

    def test_ci_and_public_only_reject_baseline_flag(self):
        base = ["cli", "--config", "unused", "--audit-dir", "unused", "--out", "unused",
                "--baseline-json", "unused"]
        for github, args in (("true", base + ["--private-out", "unused"]), ("false", base)):
            with patch.dict(os.environ, {"GITHUB_ACTIONS": github}), patch("sys.argv", args):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    cli.main()
                self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
