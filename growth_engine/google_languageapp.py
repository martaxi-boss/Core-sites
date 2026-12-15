"""Optional Google LanguageApp transport. No credentials, account or deployment."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

CODE = re.compile(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?")
HEX = re.compile(r"[0-9a-f]{64}")
MAX_RESPONSE = 1000000

def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

def _validate_url(url):
    u = urlsplit(url)
    if (u.scheme != "https" or u.netloc != "script.google.com"
            or not re.fullmatch(r"/macros/s/[A-Za-z0-9_-]+/exec", u.path)
            or u.query or u.fragment):
        raise ValueError("Invalid translation deployment URL")

def signed_request(secret, jobs, language_map, timestamp=None):
    if not isinstance(secret, str) or not HEX.fullmatch(secret):
        raise ValueError("Invalid translation credential")
    if not isinstance(language_map, dict) or not language_map:
        raise ValueError("Explicit provider language map required")
    if not isinstance(jobs, list) or not 1 <= len(jobs) <= 12:
        raise ValueError("Invalid batch")
    timestamp = int(time.time() * 1000) if timestamp is None else timestamp
    if type(timestamp) is not int or timestamp <= 0:
        raise ValueError("Invalid timestamp")
    items, seen, units = [], set(), 0
    for job in jobs:
        jid, text = job["id"], job["text"]
        source, target = language_map.get(job["source_language"]), language_map.get(job["language"])
        if (not isinstance(jid, str) or not HEX.fullmatch(jid) or jid in seen
                or not isinstance(text, str) or not text.strip()
                or not all(isinstance(code, str) and CODE.fullmatch(code) for code in (source, target))
                or source == target):
            raise ValueError("Invalid translation job")
        n = len(text.encode("utf-16-le")) // 2
        if n > 5000:
            raise ValueError("Oversized translation segment")
        units += n
        seen.add(jid)
        items.append({"id": jid, "source": source, "lang": target, "text": text})
    if units > 20000:
        raise ValueError("Oversized translation batch")
    payload = _encode({"timestamp": timestamp, "items": items})
    envelope = _encode({"payload": payload.decode("utf-8"), "signature": hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()})
    if len(envelope.decode("utf-8").encode("utf-16-le")) // 2 > 100000:
        raise ValueError("Oversized signed envelope")
    return envelope

class _GoogleRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        u = urlsplit(newurl)
        if code not in (302, 303) or u.scheme != "https" or u.netloc != "script.googleusercontent.com":
            raise ValueError("Unexpected translation redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def parse_response(raw, jobs):
    if not isinstance(raw, bytes) or len(raw) > MAX_RESPONSE:
        raise ValueError("Invalid translation response size")
    response = json.loads(raw)
    if (not isinstance(response, dict) or response.get("ok") is not True
            or type(response.get("interrupted")) is not bool or not isinstance(response.get("results"), list)):
        raise ValueError("Translation service rejected or returned an invalid response")
    expected = {j["id"] for j in jobs}
    seen = set()
    for row in response["results"]:
        if (not isinstance(row, dict) or set(row) != {"id", "text"}
                or row["id"] not in expected or row["id"] in seen
                or not isinstance(row["text"], str) or not row["text"].strip() or len(row["text"]) > 15000):
            raise ValueError("Unexpected translation result")
        seen.add(row["id"])
    if not response["interrupted"] and seen != expected:
        raise ValueError("Incomplete non-interrupted translation response")
    return response["results"]

def translate_batch(url, secret, jobs, language_map, *, timeout=240):
    """Call only from an explicitly activated consumer worker."""
    _validate_url(url)
    if type(timeout) is not int or not 1 <= timeout <= 240:
        raise ValueError("Invalid translation request timeout")
    envelope = signed_request(secret, jobs, language_map)
    req = Request(url, data=envelope, headers={"Content-Type": "application/json"}, method="POST")
    # ContentService redirects to a one-time GET response; the signed POST is
    # never forwarded to an arbitrary host. Errors must not be logged verbatim.
    with build_opener(_GoogleRedirects()).open(req, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE + 1)
    return parse_response(raw, jobs)
