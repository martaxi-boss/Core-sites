"""Build public-safe proposals and optional local-only search evidence."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from .baseline import load_baseline
from .gsc import compare_periods, load_csv, query_overlaps, validate_windows
from .indexing import review_indexing
from .page_metrics import review_pages
from .property_performance import load_property_performance
from zipfile import BadZipFile
from .planner import markdown, plan
from .privacy import redact_report
from .profiles import load_config


def private_directory(path: str, public_out: Path) -> Path:
    """Create a new private directory outside the checkout and public reports."""
    target = Path(path).expanduser().resolve()
    checkout = Path(__file__).resolve().parents[1]
    public = public_out.resolve()
    if (target.is_relative_to(checkout) or checkout.is_relative_to(target)
            or target.is_relative_to(public) or public.is_relative_to(target)):
        raise ValueError("Private output must be separate from the checkout and public reports")
    target.mkdir(mode=0o700, exist_ok=False)
    return target


def write_private_report(directory: Path, site_id: str, report: dict) -> None:
    if not site_id or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for c in site_id):
        raise ValueError("Unsafe site identifier")
    path = directory / (site_id + ".private.json")
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                   "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main() -> int:
    p = argparse.ArgumentParser(description="Build a restrained SEO growth backlog from observed page reports")
    p.add_argument("--config", required=True, help="Public sites.json registry")
    p.add_argument("--audit-dir", required=True, help="Directory with per-site audit JSON")
    p.add_argument("--out", required=True, help="Public-safe growth JSON and Markdown directory")
    p.add_argument("--gsc-dir", default=None, help="Optional LOCAL private joint query+page CSVs, named SITE.csv")
    p.add_argument("--previous-gsc-dir", help="Previous comparable joint query+page CSVs")
    p.add_argument("--current-window", help="Owner-declared YYYY-MM-DD:YYYY-MM-DD")
    p.add_argument("--previous-window", help="Owner-declared YYYY-MM-DD:YYYY-MM-DD")
    p.add_argument("--baseline-json", help="LOCAL owner screenshot aggregate baseline, not a joint query/page export")
    p.add_argument("--page-export", help="LOCAL ordinary Search Console Pages CSV or export ZIP")
    p.add_argument("--page-export-scope", help="Owner-declared dates, search type, country and device filters")
    p.add_argument("--indexing-examples-json", help="LOCAL owner-observed GSC indexing reasons and example URLs")
    p.add_argument("--property-performance-json", help="LOCAL finalized comparable property-level Search Console totals")
    p.add_argument("--private-out", help="NEW private directory outside checkout and public output; raw local evidence")
    args = p.parse_args()
    private_args = (args.gsc_dir, args.previous_gsc_dir, args.current_window,
                    args.previous_window, args.private_out, args.baseline_json,
                    args.page_export, args.page_export_scope, args.indexing_examples_json,
                    args.property_performance_json)
    if any(private_args) and os.getenv("GITHUB_ACTIONS", "").lower() == "true":
        p.error("Private GSC exports must never be read in public GitHub Actions artifacts")
    comparison_args = (args.previous_gsc_dir, args.current_window, args.previous_window)
    if any(comparison_args) and not (all(comparison_args) and args.gsc_dir and args.private_out):
        p.error("Comparison needs both exports, both windows and --private-out")
    if args.private_out and not (args.gsc_dir or args.baseline_json or args.page_export
                                 or args.indexing_examples_json or args.property_performance_json):
        p.error("--private-out requires private search evidence")
    if bool(args.page_export) != bool(args.page_export_scope) or (args.page_export and not args.private_out):
        p.error("--page-export requires --page-export-scope and --private-out")
    if args.baseline_json and not args.private_out:
        p.error("--baseline-json requires --private-out")
    if args.indexing_examples_json and not args.private_out:
        p.error("--indexing-examples-json requires --private-out")
    if args.property_performance_json and not args.private_out:
        p.error("--property-performance-json requires --private-out")
    if all(comparison_args):
        try:
            validate_windows(args.current_window, args.previous_window)
        except ValueError as exc:
            p.error(str(exc))
        if Path(args.gsc_dir).resolve() == Path(args.previous_gsc_dir).resolve():
            p.error("Current and previous exports must be in separate directories")
    sites = {"sites": load_config(args.config, require_sitemap=False)}
    if (args.page_export or args.indexing_examples_json) and len(sites["sites"]) != 1:
        p.error("Private page evidence requires single-site configuration")
    baseline = None
    if args.baseline_json:
        if len(sites["sites"]) != 1:
            p.error("Screenshot baseline requires a single-site configuration")
        try:
            baseline = load_baseline(Path(args.baseline_json), sites["sites"][0])
        except (ValueError, KeyError, TypeError, AttributeError, OSError):
            p.error("Invalid or unavailable private baseline")
    property_performance = None
    if args.property_performance_json:
        if len(sites["sites"]) != 1:
            p.error("Property performance requires a single-site configuration")
        try:
            property_performance = load_property_performance(
                Path(args.property_performance_json), sites["sites"][0])
        except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError):
            p.error("Invalid or unavailable private property performance")
    out = Path(args.out)
    private = None
    if args.private_out:
        try:
            private = private_directory(args.private_out, out)
        except (ValueError, OSError):
            p.error("Private output must be a new directory outside the checkout and public reports")
    out.mkdir(parents=True, exist_ok=True)
    status = 0
    for site in sites["sites"]:
        audit_path = Path(args.audit_dir) / (site["id"] + ".json")
        if not audit_path.exists():
            print(f"ERROR {site['id']}: source audit missing")
            status = 1
            continue
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
        rows = None
        diagnostics = None
        hostname = urlsplit(site["home"]).hostname or ""
        if args.gsc_dir:
            path = Path(args.gsc_dir) / (site["id"] + ".csv")
            if path.exists():
                rows, diagnostics = load_csv(path, hostname, country_filter=site.get("gsc_country"))
            else:
                print(f"ERROR {site['id']}: requested current GSC export missing")
                status = 1
        page_review = None
        if args.page_export:
            try:
                page_review = review_pages(Path(args.page_export), site, audit, args.page_export_scope)
            except (ValueError, KeyError, TypeError, OSError, BadZipFile, RuntimeError):
                print(f"ERROR {site['id']}: invalid or unavailable private Pages export")
                status = 1
        indexing_review = None
        if args.indexing_examples_json:
            try:
                indexing_review = review_indexing(Path(args.indexing_examples_json), site, audit)
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                print(f"ERROR {site['id']}: invalid or unavailable private indexing examples")
                status = 1
        growth = plan(audit, site, rows, diagnostics)
        (out / (site["id"] + ".growth.json")).write_text(
            json.dumps(redact_report(growth), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out / (site["id"] + ".growth.md")).write_text(markdown(growth, public=True), encoding="utf-8")
        if private is not None and (rows is not None or baseline is not None
                                    or page_review is not None or indexing_review is not None
                                    or property_performance is not None):
            sample = {page["url"] for page in audit.get("page_signals", [])}
            review = {
                "plan": growth,
                "possible_query_overlaps": query_overlaps(rows, sample, site=site) if rows is not None else None,
                "period_comparison": {"status": "not_requested"},
            }
            if baseline is not None:
                review["aggregate_baseline"] = baseline
            if page_review is not None:
                review["page_export_review"] = page_review
            if indexing_review is not None:
                review["indexing_examples_review"] = indexing_review
            if property_performance is not None:
                review["property_performance_review"] = property_performance
            if args.previous_gsc_dir:
                path = Path(args.previous_gsc_dir) / (site["id"] + ".csv")
                if not path.exists():
                    print(f"ERROR {site['id']}: requested previous GSC export missing")
                    status = 1
                    review["period_comparison"] = {"status": "missing_previous_export"}
                else:
                    previous, previous_diagnostics = load_csv(
                        path, hostname, country_filter=site.get("gsc_country"))
                    review["period_comparison"] = {
                        "status": "matched_rows_only",
                        "current_window": args.current_window,
                        "previous_window": args.previous_window,
                        "previous_diagnostics": previous_diagnostics,
                        "rows": compare_periods(rows, previous, sample),
                        "caution": "Dates and equal search type, country and device scope must be confirmed by the exporter; missing rows are not zero.",
                    }
            write_private_report(private, site["id"], review)
        if baseline is not None:
            print(f"{site['id']}: private aggregate baseline accepted; not a joint search export")
        if page_review is not None:
            print(f"{site['id']}: private Pages export accepted; not a joint search export")
        if indexing_review is not None:
            print(f"{site['id']}: private indexing examples accepted; not a live Google index status")
        if property_performance is not None:
            print(f"{site['id']}: private property performance accepted; aggregation kept separate")
        if rows is not None:
            print(f"{site['id']}: GSC evaluated locally; public JSON and Markdown are redacted")
        else:
            print(f"{site['id']}: {len(growth['priority_queue'])} proposals, "
                  f"{len(growth['briefs'])} draft briefs (GSC not connected)")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
