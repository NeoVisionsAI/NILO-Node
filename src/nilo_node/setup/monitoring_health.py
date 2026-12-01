"""Build candidate URLs for NILO backend health probes from portal input."""

from __future__ import annotations

from urllib.parse import urlparse

_DEFAULT_PATHS = ("/health", "/api/health", "/api/v1/health")


def monitoring_health_urls(host: str) -> tuple[list[str], str]:
    """
    Parse user input (host, URL, or URL with path) and return URLs to try plus api base for storage.
    """
    raw = (host or "").strip().rstrip("/")
    if not raw:
        return [], ""

    def extend_attempts(origin: str, explicit_path: str | None) -> list[str]:
        out: list[str] = []
        if explicit_path and explicit_path != "/":
            path = explicit_path if explicit_path.startswith("/") else f"/{explicit_path}"
            out.append(f"{origin.rstrip('/')}{path}")
        for p in _DEFAULT_PATHS:
            url = f"{origin.rstrip('/')}{p}"
            if url not in out:
                out.append(url)
        return out

    if "://" in raw:
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        if not parsed.netloc:
            return [], raw
        origin = f"{parsed.scheme}://{parsed.netloc}"
        path = parsed.path or ""
        return extend_attempts(origin, path), origin

    if "/" in raw:
        hostname, path_part = raw.split("/", 1)
        path = f"/{path_part.lstrip('/')}"
        attempts: list[str] = []
        for scheme in ("https", "http"):
            origin = f"{scheme}://{hostname}"
            attempts.extend(extend_attempts(origin, path))
        # dedupe preserve order
        seen: set[str] = set()
        uniq: list[str] = []
        for u in attempts:
            if u not in seen:
                seen.add(u)
                uniq.append(u)
        return uniq, f"https://{hostname}"

    attempts = []
    for scheme in ("https", "http"):
        attempts.extend(extend_attempts(f"{scheme}://{raw}", None))
    return attempts, f"https://{raw}"