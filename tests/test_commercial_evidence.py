"""Synthetic tests: private page data and public purchase-path checks."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from growth_engine import cli
from growth_engine.commercial import inspect_cards, issues
from growth_engine.page_metrics import review_pages
from growth_engine.planner import commercial_price_queue

PAGE = "https://www.example.invalid/pt/products/alpha/"
SITE = {"id": "test", "home": "https://www.example.invalid",
        "focus_path_contains": ["/products/"]}
AUDIT = {"page_signals": [{"url": PAGE, "title": "Equipment"}], "findings": [],
         "growth_opportunities": [], "pages_scanned": 1, "sitemap_urls": 1,
         "partial_scan": False}
SCOPE = "synthetic-private-filter; Web; 28 days; all countries and devices"
TABLE = ("Páginas principais;Cliques;Impressões;CTR;Posição\n"
         + PAGE + ";0;12345;0%;8,5\n")
POLICY = {"path_prefixes": ["/pt/products/", "/es/products/"],
          "currency": "EUR", "purchase_path_template": "/go/{id}/",
          "price_review_path_prefixes": ["/pt/products/"]}
CARD = ('<article data-offer-card data-offer-id="123" data-price="450.00" data-currency="EUR">'
        '<img data-product-image src="https://images.example.invalid/a.jpg" alt="Equipment">'
        '<a href="/go/123/" rel="sponsored nofollow noopener">Price</a></article>')


class PageMetricsTests(unittest.TestCase):
    def test_native_zip_without_joining_queries(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "gsc.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("Páginas.csv", TABLE)
                archive.writestr("Consultas.csv", "Query,Clicks,Impressions,Position\nsecret,1,1,1")
            result = review_pages(path, SITE, AUDIT, SCOPE)
            self.assertEqual(result["matched_pages"], 1)
            self.assertEqual(result["rows"][0]["position"], 8.5)
            self.assertEqual(result["rows"][0]["impressions"], 12345)
            self.assertEqual(len(result["commercial_review"]), 1)
            self.assertNotIn("secret", json.dumps(result))

    def test_conflicting_duplicates_are_not_summed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pages.csv"
            path.write_text(TABLE + PAGE + ";3;12345;1%;8,5\n")
            with self.assertRaises(ValueError):
                review_pages(path, SITE, AUDIT, SCOPE)

    def test_rejects_joint_and_unknown_url(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pages.csv"
            for table in (TABLE.replace(PAGE, "https://other.invalid/"),
                          "Page,Query,Clicks,Impressions,Position\n"+PAGE+",query,0,20,7"):
                path.write_text(table)
                with self.assertRaises(ValueError):
                    review_pages(path, SITE, AUDIT, SCOPE)

    def test_private_cli_no_leakage_and_no_fake_joint_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            audit, public, private = root/"audit", root/"public", root/"private"
            audit.mkdir()
            (audit/"test.json").write_text(json.dumps(AUDIT))
            (root/"sites.json").write_text(json.dumps({"sites": [SITE]}))
            (root/"pages.csv").write_text(TABLE)
            args = ["cli", "--config", str(root/"sites.json"), "--audit-dir", str(audit),
                    "--out", str(public), "--page-export", str(root/"pages.csv"),
                    "--page-export-scope", SCOPE, "--private-out", str(private)]
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}), patch("sys.argv", args):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main(), 0)
                self.assertNotIn("12345", output.getvalue())
                self.assertNotIn(SCOPE, output.getvalue())
            for path in public.iterdir():
                self.assertNotIn("12345", path.read_text())
                self.assertNotIn(SCOPE, path.read_text())
            report = json.loads((private/"test.private.json").read_text())
            self.assertEqual(report["page_export_review"]["matched_pages"], 1)
            self.assertEqual(report["plan"]["gsc"]["status"], "not_connected")
            self.assertEqual(report["plan"]["briefs"], [])
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), patch("sys.argv", args):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                    cli.main()
                self.assertEqual(exc.exception.code, 2)


class CommercialCardsTests(unittest.TestCase):
    def test_complete_card_no_findings(self):
        result = inspect_cards("<section data-catalog-explorer>"+CARD+"</section>", PAGE, POLICY)
        self.assertEqual(result["cards"], 1)
        self.assertEqual(result["price_cards"], 1)
        self.assertEqual(result["affiliate_cta_cards"], 1)
        self.assertEqual(issues(result), [])

    def test_invalid_markup_and_duplicate_id(self):
        bad = CARD.replace("450.00", "NaN").replace("https://", "http://").replace("/go/123/", "/go/999/")
        result = inspect_cards("<section data-catalog-explorer>"+CARD+bad+"</section>", PAGE, POLICY)
        self.assertEqual(result["cards"], 2)
        self.assertEqual(result["duplicate_card_ids"], 1)
        self.assertEqual(len(issues(result)), 4)

    def test_missing_markup_is_unknown_not_empty(self):
        self.assertIsNone(inspect_cards("<p>other layout</p>", PAGE, POLICY))
        self.assertIsNone(inspect_cards("<section data-catalog-explorer>"+CARD+"</section>", "https://www.example.invalid/", POLICY))
        empty = inspect_cards('<section data-catalog-explorer><div class="empty-state--catalog"></div></section>', PAGE, POLICY)
        self.assertTrue(empty["empty_catalog"])
        self.assertEqual(len(issues(empty)), 1)


class CommercialPriorityTests(unittest.TestCase):
    def test_price_review_uses_pt_once_and_does_not_mutate(self):
        observations = [
            {"url": PAGE, "commercial_cards": {"cards": 17, "old_price_notices": 10}},
            {"url": PAGE.replace("/pt/", "/es/"),
             "commercial_cards": {"cards": 17, "old_price_notices": 10}},
            {"url": PAGE.replace("alpha/", "cavitation/"),
             "commercial_cards": {"cards": 20, "old_price_notices": 16}},
            {"url": PAGE.replace("alpha/", "laser/"),
             "commercial_cards": {"cards": 16, "old_price_notices": 4}},
        ]
        audit = {"page_signals": observations, "partial_scan": False}
        site = {"id": "example-site", "commercial_cards": POLICY}
        queue = commercial_price_queue(audit, site)
        self.assertEqual(len(queue), 2)
        self.assertTrue(queue[0]["url"].endswith("cavitation/"))
        self.assertEqual(queue[1]["url"], PAGE)
        self.assertIn("16/20", queue[0]["problem"])
        self.assertTrue(all(x["kind"] == "commercial" and not x["automatic_fix"] for x in queue))
        self.assertEqual(commercial_price_queue({**audit, "partial_scan": True}, site), [])
        self.assertEqual(commercial_price_queue(audit, {"id": "another"}), [])


if __name__ == "__main__":
    unittest.main()
