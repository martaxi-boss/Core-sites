"""Local IP-country primitives. No remote lookup, storage or visitor logging.

Consumers may use their own local database, or an external, licensed CSV of
ordered inclusive IP ranges (start, end, country). Data and refresh schedule
are intentionally not shipped in the Core.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
import ipaddress
import re

MAX_ROWS = 8_000_000
MAX_RANGES = 1_000_000
MAX_PREFIXES = 1_000_000


def _address(value):
    if not isinstance(value, str) or not value or "%" in value or len(value) > 45:
        return None
    try:
        addr = ipaddress.ip_address(value)
    except ValueError:
        return None
    return addr.ipv4_mapped if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped else addr


def _public(addr):
    return addr is not None and addr.is_global and not addr.is_multicast and not addr.is_reserved


def _trusted(peer, trusted_proxies):
    # Explicit exact peer addresses only. The consumer must ensure its reverse
    # proxy overwrites its trusted headers and the origin is appropriately bound.
    return peer is not None and any(peer == _address(p) for p in trusted_proxies)


def public_client_ip(peer, forwarded_ip=None, *, trusted_proxies=()):
    """Honor one overwritten client-IP value only from explicitly trusted peers."""
    addr = _address(peer)
    if _trusted(addr, trusted_proxies):
        candidate = _address(forwarded_ip)
        return candidate if _public(candidate) else None
    return addr if _public(addr) else None


def trusted_country(peer, country, *, trusted_proxies=()):
    """Accept an overwritten country header only from an explicitly trusted peer."""
    if not _trusted(_address(peer), trusted_proxies):
        return None
    return country if isinstance(country, str) and re.fullmatch(r"[A-Z]{2}", country) else None


class CountryTable:
    """Bounded local range index, filtered to configured countries.

    Supply only a validated external source file, ordered within each IP
    family. Keep the last known-good table if a new one fails validation.
    """
    def __init__(self, rows, countries):
        countries = frozenset(countries)
        if not countries or len(countries) > 249 or not all(
            isinstance(c, str) and re.fullmatch(r"[A-Z]{2}", c) for c in countries
        ):
            raise ValueError("Invalid configured country set")
        starts = {4: [], 6: []}
        ranges = {4: [], 6: []}
        last = {}
        counts = Counter()
        retained = 0
        for i, row in enumerate(rows, 1):
            if i > MAX_ROWS or not isinstance(row, (tuple, list)) or len(row) != 3:
                raise ValueError("Invalid or oversized country source")
            first, end, country = row
            # Ranges must retain their original IP family; reject mapped aliases.
            if not isinstance(first, str) or not isinstance(end, str) or "%" in first + end:
                raise ValueError("Invalid country address")
            a, b = ipaddress.ip_address(first), ipaddress.ip_address(end)
            if (a.version != b.version or int(a) > int(b)
                    or not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country)):
                raise ValueError("Invalid country range")
            if (isinstance(a, ipaddress.IPv6Address) and
                    (a.ipv4_mapped is not None or b.ipv4_mapped is not None
                     or int(a) <= int(ipaddress.IPv6Address("::ffff:0:0")) <= int(b))):
                raise ValueError("Mapped IPv4 aliases are not country ranges")
            version = a.version
            if int(a) <= last.get(version, -1):
                raise ValueError("Unsorted or overlapping country ranges")
            last[version] = int(b)
            if country in countries:
                starts[version].append(int(a))
                ranges[version].append((int(a), int(b), country))
                counts[country] += 1
                retained += 1
                if retained > MAX_RANGES:
                    raise ValueError("Too many retained ranges")
        if set(counts) != countries or set(last) != {4, 6}:
            raise ValueError("Incomplete country source")
        self._starts = {v: tuple(values) for v, values in starts.items()}
        self._ranges = {v: tuple(values) for v, values in ranges.items()}

    def lookup(self, value):
        addr = _address(value)
        if not _public(addr):
            return None
        index = bisect_right(self._starts[addr.version], int(addr)) - 1
        if index < 0:
            return None
        _, end, code = self._ranges[addr.version][index]
        return code if int(addr) <= end else None

    def nginx_geo_lines(self):
        """Return validated CIDR lines for an optional consumer-owned Nginx geo.

        The consumer supplies attribution, default, trusted header and atomic
        deployment/reload policy. No configuration is written by the Core.
        """
        lines = []
        for version, ranges in self._ranges.items():
            cls = ipaddress.IPv4Address if version == 4 else ipaddress.IPv6Address
            for first, last, code in ranges:
                for network in ipaddress.summarize_address_range(cls(first), cls(last)):
                    lines.append(f"{network} {code};")
                    if len(lines) > MAX_PREFIXES:
                        raise ValueError("Too many CIDR prefixes")
        return tuple(lines)
