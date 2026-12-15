import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from growth_engine.operational_checks import evaluate_response_headers, report_freshness, observed_schedule
from growth_engine import live_seo_qa as qa
from growth_engine.robots import RobotsPolicy

NOW = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)

class OperationalChecksTests(unittest.TestCase):
    def freshness(self, value):
        return report_freshness(value, now=NOW, expected_seconds=7200, stale_seconds=172800)

    def test_header_advisory_and_no_raw_values(self):
        result = evaluate_response_headers({
            "content-security-policy-report-only": "private-policy-content",
            "Strict-Transport-Security": "max-age=3600", "Permissions-Policy": "camera=()",
            "Set-Cookie": "synthetic-private-value"})
        self.assertEqual(result["headers"]["content-security-policy"], "report_only")
        self.assertEqual(result["headers"]["permissions-policy"], "present")
        self.assertNotIn("private-policy-content", str(result))
        self.assertNotIn("synthetic-private-value", str(result))
        self.assertEqual(evaluate_response_headers({"Content-Security-Policy":"object-src 'none'"})["headers"]["content-security-policy"],"present")

    def test_freshness_boundaries_and_missing_not_zero(self):
        for value, expected in ((None,"unavailable"),("bad","invalid"),("2026-01-01T10:00:00","invalid"),
                (NOW+timedelta(seconds=1),"invalid"),(NOW,"fresh"),
                (NOW-timedelta(hours=2),"fresh"),(NOW-timedelta(hours=3),"delayed"),
                (NOW-timedelta(hours=49),"stale")):
            self.assertEqual(self.freshness(value)["status"], expected)

    def test_schedule_only_observed_gaps(self):
        result = observed_schedule([NOW-timedelta(hours=20), NOW-timedelta(hours=3), NOW-timedelta(hours=3)],
                                   now=NOW, expected_seconds=7200, stale_seconds=172800)
        self.assertEqual(result["observed_successes"],2)
        self.assertEqual(result["observed_gaps_over_budget"],1)
        self.assertEqual(result["max_observed_gap_seconds"],17*3600)
        self.assertEqual(result["freshness"]["status"],"delayed")
        self.assertEqual(observed_schedule([],now=NOW,expected_seconds=7200,stale_seconds=172800)["freshness"]["status"],"unavailable")

    def test_opt_in_audits_same_response_not_an_seo_failure(self):
        u="https://example.invalid/"
        site={"id":"example","home":"https://example.invalid","sitemap":"https://example.invalid/map.xml",
              "live_qa":{"response_header_audit":True}}
        html=f'<html lang="en"><head><meta name="viewport" content="width=device-width"><link rel="canonical" href="{u}"></head></html>'.encode()
        with patch.object(qa.core,"list_sitemap",return_value=[u]), patch.object(qa.core,"robot_policy",return_value=(RobotsPolicy("User-agent: *\nAllow: /"),None)), patch.object(qa.core,"get",return_value=(200,u,html,"text/html","",{})) as get:
            result=qa.perform(site,pause=0)
        get.assert_called_once_with(u,include_response_headers=True)
        self.assertEqual(result["status"],"pass")
        self.assertEqual(result["public"][0]["response_headers"]["headers"]["content-security-policy"],"missing")
        self.assertTrue(any("security_header_missing:" in w["problem"] for w in result["warnings"]))
        with self.assertRaises(ValueError):
            qa.validate_site({**site,"live_qa":{"response_header_audit":"true"}})
