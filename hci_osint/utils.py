"""Shared helpers: URL normalization, leader parsing, IDs."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import urlparse, urlunparse


ROLE_RE = re.compile(
    r"\s*\((?:директор|со-?руководитель|руководитель|director|co-?director|"
    r"head|lead|PI|основатель|founder|chair)[^)]*\)\s*",
    re.IGNORECASE,
)
PAREN_RE = re.compile(r"\s*\([^)]*\)\s*")


def slug(text: str, prefix: str = "") -> str:
    h = hashlib.sha1(text.strip().lower().encode("utf-8")).hexdigest()[:12]
    return f"{prefix}{h}" if prefix else h


def node_id(kind: str, *parts: str) -> str:
    key = "|".join(p.strip().lower() for p in parts if p)
    return f"{kind}:{slug(key)}"


def normalize_url(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    if not url:
        return None
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        p = urlparse(url)
    except Exception:
        return url
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = p.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    for suffix in ("/index.html", "/index.htm", "/index.php"):
        if path.lower().endswith(suffix):
            path = path[: -len(suffix)] or "/"
            break
    # drop fragment and default ports; keep query only if meaningful
    return urlunparse((p.scheme.lower(), host, path, "", "", ""))


def domain_from_url(url: str | None) -> str | None:
    nu = normalize_url(url)
    if not nu:
        return None
    return urlparse(nu).hostname


def clean_person_name(raw: str | None) -> str:
    """Strip role notes / parentheticals: 'Bieke Zaman (руководитель…' → 'Bieke Zaman'."""
    if not raw:
        return ""
    name = str(raw).strip()
    name = ROLE_RE.sub(" ", name)
    # Unclosed paren leftover from truncated Excel cells
    name = re.sub(r"\s*\([^)]*$", " ", name)
    name = PAREN_RE.sub(" ", name)
    name = re.sub(r"\s+", " ", name).strip(" ,;-")
    return name


def parse_leaders(raw: str | None) -> list[dict[str, str]]:
    """Parse 'Michael Wybrow; Mor Vered' / 'Mark Billinghurst (директор)'."""
    if not raw or not str(raw).strip():
        return []
    text = str(raw).strip()
    # Split on ; or " и " / " and " / " & " between names, keep commas inside names careful
    chunks = re.split(r"\s*;\s*|\s+и\s+|\s+and\s+|\s+&\s+", text)
    # Also split on comma if it looks like a list of people (not "Last, First")
    result: list[dict[str, str]] = []
    for chunk in chunks:
        chunk = chunk.strip().strip(",")
        if not chunk:
            continue
        # If chunk has multiple people separated by commas without role paren: split
        # Prefer keep "Last, First" as one person when only one comma and both parts short.
        role = ""
        m = ROLE_RE.search(chunk)
        if m:
            role = m.group(0).strip(" ()")
            chunk = ROLE_RE.sub(" ", chunk).strip()
        # Remove leftover parenthetical notes that aren't roles
        name = clean_person_name(chunk)
        if not name or len(name) < 2:
            continue
        # Heuristic: if name contains comma like "Mueller, Florian" keep as is
        parts = name.split()
        first = parts[0] if parts else ""
        last = parts[-1] if len(parts) > 1 else ""
        result.append(
            {
                "full_name": name,
                "first_name": first,
                "last_name": last,
                "role": role,
            }
        )
    return result


def normalize_title(title: str) -> str:
    t = title.lower().strip()
    t = re.sub(r"[^\w\s]", " ", t, flags=re.UNICODE)
    t = re.sub(r"\s+", " ", t)
    return t


def since_date(months: int = 12) -> str:
    """Return YYYY-MM-DD that is `months` months ago."""
    from datetime import date

    today = date.today()
    year = today.year
    month = today.month - months
    while month <= 0:
        month += 12
        year -= 1
    day = min(today.day, 28)
    return f"{year:04d}-{month:02d}-{day:02d}"


def clamp_pub_date(d):
    """Drop future publication dates (crawl often picks event years like 2027)."""
    from datetime import date

    if d is None:
        return None
    today = date.today()
    try:
        if d > today:
            return None
    except TypeError:
        return None
    return d


def invert_openalex_abstract(inverted: dict | None) -> str:
    """Rebuild plain text from OpenAlex abstract_inverted_index."""
    if not inverted or not isinstance(inverted, dict):
        return ""
    positions: list[tuple[int, str]] = []
    for word, idxs in inverted.items():
        for i in idxs or []:
            positions.append((int(i), word))
    positions.sort(key=lambda x: x[0])
    return " ".join(w for _, w in positions).strip()


def clean_abstract(text: str | None, limit: int = 600) -> str:
    if not text:
        return ""
    import html
    import re

    t = html.unescape(str(text))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    return t
