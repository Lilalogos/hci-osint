"""Country of a publication is the countries of its labs, not one stored string.

The feed filter, the Pages snapshot and the local server all use this module
so a country cannot be empty in one place and filled in the other.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from urllib.parse import urlparse

BLANK = "Без страны"
_BLANK = {BLANK, "__none__", "—", "-"}
OTHER_SOURCES = ("openalex", "dblp", "arxiv", "openalex_affiliation")
_AGGREGATORS = {
    "habr.com",
    "medium.com",
    "vc.ru",
    "dzen.ru",
    "news.ycombinator.com",
    "reddit.com",
    "telegraph.ph",
}


def split_country(value: str) -> list[str]:
    """Turn a lab country into parts. «Дания / США» is both countries."""
    text = (value or "").strip()
    if not text or text in _BLANK:
        return []
    parts: list[str] = []
    seen: set[str] = set()
    for bit in text.split("/"):
        name = bit.strip()
        if not name or name in _BLANK or name in seen:
            continue
        seen.add(name)
        parts.append(name)
    return parts


def countries_of_labs(lab_ids: list, lab_map: dict[str, list[str]]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for lid in lab_ids or []:
        for name in lab_map.get(lid) or []:
            if name in seen:
                continue
            seen.add(name)
            out.append(name)
    return out


def country_selected(countries: list[str], wanted: str) -> bool:
    """True when this publication belongs on the chosen feed filter.

    A single country matches by membership, so a lab that spans two countries
    is visible in both. A compound value matches only when every part is
    present: «Дания / США» is that span, not every lab in either country.
    «Без страны» is a publication whose labs have no country.
    """
    want = (wanted or "").strip()
    if not want:
        return True
    have = [name.strip() for name in countries or [] if (name or "").strip()]
    if want in _BLANK:
        return not have
    parts = split_country(want)
    if not parts:
        return not have
    if len(parts) == 1:
        return parts[0] in have
    return all(part in have for part in parts)


def country_code(name: str) -> str:
    return hashlib.sha1((name or "").encode("utf-8")).hexdigest()[:10]


def in_window(published: str, since: str, until: str, undated_ok: bool) -> bool:
    if published and until and published > until:
        return False
    if not published:
        return undated_ok
    if since and published < since:
        return False
    return True


def _host(url: str) -> str:
    host = (urlparse(url or "").netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def is_aggregator(url: str) -> bool:
    host = _host(url)
    if not host:
        return False
    return any(host == name or host.endswith("." + name) for name in _AGGREGATORS)


def site_kind(pub: dict, until: str) -> str | None:
    """'paper', 'update', or None when the row is not on a lab site."""
    if "site_crawl" not in (pub.get("sources") or []):
        return None
    if is_aggregator(pub.get("url") or ""):
        return None
    title = (pub.get("title") or "").strip()
    if title.startswith("DOI ") or title.startswith("arXiv "):
        return None
    published = pub.get("published") or ""
    if published and until and published > until:
        return None
    if (pub.get("pub_type") or "") in ("статья", "препринт"):
        return "paper"
    if not published:
        return None
    return "update"


def _sort_papers(papers: list[dict]) -> list[dict]:
    dated = [p for p in papers if p.get("published")]
    undated = [p for p in papers if not p.get("published")]
    dated.sort(key=lambda p: p.get("published") or "", reverse=True)
    return dated + undated


def site_buckets(
    pubs: list[dict], wanted: str, since: str, until: str
) -> tuple[list[dict], list[dict]]:
    """Lab-site updates and papers for one filter value and one window."""
    updates: list[dict] = []
    papers: list[dict] = []
    for pub in pubs:
        if not country_selected(pub.get("countries") or [], wanted):
            continue
        kind = site_kind(pub, until)
        published = pub.get("published") or ""
        if kind == "paper":
            if published and since and published < since:
                continue
            papers.append(pub)
        elif kind == "update":
            if since and published < since:
                continue
            updates.append(pub)
    updates.sort(key=lambda p: p.get("published") or "", reverse=True)
    return updates, _sort_papers(papers)


def other_channel_counts(pubs: list[dict], wanted: str, since: str, until: str) -> dict[str, int]:
    """Dated rows in bibliographic sources, same window the source feed uses."""
    counts = {src: 0 for src in OTHER_SOURCES}
    for pub in pubs:
        if not country_selected(pub.get("countries") or [], wanted):
            continue
        published = pub.get("published") or ""
        if not in_window(published, since, until, False):
            continue
        for src in pub.get("sources") or []:
            if src in counts:
                counts[src] += 1
    return {src: n for src, n in counts.items() if n}


def country_feed(
    pubs: list[dict],
    wanted: str,
    today: date,
    until: str,
    year_list: tuple[int, ...] = (1, 2, 3, 5),
) -> dict[int, dict]:
    """One pass: site pages and other-source counts for the standard windows."""
    limits = {years: (today - timedelta(days=365 * years)).isoformat() for years in year_list}
    updates = {years: [] for years in year_list}
    papers = {years: [] for years in year_list}
    other = {years: {src: 0 for src in OTHER_SOURCES} for years in year_list}
    for pub in pubs:
        if not country_selected(pub.get("countries") or [], wanted):
            continue
        published = pub.get("published") or ""
        sources = [src for src in (pub.get("sources") or []) if src in OTHER_SOURCES]
        if sources:
            for years, since in limits.items():
                if in_window(published, since, until, False):
                    for src in sources:
                        other[years][src] += 1
        kind = site_kind(pub, until)
        if kind == "paper":
            for years, since in limits.items():
                if published and published < since:
                    continue
                papers[years].append(pub)
        elif kind == "update":
            for years, since in limits.items():
                if not published or published < since:
                    continue
                updates[years].append(pub)
    out: dict[int, dict] = {}
    for years in year_list:
        ups = updates[years]
        ups.sort(key=lambda p: p.get("published") or "", reverse=True)
        out[years] = {
            "since": limits[years],
            "updates": ups,
            "papers": _sort_papers(papers[years]),
            "other": {src: n for src, n in other[years].items() if n},
        }
    return out
