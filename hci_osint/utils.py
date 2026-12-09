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


_PLACE_FOLD = str.maketrans({
    "à": "a", "á": "a", "â": "a", "ä": "a", "å": "a", "ā": "a",
    "è": "e", "é": "e", "ê": "e", "ë": "e",
    "ì": "i", "í": "i", "î": "i", "ï": "i",
    "ò": "o", "ó": "o", "ô": "o", "õ": "o", "ö": "o", "ø": "o",
    "ù": "u", "ú": "u", "û": "u", "ü": "u",
    "ñ": "n", "ç": "c", "ß": "ss", "æ": "ae", "œ": "oe",
    "š": "s", "ž": "z", "č": "c", "ć": "c", "ł": "l",
})
# These token pairs are different places that fuzzy matching confuses.
_DIFFERENT_PLACES = (
    frozenset({"bern", "bergen"}),
    frozenset({"fribourg", "freiburg"}),
)


def place_key(value: str) -> str:
    """Fold spelling so 'Sony AI' and 'Sony  AI' are one place."""
    text = (value or "").lower().translate(_PLACE_FOLD)
    text = text.replace("&amp;", " and ").replace("&", " and ")
    text = re.sub(r"[''`’]", "", text)
    text = re.sub(r"[-–—/·•]", " ", text)
    text = re.sub(r"[^a-z0-9\u0400-\u04ff]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if text.startswith("the "):
        text = text[4:]
    return text


_PAREN_NOTES = {
    "компания",
    "некоммерческая",
    "независимая лаборатория",
    "research",
    "company",
    "nonprofit",
    "non profit",
}


def _without_parens(value: str) -> str:
    return place_key(re.sub(r"\([^)]*\)", " ", value or ""))


def _paren_notes(value: str) -> list[str]:
    return [place_key(part) for part in re.findall(r"\(([^)]*)\)", value or "")]


def _initials(key: str) -> str:
    skip = {"of", "the", "and", "for", "de", "di", "und"}
    return "".join(word[0] for word in key.split() if word and word not in skip)


def _paren_is_alias(note: str, bare: str) -> bool:
    """A parenthesis that explains the same name, not a different campus."""
    if not note:
        return False
    if note in _PAREN_NOTES:
        return True
    compact = bare.replace(" ", "")
    if note.isalpha() and 2 <= len(note) <= 12 and note in { _initials(bare), compact }:
        return True
    return bool(compact.isalpha() and len(compact) <= 6 and len(note) > len(compact) + 4)


def same_institution(left: str, right: str) -> bool:
    """True when a lab and its organization are the same place under two labels."""
    a, b = place_key(left), place_key(right)
    if not a or not b:
        return False
    if a == b:
        return True
    if a.endswith(" sigchi") and a[: -len(" sigchi")].strip() == b:
        return True
    if b.endswith(" sigchi") and b[: -len(" sigchi")].strip() == a:
        return True
    bare_a, bare_b = _without_parens(left), _without_parens(right)
    notes = _paren_notes(left) + _paren_notes(right)
    if bare_a and bare_a == bare_b and notes and all(_paren_is_alias(note, bare_a) for note in notes):
        return True
    tokens = set(a.split()) | set(b.split())
    difference = set(a.split()) ^ set(b.split())
    for pair in _DIFFERENT_PLACES:
        if pair <= tokens and pair <= difference:
            return False
    from rapidfuzz import fuzz

    return fuzz.token_sort_ratio(a, b) >= 96


def fold_same_institutions(graph: dict) -> dict:
    """Drop a lab node that only repeats its organization, and keep the organization."""
    nodes = list(graph.get("nodes") or [])
    by_id = {node["id"]: node for node in nodes}
    retarget: dict[str, str] = {}
    for edge in graph.get("edges") or []:
        if edge.get("type") != "PART_OF":
            continue
        lab = by_id.get(edge.get("source"))
        org = by_id.get(edge.get("target"))
        if not lab or not org:
            continue
        if lab.get("type") != "Lab" or org.get("type") != "Organization":
            continue
        if same_institution(lab.get("label") or "", org.get("label") or ""):
            retarget[lab["id"]] = org["id"]
    if not retarget:
        return graph
    kept = [node for node in nodes if node["id"] not in retarget]
    edges = []
    seen = set()
    for edge in graph.get("edges") or []:
        edge = dict(edge)
        edge["source"] = retarget.get(edge.get("source"), edge.get("source"))
        edge["target"] = retarget.get(edge.get("target"), edge.get("target"))
        if not edge["source"] or not edge["target"] or edge["source"] == edge["target"]:
            continue
        key = (edge["source"], edge["target"], edge.get("type"))
        if key in seen:
            continue
        seen.add(key)
        edges.append(edge)
    alive = {node["id"] for node in kept}
    edges = [edge for edge in edges if edge["source"] in alive and edge["target"] in alive]
    folded = dict(graph)
    folded["nodes"] = kept
    folded["edges"] = edges
    folded["total_labs"] = sum(1 for node in kept if node.get("type") == "Lab")
    return folded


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
