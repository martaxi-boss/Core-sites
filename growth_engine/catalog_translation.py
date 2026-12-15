"""Private, engine-neutral, incremental catalogue candidates and review gate.

Nothing here accesses a supplier, the network, or a public route. The consumer
owns the source, credentials, private checkpoint storage and publication.
Machine output is never a production approval.
"""
from __future__ import annotations

import copy
import re
from . import content_localization as core

MODE = "private-catalog-candidates-v1"
APPROVED = "reviewed-catalog-overlay-v1"
SEGMENT_UNITS = 5000

def _units(text):
    return len(text.encode("utf-16-le")) // 2

def split_text(text, protected):
    """Split only at sentence boundaries, preserving all source characters."""
    if _units(text) <= SEGMENT_UNITS:
        return [text]
    spans = [m.span() for term in protected for m in re.finditer(re.escape(term), text, re.I)]
    cuts = [0] + [m.end() for m in re.finditer(r"(?<=[.!?;])\s+", text)
                  if not any(a < m.end() < b for a, b in spans)] + [len(text)]
    result, start, end = [], 0, 0
    for cut in cuts[1:]:
        if _units(text[end:cut]) > SEGMENT_UNITS:
            raise ValueError("Sentence exceeds provider segment limit")
        if _units(text[start:cut]) > SEGMENT_UNITS:
            result.append(text[start:end])
            start = end
        end = cut
    if end > start:
        result.append(text[start:end])
    if not result or "".join(result) != text or any(not p.strip() or _units(p) > SEGMENT_UNITS for p in result):
        raise ValueError("Unsafe segment boundaries")
    return result

def _identity(profile, site, engine, mode):
    core._validate_context(profile, site, engine)
    if profile["mode"] != "translated_overlay":
        raise ValueError("Catalogue translation disabled")
    return {"schema": 1, "site": site, "engine": engine,
            "profileHash": core.profile_hash(profile), "mode": mode}

def _compatible(identity, cache):
    return isinstance(cache, dict) and all(cache.get(k) == v for k, v in identity.items()) and isinstance(cache.get("entries"), dict)

def _field_hash(record, field):
    return core._digest([field, record["text"][field], record["protected"]])

def _raw_text(value):
    return isinstance(value, str) and bool(value.strip()) and len(value) <= 15000 and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value)

def plan_candidates(profile, site, engine, records, previous=None):
    """Reconcile the private cache and return exact missing segment jobs."""
    identity = _identity(profile, site, engine, MODE)
    core.snapshot_hash(profile, records)
    old = previous["entries"] if _compatible(identity, previous) and previous.get("production_authorized") is False else {}
    entries, jobs, blocked = {}, [], 0
    for record in sorted(records, key=lambda x: x["id"]):
        rid = record["id"]
        row = {"sourceHash": core.source_hash(profile, record), "translations": {}}
        entries[rid] = row
        old_row = old.get(rid, {})
        for lang in sorted(profile["target_languages"]):
            fields = {}
            row["translations"][lang] = fields
            for field in sorted(profile["fields"]):
                source_hash = _field_hash(record, field)
                try:
                    parts = split_text(record["text"][field], record["protected"])
                except ValueError:
                    fields[field] = {"sourceHash": source_hash, "segments": [], "blocked": True}
                    blocked += 1
                    continue
                prior = old_row.get("translations", {}).get(lang, {}).get(field, {})
                previous_parts = prior.get("segments", []) if prior.get("sourceHash") == source_hash else []
                segments = []
                fields[field] = {"sourceHash": source_hash, "segments": segments, "blocked": False}
                for index, part in enumerate(parts):
                    sh = core._digest(part)
                    segment = {"sourceHash": sh}
                    if index < len(previous_parts):
                        candidate = previous_parts[index]
                        if isinstance(candidate, dict) and candidate.get("sourceHash") == sh and _raw_text(candidate.get("text")):
                            segment["text"] = candidate["text"]
                    segments.append(segment)
                    if "text" not in segment:
                        job_id = core._digest([identity, rid, lang, field, source_hash, index, sh])
                        jobs.append({"id": job_id, "record_id": rid, "language": lang, "field": field,
                                     "fieldHash": source_hash, "segment": index, "segmentHash": sh,
                                     "source_language": profile["source_language"], "text": part})
    return {**identity, "production_authorized": False, "entries": entries}, jobs, {"pending_segments": len(jobs), "blocked_fields": blocked}

def batches(jobs, max_items=12, max_units=20000):
    if type(max_items) is not int or not 1 <= max_items <= 12 or type(max_units) is not int or not 5000 <= max_units <= 20000:
        raise ValueError("Invalid provider batch limits")
    batch, size = [], 0
    for job in jobs:
        units = _units(job["text"])
        if units > SEGMENT_UNITS:
            raise ValueError("Oversized segment")
        if batch and (len(batch) == max_items or size + units > max_units):
            yield batch
            batch, size = [], 0
        batch.append(job)
        size += units
    if batch:
        yield batch

def apply_results(cache, jobs, results):
    """Validate all returned IDs before accepting a partial checkpoint."""
    if cache.get("mode") != MODE or cache.get("production_authorized") is not False or not isinstance(results, list):
        raise ValueError("Invalid candidate checkpoint")
    expected = {j["id"]: j for j in jobs}
    if len(expected) != len(jobs):
        raise ValueError("Duplicate requested job")
    output, seen = copy.deepcopy(cache), set()
    for result in results:
        if not isinstance(result, dict) or set(result) != {"id", "text"} or result["id"] not in expected or result["id"] in seen or not _raw_text(result["text"]):
            raise ValueError("Invalid candidate response")
        seen.add(result["id"])
        job = expected[result["id"]]
        field = output["entries"][job["record_id"]]["translations"][job["language"]][job["field"]]
        segment = field["segments"][job["segment"]]
        if field["sourceHash"] != job["fieldHash"] or segment["sourceHash"] != job["segmentHash"] or "text" in segment:
            raise ValueError("Stale or already completed candidate")
        segment["text"] = result["text"]
    return output

