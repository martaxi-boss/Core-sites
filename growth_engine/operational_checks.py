"""Independent operational evidence: advisory public headers and report freshness.

No site configuration, secret, personal data or network access. The caller
supplies public response headers or timestamps from its own trusted reports.
These observations do not certify security, indexing, ranking or sales.
"""
from __future__ import annotations

from datetime import datetime, timezone

HEADER_NAMES = (
    "Strict-Transport-Security",
    "Content-Security-Policy",
    "Content-Security-Policy-Report-Only",
    "Permissions-Policy",
    "X-Content-Type-Options",
    "X-Frame-Options",
    "Referrer-Policy",
)

def evaluate_response_headers(headers):
    """Report controlled findings, never echo header values or call them SEO errors."""
    values = {str(k).lower(): v for k, v in headers.items()}
    def present(name):
        value = values.get(name.lower())
        return isinstance(value, str) and bool(value.strip())

    states = {name.lower(): ("present" if present(name) else "missing")
              for name in HEADER_NAMES}
    if not present("Content-Security-Policy") and present("Content-Security-Policy-Report-Only"):
        states["content-security-policy"] = "report_only"
    findings = []
    for name in HEADER_NAMES:
        if name == "Content-Security-Policy-Report-Only":
            continue
        state = states[name.lower()]
        if state != "present":
            findings.append({"header": name.lower(), "state": state})
    return {"headers": states, "findings": findings,
            "limits": "Presence only; not policy strength, security certification or a ranking factor."}

def report_freshness(checked_at, *, now=None, expected_seconds, stale_seconds):
    """Distinguish a missing, invalid, delayed or stale report from a measured zero.

    The expected interval includes the consumer's explicit scheduling grace.
    An old successful job is not evidence that intervening runs occurred.
    """
    if (type(expected_seconds) is not int or type(stale_seconds) is not int
            or not 1 <= expected_seconds <= stale_seconds <= 31 * 86400):
        raise ValueError("Invalid report freshness bounds")
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.utcoffset() is None:
        raise ValueError("Offset-aware current time required")
    if checked_at is None:
        return {"status": "unavailable", "age_seconds": None}
    try:
        checked = datetime.fromisoformat(checked_at) if isinstance(checked_at, str) else checked_at
        if not isinstance(checked, datetime) or checked.utcoffset() is None:
            raise ValueError("Offset-aware report time required")
        age = (now - checked).total_seconds()
        if age < 0:
            raise ValueError("Future report")
    except (ValueError, TypeError, OverflowError):
        return {"status": "invalid", "age_seconds": None}
    status = "fresh" if age <= expected_seconds else ("delayed" if age <= stale_seconds else "stale")
    return {"status": status, "age_seconds": int(age)}

def observed_schedule(success_times, *, now, expected_seconds, stale_seconds):
    """Describe only gaps between supplied successful observations.

    It does not infer a precise number of missing executions from partial history.
    """
    if not isinstance(success_times, (list, tuple)) or len(success_times) > 10000:
        raise ValueError("Invalid observation inventory")
    # Validate bounds and current time even for an empty inventory.
    freshness = report_freshness(None, now=now, expected_seconds=expected_seconds, stale_seconds=stale_seconds)
    observations = []
    for value in success_times:
        result = report_freshness(value, now=now, expected_seconds=expected_seconds, stale_seconds=stale_seconds)
        if result["status"] in ("invalid", "unavailable"):
            raise ValueError("Invalid success timestamp")
        observations.append(datetime.fromisoformat(value) if isinstance(value, str) else value)
    dates = sorted(set(observations))
    gaps = [int((b - a).total_seconds()) for a, b in zip(dates, dates[1:])]
    if dates:
        freshness = report_freshness(dates[-1], now=now, expected_seconds=expected_seconds, stale_seconds=stale_seconds)
    return {"observed_successes": len(dates), "last_success": dates[-1].isoformat() if dates else None,
            "freshness": freshness, "observed_gaps_over_budget": sum(gap > expected_seconds for gap in gaps),
            "max_observed_gap_seconds": max(gaps, default=None),
            "limits": "Only supplied success timestamps; not complete scheduler history or data coverage."}
