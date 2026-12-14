"""Optional POSIX file adapter for an authorized local text snapshot.

Call from the consumer's existing post-update hook and bounded retry schedule.
No daemon, fetch, network, model import, secrets or product inventory here.
Only the exact optional sidecar is replaced, under one writer lock.
"""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
import time

from .content_localization import MAX_BYTES, reconcile, snapshot_hash, validate_content_localization


def _read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise ValueError("Invalid local localization file")
        raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Localization file too large")
    return json.loads(raw.decode("utf-8"))


def _source(profile, site, path):
    raw = _read(path)
    if (not isinstance(raw, dict) or set(raw) != {"schema", "site", "complete", "records"}
            or type(raw["schema"]) is not int or raw["schema"] != 1
            or raw["site"] != site or raw["complete"] is not True):
        raise ValueError("Missing complete authoritative text snapshot")
    return raw["records"], snapshot_hash(profile, raw["records"])


def _write(path, value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise ValueError("Localization sidecar too large")
    fd, temp = tempfile.mkstemp(prefix=".localization-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def refresh_file(profile, site, engine, source, translate, *,
                 max_attempts=24, budget_seconds=240,
                 translate_record=None, accept_pair=None):
    """Return only aggregates. Keep previous valid cache on source changes.

    Source must be an absolute, non-symlinked local path controlled by the
    consumer; use a private directory. The caller must enforce source
    freshness, model/rights approval, process CPU/RAM limits and scheduling.
    The cooperative deadline is checked between pairs, not an engine timeout.
    """
    validate_content_localization(profile)
    if profile["mode"] == "preserve_source":
        return {"status": "disabled"}
    source = Path(source)
    output = source.with_name(source.name + ".translations.json")
    lock = output.with_name(output.name + ".lock")
    if (not source.is_absolute() or source.resolve() != source
            or output.is_symlink() or lock.is_symlink()
            or type(budget_seconds) is not int or not 1 <= budget_seconds <= 900):
        raise ValueError("Invalid local refresh configuration")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("Invalid localization lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"status": "busy"}
        records, digest = _source(profile, site, source)
        try:
            previous = _read(output)
        except FileNotFoundError:
            previous = {}
        except (ValueError, UnicodeError):
            if output.is_symlink() or not output.is_file():
                raise
            previous = {}
        deadline = time.monotonic() + budget_seconds
        overlay, report = reconcile(profile, site, engine, records, previous, translate,
                                    max_attempts=max_attempts, can_continue=lambda: time.monotonic() < deadline,
                                    translate_record=translate_record, accept_pair=accept_pair)
        _, latest = _source(profile, site, source)
        if latest != digest:
            return {"status": "source_changed"}
        if output.is_symlink():
            raise ValueError("Invalid localization sidecar")
        if overlay != previous:
            _write(output, overlay)
        return {"status": "pending" if report["pending"] else "complete", **report}
    finally:
        os.close(fd)
