"""Synthetic regression for dated, incomplete Search Console indexing examples."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from growth_engine import cli
from growth_engine.indexing import review_indexing


SITE = {"id": "test", "home": "https://example.invalid",
        "sitemap": "https://example.invalid/sitemap.xml"}
CURRENT = "https://example.invalid/products/current"
OLD = "https://example.invalid/products/retired"
AUDIT = {"site": "test", "page_signals": [{"url": "https://example.invalid/"},
                                            {"url": CURRENT}],
         "pages_scanned": 2, "sitemap_urls": 2, "partial_scan": False,
         "findings": [], "growth_opportunities": []}
EVIDENCE = {
    "schema_version": 1, "site": "test", "property": "sc-domain:example.invalid",
    "source": "owner_search_console_indexing_examples",
    "captured_on": "2026-12-11", "updated_on": "2026-12-07",
    "site_changed_on": "2026-12-10",
    "groups": [{"reason": "Discovered, not indexed", "reported_count": 154,
                "example_urls": [OLD, CURRENT, "https://example.invalid"]}],
}


class IndexingReconciliationTests(unittest.TestCase):
    def test_old_snapshot_does_not_infer_current_block(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "examples.json"
            path.write_text(json.dumps(EVIDENCE))
            result = review_indexing(path, SITE, AUDIT)
        self.assertEqual(result["snapshot_relation"], "predates_site_change")
        self.assertEqual(result["examples_shown"], 3)
        self.assertEqual(result["in_current_sitemap"], 2)
        self.assertEqual(result["outside_current_sitemap"], 1)
        self.assertEqual(result["groups"][0]["outside_current_sitemap"], [OLD])
        self.assertEqual(result["groups"][0]["reported_count"], 154)
        self.assertNotIn("indexed", result["groups"][0])

    def test_rejects_bad_scope_duplicate_and_partial_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "examples.json"
            for change in (
                {"property": "sc-domain:other.invalid"},
                {"updated_on": "2026-12-12"},
                {"groups": [{**EVIDENCE["groups"][0], "example_urls": [OLD, OLD]}]},
                {"groups": [{**EVIDENCE["groups"][0],
                             "example_urls": ["https://other.invalid/private"]}]},
            ):
                path.write_text(json.dumps({**EVIDENCE, **change}))
                with self.assertRaises(ValueError):
                    review_indexing(path, SITE, AUDIT)
            path.write_text(json.dumps(EVIDENCE))
            with self.assertRaises(ValueError):
                review_indexing(path, SITE, {**AUDIT, "partial_scan": True})

    def test_cli_keeps_examples_private_and_rejects_ci_import(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "audit").mkdir()
            (root / "audit/test.json").write_text(json.dumps(AUDIT))
            (root / "sites.json").write_text(json.dumps({"sites": [SITE]}))
            (root / "examples.json").write_text(json.dumps(EVIDENCE))
            args = ["cli", "--config", str(root / "sites.json"), "--audit-dir", str(root / "audit"),
                    "--out", str(root / "public"), "--indexing-examples-json", str(root / "examples.json"),
                    "--private-out", str(root / "private")]
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}), patch("sys.argv", args):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main(), 0)
                self.assertNotIn(OLD, output.getvalue())
            for file in (root / "public").iterdir():
                self.assertNotIn(OLD, file.read_text())
            private = json.loads((root / "private/test.private.json").read_text())
            self.assertEqual(private["indexing_examples_review"]["outside_current_sitemap"], 1)
            self.assertIn(OLD, json.dumps(private))
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), patch("sys.argv", args):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    cli.main()
                self.assertEqual(exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
