"""Turn user input into the registered domain we look up, plus the URL's path depth."""
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import tldextract

# Bundled Public Suffix List snapshot only: no network calls at runtime.
_extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)

_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")


@dataclass(frozen=True)
class Target:
    url: str          # normalised URL
    host: str         # www.example.co.uk
    domain: str       # example.co.uk (what Common Crawl's domain graph is keyed on)
    path_depth: int   # 0 = homepage, 1 = /blog, 2 = /blog/post ...


def parse(raw: str) -> Target | None:
    raw = (raw or "").strip()
    if not raw or len(raw) > 2048:
        return None
    if not re.match(r"^[a-z][a-z0-9+.-]*://", raw, re.I):
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        if parts.scheme.lower() not in ("http", "https"):
            return None
        host = (parts.hostname or "").rstrip(".").lower()
        host = host.encode("idna").decode("ascii")  # bücher.de -> xn--bcher-kva.de
    except (ValueError, UnicodeError):
        return None
    if not _HOST_RE.match(host):
        return None

    ext = _extract(host)
    if not ext.domain or not ext.suffix:
        return None
    domain = f"{ext.domain}.{ext.suffix}"

    segments = [s for s in parts.path.split("/") if s]
    url = f"{parts.scheme.lower()}://{host}{parts.path or '/'}" + (f"?{parts.query}" if parts.query else "")
    return Target(url=url, host=host, domain=domain, path_depth=len(segments))
