"""Optional standardized commercial markup audit; never opens purchase links."""
from __future__ import annotations

import math
import re
from collections import Counter
from html.parser import HTMLParser
from urllib.parse import urlsplit


class CommercialCards(HTMLParser):
    def __init__(self, policy):
        super().__init__(convert_charrefs=True)
        self.policy = policy
        self.cards = []
        self.depth = 0
        self.card = None
        self.catalog = False
        self.empty = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = set((a.get("class") or "").split())
        if "data-catalog-explorer" in a:
            self.catalog = True
        if "empty-state--catalog" in classes:
            self.empty = True
        if tag == "article":
            if self.card is not None:
                self.depth += 1
            elif "data-offer-card" in a:
                self.depth = 1
                try:
                    price = float(a.get("data-price") or "")
                    priced = math.isfinite(price) and price > 0 and a.get("data-currency") == self.policy["currency"]
                except (ValueError, TypeError):
                    priced = False
                self.card = {"id": a.get("data-offer-id") or "", "price": priced,
                             "image": False, "cta": False, "old_price_notice": False}
                self.cards.append(self.card)
        if self.card is None:
            return
        if tag == "img" and "data-product-image" in a:
            src = a.get("src") or ""
            try:
                valid = urlsplit(src).scheme == "https" and bool(urlsplit(src).hostname)
            except ValueError:
                valid = False
            self.card["image"] |= bool(valid and (a.get("alt") or "").strip())
        if tag == "a":
            href = a.get("href") or ""
            rel = set((a.get("rel") or "").casefold().split())
            pk = self.card["id"]
            self.card["cta"] |= bool(re.fullmatch(r"[1-9][0-9]*", pk)
                                     and href == self.policy["purchase_path_template"].format(id=pk)
                                     and {"sponsored", "nofollow"} <= rel)
        if "fact-freshness-warning" in classes:
            self.card["old_price_notice"] = True

    def handle_endtag(self, tag):
        if tag == "article" and self.card is not None:
            self.depth -= 1
            if self.depth == 0:
                self.card = None


def inspect_cards(html: str, url: str, policy: dict | None = None) -> dict | None:
    if not policy or not any(urlsplit(url).path.startswith(p) for p in policy["path_prefixes"]):
        return None
    parser = CommercialCards(policy)
    parser.feed(html)
    if not parser.catalog:
        return None
    n = len(parser.cards)
    ids = Counter(c["id"] for c in parser.cards if c["id"])
    return {
        "cards": n,
        "price_cards": sum(c["price"] for c in parser.cards),
        "image_cards": sum(c["image"] for c in parser.cards),
        "affiliate_cta_cards": sum(c["cta"] for c in parser.cards),
        "old_price_notices": sum(c["old_price_notice"] for c in parser.cards),
        "duplicate_card_ids": sum(count - 1 for count in ids.values()),
        "empty_catalog": parser.empty and n == 0,
    }


def issues(metrics: dict) -> list[tuple[str, str, str]]:
    """Only reproducible markup findings, not claims about conversions or stock."""
    n = metrics["cards"]
    findings = []
    if metrics["empty_catalog"]:
        findings.append(("important", "Empty commercial catalogue",
                         "Verify whether the category should still be indexed; preserve valid permanent URLs"))
    if n > 0:
        for key, level, label, action in (
            ("price_cards", "opportunity", "cards missing an observed configured-currency price",
             "Review the existing factual price source; never invent or refresh prices automatically"),
            ("image_cards", "opportunity", "cards missing a usable HTTPS image with alt",
             "Review the owner-selected card image and factual alt text"),
            ("affiliate_cta_cards", "important", "cards lacking the expected sponsored purchase route",
             "Check availability and original manual redirect; do not generate or follow affiliate links"),
        ):
            missing = n - metrics[key]
            if missing:
                findings.append((level, f"{missing}/{n} {label}", action))
        if metrics["duplicate_card_ids"]:
            findings.append(("important", "Repeated offer IDs in visible cards",
                             "Review duplicate placements without deleting historical records"))
    return findings
