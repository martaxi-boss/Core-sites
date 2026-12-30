"""Offline gate for incremental decisions. No transport, identity or publication."""
import re


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def _key(row):
    if not isinstance(row, dict) or not all(isinstance(row.get(k), str) and row[k].strip()
                                           for k in ("id", "language")):
        raise ValueError("Invalid review key")
    return row["id"], row["language"]


def bind_review(pending, receipt, *, snapshot, reviewer, fields, target_hash, accept):
    """Return only explicit decisions for this snapshot, as build_approved rows.

    The consumer authenticates the reviewer and recomputes pending from current
    inputs under lock. A receipt can omit any uncertain items. A malformed or
    stale decision aborts the whole supplied batch before any mutation.
    """
    if (not _digest(snapshot) or not isinstance(reviewer, str) or not reviewer.strip()
            or not fields or not all(isinstance(f, str) and f for f in fields)
            or len(fields) != len(set(fields)) or not callable(target_hash) or not callable(accept)):
        raise ValueError("Missing review policy")
    if (not isinstance(receipt, dict) or set(receipt) != {"snapshot", "reviewedBy", "decisions"}
            or receipt["snapshot"] != snapshot or receipt["reviewedBy"] != reviewer
            or not isinstance(receipt["decisions"], list) or not 1 <= len(receipt["decisions"]) <= 12000):
        raise ValueError("Wrong review scope")
    index = {}
    for row in pending:
        key = _key(row)
        if key in index:
            raise ValueError("Ambiguous pending pair")
        index[key] = row
    result = []
    for decision in receipt["decisions"]:
        key = _key(decision)
        current = index.pop(key, None)
        if (current is None or current.get("status") not in ("unreviewed", "structural_review")
                or set(decision) != {"id", "language", "decision", "reviewedFields", "checks",
                                     "sourceHash", "candidateHash", "targetHash", "text"}
                or decision["decision"] != "approved" or decision["reviewedFields"] != sorted(fields)
                or decision["checks"] != ["meaning", "language", "facts"]
                or not all(_digest(decision[k]) and decision[k] == current.get(k)
                           for k in ("sourceHash", "candidateHash"))):
            raise ValueError("Decision outside current pending set")
        text = decision["text"]
        if (not isinstance(text, dict) or set(text) != set(fields)
                or not all(isinstance(v, str) and v.strip() for v in text.values())
                or not _digest(decision["targetHash"]) or target_hash(text) != decision["targetHash"]
                or accept(key, dict(text)) is not True):
            raise ValueError("Unverified final text")
        result.append({**decision, "text": dict(text), "reviewedFields": sorted(fields),
                       "checks": list(decision["checks"]), "reviewedBy": reviewer})
    return result