def candidate_pair(profile, site, engine, record, language, cache):
    identity = _identity(profile, site, engine, MODE)
    if language not in profile["target_languages"] or not _compatible(identity, cache) or cache.get("production_authorized") is not False:
        return None
    row = cache["entries"].get(record["id"], {})
    if row.get("sourceHash") != core.source_hash(profile, record):
        return None
    result = {}
    for field in profile["fields"]:
        entry = row.get("translations", {}).get(language, {}).get(field, {})
        try:
            parts = split_text(record["text"][field], record["protected"])
        except ValueError:
            return None
        segments = entry.get("segments", [])
        if entry.get("sourceHash") != _field_hash(record, field) or len(segments) != len(parts):
            return None
        if not all(s.get("sourceHash") == core._digest(p) and _raw_text(s.get("text")) for s, p in zip(segments, parts)):
            return None
        result[field] = segments[0]["text"] if len(parts) == 1 else " ".join(s["text"].strip() for s in segments)
    return result

def pair_hash(pair):
    return core._digest(sorted(pair.items()))

def review_queue(profile, site, engine, records, cache, approved=None):
    """Private, hash-bound work list. Structural quality is not approval."""
    core.snapshot_hash(profile, records)
    rows = []
    for record in records:
        for language in profile["target_languages"]:
            if approved is not None and read_approved(profile, site, engine, record, language, approved)["language"] == language:
                continue
            pair = candidate_pair(profile, site, engine, record, language, cache)
            rows.append({"id": record["id"], "language": language,
                         "sourceHash": core.source_hash(profile, record),
                         "candidateHash": pair_hash(pair) if pair is not None else None,
                         "status": "missing" if pair is None else ("unreviewed" if core.valid_pair(profile, record, pair) else "structural_review")})
    return rows

def build_approved(profile, site, engine, records, cache, manifest, previous=None, *, require_complete=True, accept_pair=None):
    """Only explicit reviewed source/candidate/target hashes can promote text."""
    identity = _identity(profile, site, engine, APPROVED)
    core.snapshot_hash(profile, records)
    if not _compatible(_identity(profile, site, engine, MODE), cache) or cache.get("production_authorized") is not False:
        raise ValueError("Invalid private candidates")
    if accept_pair is not None and not callable(accept_pair):
        raise ValueError("Invalid consumer acceptance predicate")
    prior = _compatible(identity, previous) and previous.get("production_authorized") is True and previous.get("initial_full_approval") is True and core._review_keys(profile, previous) is not None
    if not require_complete and not prior:
        raise ValueError("Initial complete review is required")
    decisions = {}
    if manifest is not None:
        header = {k: identity[k] for k in ("schema", "site", "engine", "profileHash")}
        if (not isinstance(manifest, dict) or any(manifest.get(k) != v for k, v in header.items())
                or manifest.get("production_authorized") is not True
                or not isinstance(manifest.get("reviewedBy"), str) or not manifest["reviewedBy"].strip()
                or not isinstance(manifest.get("approvals"), list) or len(manifest["approvals"]) > 12000):
            raise ValueError("Invalid review manifest")
        for decision in manifest["approvals"]:
            if not isinstance(decision, dict):
                raise ValueError("Invalid decision")
            key = decision.get("id"), decision.get("language")
            if (not core._match(core.ID, key[0]) or key[1] not in profile["target_languages"] or key in decisions
                    or decision.get("decision") != "approved" or decision.get("reviewedFields") != sorted(profile["fields"])):
                raise ValueError("Invalid explicit approval")
            decisions[key] = decision
    entries, pending, reused, promoted = {}, [], 0, 0
    for record in records:
        rid = record["id"]
        sh = core.source_hash(profile, record)
        row = {"sourceHash": sh, "translations": {}}
        entries[rid] = row
        for language in profile["target_languages"]:
            decision = decisions.get((rid, language))
            candidate = candidate_pair(profile, site, engine, record, language, cache)
            if decision and candidate is not None and decision.get("sourceHash") == sh and decision.get("candidateHash") == pair_hash(candidate):
                proposed = decision.get("text", candidate)
                if (isinstance(proposed, dict) and decision.get("targetHash") == pair_hash(proposed)
                        and core._accepted_pair(profile, record, proposed, language, accept_pair)):
                    row["translations"][language] = dict(proposed)
                    promoted += 1
                    continue
            if prior:
                view = read_approved(profile, site, engine, record, language, previous, accept_pair=accept_pair)
                if view["language"] == language:
                    row["translations"][language] = view["text"]
                    reused += 1
                    continue
            pending.append([rid, language])
    if require_complete and (not records or pending):
        raise ValueError("Complete initial semantic review not demonstrated")
    overlay = {**identity, "production_authorized": True, "initial_full_approval": True,
               "entries": entries, "reviewRequired": pending}
    return overlay, {"approved": reused + promoted, "reused": reused, "promoted": promoted, "pending": len(pending)}

def read_approved(profile, site, engine, record, language, overlay, *, accept_pair=None):
    identity = _identity(profile, site, engine, APPROVED)
    if not _compatible(identity, overlay) or overlay.get("production_authorized") is not True or overlay.get("initial_full_approval") is not True:
        overlay = {}
    return core.localize_content(profile, site, engine, record, language, overlay, accept_pair=accept_pair)
