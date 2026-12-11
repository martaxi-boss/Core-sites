"""Synthetic-only regression coverage for local Search Console analysis."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from growth_engine import cli
from growth_engine.gsc import (
    GscRow, compare_periods, load_csv, page_opportunities,
    query_overlaps, validate_windows,
)
from growth_engine.planner import plan
from growth_engine.privacy import redact_report

HOST = "example.invalid"
P = "https://" + HOST + "/pt/products/alpha/"
Q = "https://" + HOST + "/pt/products/beta/"
ES = "https://" + HOST + "/es/products/alpha/"
QUERY = "synthetic-private-query"
SITE = {"id": "test", "home": "https://" + HOST,
        "focus_path_contains": ["/products/"], "gsc_profile": "early_site",
        "locale_prefixes": {"/pt/": "pt", "/es/": "es"}}
AUDIT = {"page_signals": [{"url": url, "title": "Synthetic category",
                           "incoming_links": 2, "outbound_internal": []}
                          for url in (P, Q, ES)],
         "growth_opportunities": [], "findings": [],
         "pages_scanned": 3, "sitemap_urls": 3, "partial_scan": False}


class EarlySearchTests(unittest.TestCase):
    def test_opt_in_and_strong_signals_first(self):
        rows = [GscRow(P, "tiny", 0, 4, 10),
                GscRow(P, QUERY, 0, 5, 12),
                GscRow(P, "stronger", 0, 20, 15),
                GscRow(Q, "deep", 0, 12, 72),
                GscRow(Q, "too deep", 0, 40, 90),
                GscRow(Q, "with click", 1, 5, 9)]
        self.assertEqual([x["query"] for x in page_opportunities(rows, {P, Q})],
                         ["stronger"])
        found = page_opportunities(rows, {P, Q}, early_stage=True)
        self.assertEqual([x["query"] for x in found], ["stronger", "deep", QUERY])
        self.assertEqual(found[0]["signal"], "established")
        self.assertTrue(all(x["signal"] == "early_signal" for x in found[1:]))

    def test_eligible_candidate_not_hidden_by_unqualified_high_volume(self):
        rows = [GscRow(P, "high", 0, 100, 95),
                GscRow(P, "high-click", 50, 100, 9),
                GscRow(P, QUERY, 0, 20, 15)]
        self.assertEqual(page_opportunities(rows, {P})[0]["query"], QUERY)

    def test_conflicting_dimensions_excluded_and_duplicates_collapsed(self):
        row = GscRow(P, QUERY, 0, 10, 12, "pt")
        conflict = GscRow(P, QUERY, 0, 12, 12, "prt")
        self.assertEqual(len(page_opportunities([row, row], {P}, early_stage=True)), 1)
        self.assertEqual(page_opportunities([row, conflict], {P}, early_stage=True), [])

    def test_preliminary_proposal_not_automatic_or_public_raw_data(self):
        rows = [GscRow(P, QUERY, 0, 8, 12)]
        result = plan(AUDIT, SITE, rows)
        self.assertTrue(result["briefs"][0]["review_only_early_signal"])
        self.assertFalse(result["priority_queue"][0]["automatic_fix"])
        self.assertIn("mais dados", result["priority_queue"][0]["recommended_action"])
        public = json.dumps(redact_report(result), ensure_ascii=False)
        self.assertNotIn(QUERY, public)
        self.assertNotIn("8 impressões", public)

    def test_overlap_only_known_same_market_and_locale(self):
        rows = [GscRow(P, QUERY, 0, 10, 12, "pt"),
                GscRow(Q, QUERY, 0, 5, 21, "prt"),
                GscRow(ES, QUERY, 0, 50, 8, "esp"),
                GscRow(Q, QUERY, 0, 9, 8, "esp"),
                GscRow(P, "unknown", 0, 9, 9),
                GscRow(Q, "unknown", 0, 9, 9)]
        result = query_overlaps(rows, {P, Q, ES}, site=SITE)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["country"], "prt")
        self.assertEqual({x["page"] for x in result[0]["pages"]}, {P, Q})

    def test_matched_comparison_never_treats_missing_as_zero(self):
        current = [GscRow(P, QUERY, 2, 15, 8, "pt"),
                   GscRow(Q, "new", 1, 8, 7, "prt")]
        previous = [GscRow(P, QUERY, 1, 10, 15, "prt"),
                    GscRow(ES, "gone", 0, 8, 21, "esp")]
        result = compare_periods(current, previous, {P, Q, ES})
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["position_change"], -7)
        self.assertEqual(result[0]["impression_change"], 5)
        self.assertEqual(result[0]["click_change"], 1)

    def test_validated_windows(self):
        self.assertEqual(validate_windows("2026-11-08:2026-11-14",
                                          "2026-11-01:2026-11-07"), 7)
        self.assertEqual(validate_windows("2026-11-29:2026-12-26",
                                          "2026-11-01:2026-11-28"), 28)
        for previous in ("2026-11-02:2026-11-08", "2026-10-31:2026-11-06",
                         "2026-11-01:2026-11-06"):
            with self.assertRaises(ValueError):
                validate_windows("2026-11-08:2026-11-14", previous)

    def test_country_filter_does_not_accept_other_market_or_nonfinite(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "data.csv"
            path.write_text("Page,Query,Clicks,Impressions,Position,Country\n"
                            + f"{P},pt,0,10,9,prt\n"
                            + f"{P},es,0,10,9,esp\n"
                            + f"{P},bad,0,inf,9,esp\n"
                            + f"{P},bad2,0,10,nan,esp\n", encoding="utf-8")
            rows, info = load_csv(path, HOST, country_filter="es")
        self.assertEqual([row.query for row in rows], ["es"])
        self.assertEqual(info["rows_rejected"], 3)


class PrivateCliTests(unittest.TestCase):
    def test_local_output_permissions_and_public_redaction(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            audit, now, old = (root / name for name in ("audit", "now", "old"))
            for folder in (audit, now, old):
                folder.mkdir()
            (root / "sites.json").write_text(json.dumps({"sites": [SITE]}))
            (audit / "test.json").write_text(json.dumps(AUDIT))
            for folder, impressions, position in ((now, 10, 9), (old, 8, 15)):
                (folder / "test.csv").write_text(
                    "Page,Query,Clicks,Impressions,Position,Country\n"
                    + f"{P},{QUERY},0,{impressions},{position},prt\n")
            public, private = root / "public", root / "private"
            args = ["cli", "--config", str(root / "sites.json"), "--audit-dir", str(audit),
                    "--out", str(public), "--gsc-dir", str(now), "--previous-gsc-dir", str(old),
                    "--current-window", "2026-11-08:2026-11-14", "--previous-window",
                    "2026-11-01:2026-11-07", "--private-out", str(private)]
            with patch.dict(os.environ, {"GITHUB_ACTIONS": "false"}), patch("sys.argv", args):
                with contextlib.redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(cli.main(), 0)
                self.assertNotIn(QUERY, output.getvalue())
            for path in public.iterdir():
                self.assertNotIn(QUERY, path.read_text())
                self.assertNotIn("position_change", path.read_text())
            report = private / "test.private.json"
            self.assertEqual(json.loads(report.read_text())["period_comparison"]["rows"][0]
                             ["position_change"], -6)
            self.assertIn(QUERY, report.read_text())
            if os.name == "posix":
                self.assertEqual(private.stat().st_mode & 0o777, 0o700)
                self.assertEqual(report.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                cli.private_directory(str(private), public)

    def test_ci_rejects_all_private_flags(self):
        args = ["cli", "--config", "unused", "--audit-dir", "unused", "--out", "unused",
                "--private-out", "/unused"]
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}), patch("sys.argv", args):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                cli.main()
        self.assertEqual(exc.exception.code, 2)

    def test_public_and_checkout_output_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            public = Path(temp) / "public"
            with self.assertRaises(ValueError):
                cli.private_directory(str(public / "private"), public)
            with self.assertRaises(ValueError):
                cli.private_directory(str(Path(cli.__file__).resolve().parent / "private"), public)


if __name__ == "__main__":
    unittest.main()
