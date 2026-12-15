"""Optional consumer-owned file worker; disabled unless explicitly selected.

Only the approved private projection enters the adapter. The consumer must
verify source rights, freshness and completeness before writing the snapshot.
The process never updates the original or deploys a website.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import stat
import time

from .catalog_integration import installation_plan
from .catalog_translation import plan_candidates, batches, apply_results, build_approved, review_queue
from .localization_refresh import _read, _source, _write
from .google_languageapp import translate_batch

def _paths(*paths):
    resolved = [Path(p) for p in paths]
    if (any(not p.is_absolute() or p.resolve() != p for p in resolved)
            or len(set(resolved)) != len(resolved)):
        raise ValueError("Consumer files must be distinct absolute non-symlink paths")
    return resolved

@contextlib.contextmanager
def _lock(path):
    lock = path.with_name(path.name + ".lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Invalid worker lock")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)

def _optional(path):
    try:
        return _read(path)
    except FileNotFoundError:
        return None

def _fresh_source(profile, site, source, max_age_seconds):
    if type(max_age_seconds) is not int or not 1 <= max_age_seconds <= 604800:
        raise ValueError("Invalid snapshot age bound")
    age = time.time() - source.stat().st_mtime
    if not -300 <= age <= max_age_seconds:
        raise ValueError("Snapshot is not recent")
    return _source(profile, site, source)

def refresh_candidates(manifest, profile, site, engine, source, cache_path, provider, *,
                       max_batches=10, budget_seconds=240, max_age_seconds=129600):
    plan = installation_plan(manifest, profile)
    if not plan["provider_calls_permitted"]:
        return {"status": "disabled", "provider_calls": 0}
    if not callable(provider) or type(max_batches) is not int or not 1 <= max_batches <= 500 or type(budget_seconds) is not int or not 1 <= budget_seconds <= 900:
        raise ValueError("Invalid worker limits")
    source, cache_path = _paths(source, cache_path)
    with _lock(cache_path):
        records, digest = _fresh_source(profile, site, source, max_age_seconds)
        old = _optional(cache_path)
        cache, jobs, counts = plan_candidates(profile, site, engine, records, old)
        cursor = old.get("retryAfterJobId") if isinstance(old, dict) and all(old.get(k) == cache[k] for k in ("site", "engine", "profileHash", "mode")) else None
        index = next((i for i, j in enumerate(jobs) if j["id"] == cursor), None)
        if index is not None:
            jobs = jobs[index+1:] + jobs[:index+1]
            cache["retryAfterJobId"] = cursor
        if _fresh_source(profile, site, source, max_age_seconds)[1] != digest:
            return {"status": "source_changed", "provider_calls": 0}
        _write(cache_path, cache)
        calls, returned = 0, 0
        deadline = time.monotonic() + budget_seconds
        status = "complete"
        for batch in batches(jobs):
            if calls >= max_batches or time.monotonic() >= deadline:
                status = "pending"
                break
            if _fresh_source(profile, site, source, max_age_seconds)[1] != digest:
                status = "source_changed"
                break
            calls += 1
            cache["retryAfterJobId"] = batch[-1]["id"]
            # Save rotation before calling; errors do not erase older results.
            _write(cache_path, cache)
            try:
                results = provider(batch)
                next_cache = apply_results(cache, batch, results)
            except Exception:
                status = "provider_interrupted"
                break
            if _fresh_source(profile, site, source, max_age_seconds)[1] != digest:
                status = "source_changed"
                break
            cache = next_cache
            _write(cache_path, cache)
            returned += len(results)
            if len(results) != len(batch):
                status = "provider_interrupted"
                break
        remaining = counts["pending_segments"] - returned
        if status == "complete" and (remaining or counts["blocked_fields"]):
            status = "pending"
        return {"status": status, "provider_calls": calls, "saved_segments": returned,
                "pending_segments": remaining, "blocked_fields": counts["blocked_fields"]}

def publish_reviewed(manifest, profile, site, engine, source, cache_path, review_path, approved_path, *,
                     confirm=False, max_age_seconds=129600):
    if not installation_plan(manifest, profile)["production_requested"] or confirm is not True:
        raise ValueError("Explicit production activation and reviewed publication required")
    source, cache_path, review_path, approved_path = _paths(source, cache_path, review_path, approved_path)
    with _lock(approved_path):
        records, digest = _fresh_source(profile, site, source, max_age_seconds)
        cache = _read(cache_path)
        review = _optional(review_path)
        previous = _optional(approved_path)
        overlay, report = build_approved(profile, site, engine, records, cache, review, previous,
                                         require_complete=previous is None)
        if _fresh_source(profile, site, source, max_age_seconds)[1] != digest:
            raise ValueError("Source changed before reviewed publication")
        _write(approved_path, overlay)
        return report

def write_review_queue(profile, site, engine, source, cache_path, approved_path, queue_path, *, max_age_seconds=129600):
    source, cache_path, approved_path, queue_path = _paths(source, cache_path, approved_path, queue_path)
    with _lock(queue_path):
        records, digest = _fresh_source(profile, site, source, max_age_seconds)
        rows = review_queue(profile, site, engine, records, _read(cache_path), _optional(approved_path))
        if _fresh_source(profile, site, source, max_age_seconds)[1] != digest:
            raise ValueError("Source changed before review queue")
        _write(queue_path, {"schema": 1, "site": site, "engine": engine, "sourceHash": digest,
                            "production_authorized": False, "records": rows})
        return {"pending_review": len(rows)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", help="External private worker JSON")
    parser.add_argument("operation", choices=("refresh", "queue", "publish"))
    parser.add_argument("--confirm-reviewed-publication", action="store_true")
    args = parser.parse_args()
    cfg = _read(_paths(args.config)[0])
    manifest, profile = cfg["manifest"], cfg["profile"]
    site, engine = cfg["site"], cfg["engine"]
    paths = _paths(cfg["source"], cfg["candidates"], cfg["review"], cfg["approved"], cfg["queue"])
    source, candidates, review, approved, queue = paths
    plan = installation_plan(manifest, profile)
    max_age = cfg.get("max_source_age_seconds", 129600)
    if args.operation == "refresh":
        if plan["provider_calls_permitted"] and manifest["translation_adapter"] != "google-languageapp":
            raise ValueError("Use consumer callback for another translation provider")
        def provider(batch):
            directory = Path(os.environ["CREDENTIALS_DIRECTORY"])
            # External credentials are loaded only when a provider call is needed.
            url = (directory / "translation-url").read_text(encoding="utf-8").strip()
            secret = (directory / "translation-secret").read_text(encoding="utf-8").strip()
            return translate_batch(url, secret, batch, cfg["language_map"], timeout=cfg.get("timeout_seconds", 240))
        report = refresh_candidates(manifest, profile, site, engine, source, candidates, provider,
                                    max_batches=cfg.get("max_batches", 10), budget_seconds=cfg.get("budget_seconds", 240), max_age_seconds=max_age)
    elif args.operation == "queue":
        if not plan["provider_calls_permitted"]:
            raise ValueError("Candidate generation is disabled")
        report = write_review_queue(profile, site, engine, source, candidates, approved, queue, max_age_seconds=max_age)
    else:
        report = publish_reviewed(manifest, profile, site, engine, source, candidates, review, approved,
                                  confirm=args.confirm_reviewed_publication, max_age_seconds=max_age)
    print(json.dumps(report, sort_keys=True))
    if report.get("status") in ("source_changed", "provider_interrupted"):
        raise SystemExit(1)

if __name__ == "__main__":
    try:
        main()
    except Exception:
        raise SystemExit("CATALOG_LOCALIZATION_STOPPED (original unchanged; inspect privately)")
