"""DNS edge: does a domain accept mail? Returns None when DNS could not be asked."""

from __future__ import annotations

import dns.exception
import dns.resolver


def check_mx(domain: str) -> bool | None:
    try:
        answers = dns.resolver.resolve(domain, "MX", lifetime=5.0)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return False
    except (dns.exception.DNSException, OSError):
        return None
    return any(str(r.exchange).rstrip(".") for r in answers)
