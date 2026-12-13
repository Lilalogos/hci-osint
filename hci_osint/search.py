"""Bilingual suggestions: topics, people, labs, organizations, and papers."""

from __future__ import annotations

import json
import re
from bisect import bisect_right
from pathlib import Path
from typing import Iterator

from hci_osint.sighci_topics import catalog, fold
from hci_osint.store import Store
from hci_osint.types import NodeType

TOPICS_PATH = Path(__file__).resolve().parents[1] / "docs" / "data" / "sighci-topics.json"

_KINDS = (NodeType.INDIVIDUAL, NodeType.LAB, NodeType.ORGANIZATION)
_EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,.`"
_RU = "йцукенгшщзхъфывапролджэячсмитьбюё"
_TO_RU = dict(zip(_EN, _RU))
_TO_EN = dict(zip(_RU, _EN))
_TOKEN = re.compile(r"[a-z0-9\u0400-\u04ff]+")


def swap_layout(text: str) -> str:
    return "".join(_TO_RU.get(ch) or _TO_EN.get(ch) or ch for ch in (text or "").lower())


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(fold(text or ""))


def query_variants(query: str) -> list[list[str]]:
    seen: set[str] = set()
    out: list[list[str]] = []
    # The layout map includes punctuation, so э becomes an apostrophe and
    # «Лэмп» would split into the fragments k and vg. Keep swapped words only.
    swapped = [token for token in tokenize(swap_layout(query or "")) if len(token) >= 3]
    for tokens in (tokenize(query or ""), swapped):
        key = " ".join(tokens)
        if tokens and key not in seen:
            seen.add(key)
            out.append(tokens)
    return out


def score_row(title_fold: str, hay: str, tokens: list[str]) -> int:
    title = " " + (title_fold or "")
    whole = " " + (hay or "")
    score = 0
    for token in tokens:
        if (" " + token) in title:
            score += 8
        elif token in title:
            score += 5
        elif (" " + token) in whole:
            score += 3
        elif token in whole:
            score += 1
        else:
            return -1
    phrase = " ".join(tokens)
    if (title_fold or "") == phrase:
        score += 20
    elif (title_fold or "").startswith(phrase):
        score += 10
    return score


def best_score(title_fold: str, hay: str, variants: list[list[str]]) -> int:
    best = -1
    for index, tokens in enumerate(variants):
        score = score_row(title_fold, hay, tokens)
        if score >= 0:
            best = max(best, score - index)
    return best


def text_has_all_tokens(text: str, query: str) -> bool:
    tokens = tokenize(query)
    if not tokens:
        return True
    hay = fold(text or "")
    return all(token in hay for token in tokens)


def _row_title(row: dict) -> str:
    return row.get("title_fold") or row.get("titleFold") or ""


def _row_hay(row: dict) -> str:
    return row.get("hay") or ""


def _searchable(variants: list[list[str]]) -> bool:
    return any(any(len(token) >= 2 for token in tokens) for tokens in variants)


class _Scan:
    """All rows of one index as a single string, for a fast first pass.

    Scoring every row in Python on each keystroke is what made search slow.
    A row can only match when the longest query word occurs in its title or
    haystack, and str.find over one big string finds those rows at C speed.
    Only they are scored, so results are the same as a full scan.
    """

    __slots__ = ("rows", "size", "blob", "starts")

    def __init__(self, rows: list[dict]):
        self.rows = rows
        self.size = len(rows)
        parts: list[str] = []
        starts: list[int] = []
        pos = 0
        for row in rows:
            text = f"{_row_title(row)} {_row_hay(row)}"
            starts.append(pos)
            parts.append(text)
            pos += len(text) + 1
        self.blob = "\n".join(parts)
        self.starts = starts

    def candidates(self, variants: list[list[str]]) -> list[int]:
        hits: set[int] = set()
        blob, starts, last = self.blob, self.starts, self.size - 1
        for tokens in variants:
            if not tokens:
                continue
            # Words never contain a space or a newline, so a hit lies inside
            # one row, in its title or in its haystack.
            needle = max(tokens, key=len)
            pos = blob.find(needle)
            while pos != -1:
                row = bisect_right(starts, pos) - 1
                hits.add(row)
                if row >= last:
                    break
                pos = blob.find(needle, starts[row + 1])
        return sorted(hits)


_SCANS: dict[int, _Scan] = {}


def _scan_for(rows: list[dict]) -> _Scan:
    scan = _SCANS.get(id(rows))
    if scan is None or scan.rows is not rows or scan.size != len(rows):
        if len(_SCANS) >= 8:
            _SCANS.clear()
        scan = _Scan(rows)
        _SCANS[id(rows)] = scan
    return scan


def _matches(rows: list[dict] | None, variants: list[list[str]]) -> Iterator[tuple[dict, str, int]]:
    """Yield (row, folded title, score) for matching rows, in index order."""
    if not rows or not variants:
        return
    scan = _scan_for(rows)
    for position in scan.candidates(variants):
        row = rows[position]
        title = _row_title(row)
        score = best_score(title, _row_hay(row), variants)
        if score >= 0:
            yield row, title, score


def _hit(kind: str, row_id: str, title: str, subtitle: str, url: str, score: int, sighci: bool, published: str, title_fold: str) -> dict:
    return {
        "type": kind,
        "id": row_id,
        "title": title,
        "subtitle": subtitle,
        "url": url or "",
        "_score": score,
        "_sighci": 0 if sighci else 1,
        "_date": published or "",
        "_title": title_fold or "",
    }


def _hit_key(item: dict) -> tuple:
    published = item.get("_date") or ""
    date_key = (1, "") if not published else (0, "".join(chr(255 - ord(ch)) for ch in published))
    return (-item["_score"], item["_sighci"], date_key, item["_title"])


def _strip_hit(item: dict) -> dict:
    for key in ("_score", "_sighci", "_date", "_title"):
        item.pop(key, None)
    return item


def build_index(store: Store) -> list[dict]:
    rows = []
    for kind in _KINDS:
        for node in store.get_nodes(type=kind, limit=100_000):
            data = node.data or {}
            bits = [
                node.label,
                data.get("name_ru"),
                data.get("organization"),
                data.get("full_name"),
                data.get("last_affiliation"),
                data.get("sighci_cluster"),
                data.get("topic"),
                data.get("country"),
                data.get("city"),
                data.get("sighci_awards"),
            ]
            rows.append(
                {
                    "id": node.id,
                    "type": node.type.value,
                    "label": node.label,
                    "name_ru": data.get("name_ru") or "",
                    "organization": data.get("organization") or data.get("full_name") or "",
                    "country": data.get("country") or "",
                    "sighci": bool(data.get("sighci") or data.get("source_sighci")),
                    "hay": fold(" ".join(str(bit) for bit in bits if bit)),
                    "title_fold": fold(node.label or ""),
                }
            )
    return rows


_TOPICS_CACHE: tuple[float, list[dict]] | None = None


def search_topics() -> list[dict]:
    """Topic clusters. The file is re-read only when it changes on disk."""
    global _TOPICS_CACHE
    try:
        stamp = TOPICS_PATH.stat().st_mtime
    except OSError:
        return catalog()
    if _TOPICS_CACHE is not None and _TOPICS_CACHE[0] == stamp:
        return _TOPICS_CACHE[1] or catalog()
    try:
        payload = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
        rows = payload.get("clusters") or []
    except (OSError, ValueError, AttributeError):
        rows = []
    _TOPICS_CACHE = (stamp, rows)
    return rows or catalog()


def build_pub_index(store: Store) -> list[dict]:
    rows = []
    with store.connect() as conn:
        # Only the translated title is needed from `data`. Pulling it in SQL avoids
        # decoding every abstract in Python, which dominated the first search.
        for row in conn.execute(
            """
            SELECT id, title, authors, published, url, pub_type,
                   CASE WHEN json_valid(data) THEN json_extract(data,'$.title_ru') END AS title_ru
            FROM publications
            WHERE pub_type IN ('статья', 'препринт')
            """
        ):
            kind = row["pub_type"] or ""
            title = (row["title"] or "").strip()
            if not title or title.startswith("DOI ") or title.startswith("arXiv "):
                continue
            title_ru = str(row["title_ru"] or "").strip()
            authors = row["authors"] or ""
            rows.append(
                {
                    "id": row["id"],
                    "title": title,
                    "title_ru": title_ru,
                    "authors": authors[:180],
                    "published": (row["published"] or "")[:10],
                    "url": row["url"] or "",
                    "pub_type": kind,
                    "hay": fold(f"{title} {title_ru} {authors}"),
                    "title_fold": fold(f"{title} {title_ru}"),
                }
            )
    return rows


def load_arxiv_catalog() -> dict:
    """The cs.HC 2026 list, from the Pages snapshot the arXiv tab already uses."""
    docs = Path(__file__).resolve().parents[1] / "docs" / "data"
    refs: list[str] = []
    manifest_path = docs / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
        listed = (manifest.get("files") or {}).get("arxiv")
        if isinstance(listed, list):
            refs = [item for item in listed if isinstance(item, str)]
        elif isinstance(listed, str):
            refs = [listed]
    if not refs and (docs / "arxiv-index.json").is_file():
        refs = ["arxiv-index.json"]
    papers: list[dict] = []
    topics: list[dict] = []
    seen_papers: set[str] = set()
    seen_topics: set[str] = set()
    year = 2026
    source = ""
    for rel in refs:
        path = docs / rel
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        year = payload.get("year") or year
        source = payload.get("source") or source
        for topic in payload.get("topics") or []:
            topic_id = str(topic.get("id") or "")
            if topic_id in seen_topics:
                continue
            seen_topics.add(topic_id)
            topics.append(topic)
        for paper in payload.get("papers") or []:
            paper_id = str(paper.get("id") or "")
            if paper_id and paper_id in seen_papers:
                continue
            if paper_id:
                seen_papers.add(paper_id)
            papers.append(paper)
    pages = (len(papers) + 99) // 100
    return {
        "count": len(papers),
        "year": year,
        "source": source,
        "page_size": 100,
        "pages": pages,
        "topics": topics,
        "papers": papers,
    }


def build_arxiv_index(papers: list[dict] | None = None) -> list[dict]:
    rows = []
    source = papers if papers is not None else load_arxiv_catalog().get("papers") or []
    for paper in source:
        title = (paper.get("title") or "").strip()
        if not title:
            continue
        title_ru = (paper.get("title_ru") or "").strip()
        authors = paper.get("authors") or ""
        if isinstance(authors, list):
            authors = ", ".join(str(name) for name in authors if name)
        authors = str(authors)
        paper_id = str(paper.get("id") or "")
        rows.append(
            {
                "id": paper_id,
                "title": title,
                "title_ru": title_ru,
                "authors": authors[:180],
                "published": (paper.get("published") or "")[:10],
                "url": paper.get("url") or (f"https://arxiv.org/abs/{paper_id}" if paper_id else ""),
                "pub_type": "arxiv",
                "hay": fold(f"{title} {title_ru} {authors} {paper_id}"),
                "title_fold": fold(f"{title} {title_ru}"),
            }
        )
    return rows


def _topic_card(topic: dict) -> dict:
    return {
        "id": topic["id"],
        "ru": topic.get("ru") or "",
        "en": topic.get("en") or "",
        "color": topic.get("color") or "",
    }


def _topic_score(topic: dict, variants: list[list[str]]) -> int:
    phrases = [topic.get("ru") or "", topic.get("en") or "", *(topic.get("aliases") or [])]
    title = fold(topic.get("ru") or topic.get("en") or "")
    hay = fold(" ".join(bit for bit in phrases if bit))
    return best_score(title, hay, variants)


def _pub_card(row: dict, kind: str = "") -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "title_ru": row["title_ru"],
        "authors": row["authors"],
        "published": row["published"],
        "url": row["url"],
        "pub_type": kind or row["pub_type"],
    }


def suggest(index: list[dict], query: str, limit: int = 6, pubs: list[dict] | None = None, arxiv: list[dict] | None = None) -> dict:
    variants = query_variants(query)
    topics = []
    if not variants:
        topics = [_topic_card(topic) for topic in search_topics()]
    else:
        ranked_topics = []
        for topic in search_topics():
            score = _topic_score(topic, variants)
            if score < 0:
                continue
            title = fold(topic.get("ru") or topic.get("en") or "")
            ranked_topics.append((_hit("topics", topic["id"], title, "", "", score, False, "", title), topic))
        ranked_topics.sort(key=lambda item: _hit_key(item[0]))
        topics = [_topic_card(topic) for _hit_row, topic in ranked_topics]
    people, labs, orgs, papers, arxiv_hits = [], [], [], [], []
    if _searchable(variants):
        ranked = []
        for row, title, score in _matches(index, variants):
            ranked.append(_hit(row["type"], row["id"], row.get("label") or "", "", "", score, bool(row.get("sighci")), "", title) | {"row": row})
        ranked.sort(key=_hit_key)
        for item in ranked:
            row = item["row"]
            bucket = people if row["type"] == "Individual" else labs if row["type"] == "Lab" else orgs
            if len(bucket) >= limit:
                continue
            bucket.append({key: row[key] for key in ("id", "type", "label", "name_ru", "organization", "country", "sighci")})
            if len(people) >= limit and len(labs) >= limit and len(orgs) >= limit:
                break
        ranked_pubs = []
        for row, title, score in _matches(pubs, variants):
            ranked_pubs.append(_hit("publications", row["id"], row.get("title") or "", "", "", score, False, row.get("published") or "", title) | {"row": row})
        ranked_pubs.sort(key=_hit_key)
        papers = [_pub_card(item["row"]) for item in ranked_pubs[:limit]]
        ranked_arxiv = []
        for row, title, score in _matches(arxiv, variants):
            ranked_arxiv.append(_hit("arxiv", row["id"], row.get("title") or "", "", "", score, False, row.get("published") or "", title) | {"row": row})
        ranked_arxiv.sort(key=_hit_key)
        arxiv_hits = [_pub_card(item["row"], "arxiv") for item in ranked_arxiv[:limit]]
    return {
        "q": query,
        "topics": topics[:12],
        "people": people,
        "labs": labs,
        "organizations": orgs,
        "publications": papers,
        "arxiv": arxiv_hits,
    }


_RESULT_TYPES = ("people", "labs", "organizations", "topics", "publications", "arxiv")


def _collect_results(index: list[dict], query: str, pubs: list[dict] | None, arxiv: list[dict] | None) -> dict[str, list[dict]]:
    variants = query_variants(query)
    groups = {name: [] for name in _RESULT_TYPES}
    if variants:
        for topic in search_topics():
            score = _topic_score(topic, variants)
            if score < 0:
                continue
            title = fold(topic.get("ru") or topic.get("en") or "")
            groups["topics"].append(
                _hit(
                    "topics",
                    topic["id"],
                    topic.get("ru") or topic.get("en") or "",
                    topic.get("en") or "",
                    "",
                    score,
                    False,
                    "",
                    title,
                )
            )
    if not _searchable(variants):
        return groups
    for row, title, score in _matches(index, variants):
        kind = "people" if row["type"] == "Individual" else "labs" if row["type"] == "Lab" else "organizations"
        subtitle = " · ".join(bit for bit in (row.get("name_ru") or "", row.get("organization") or "", row.get("country") or "") if bit)
        groups[kind].append(
            _hit(kind, row["id"], row.get("label") or "", subtitle, "", score, bool(row.get("sighci")), "", title)
        )
    for row, title, score in _matches(pubs, variants):
        groups["publications"].append(
            _hit(
                "publications",
                row["id"],
                row.get("title") or "",
                " · ".join(bit for bit in (row.get("authors") or "", (row.get("published") or "")[:4]) if bit),
                row.get("url") or "",
                score,
                False,
                row.get("published") or "",
                title,
            )
        )
    for row, title, score in _matches(arxiv, variants):
        groups["arxiv"].append(
            _hit(
                "arxiv",
                row["id"],
                row.get("title") or "",
                " · ".join(bit for bit in (row.get("authors") or "", (row.get("published") or "")[:4], "arXiv") if bit),
                row.get("url") or "",
                score,
                False,
                row.get("published") or "",
                title,
            )
        )
    return groups


def _flatten_results(groups: dict[str, list[dict]]) -> list[dict]:
    rows = [item for name in _RESULT_TYPES for item in groups.get(name) or []]
    rows.sort(key=_hit_key)
    for item in rows:
        _strip_hit(item)
    return rows


def search_results(
    index: list[dict],
    query: str,
    pubs: list[dict] | None = None,
    arxiv: list[dict] | None = None,
    kind: str = "",
    offset: int = 0,
    limit: int = 24,
) -> dict:
    """One page of the site-wide results list. Suggest keeps its own short groups."""
    offset = max(0, int(offset or 0))
    limit = min(50, max(1, int(limit or 24)))
    groups = _collect_results(index, query, pubs, arxiv)
    counts = {name: len(groups[name]) for name in _RESULT_TYPES}
    chosen = groups[kind] if kind in groups else [item for name in _RESULT_TYPES for item in groups[name]]
    chosen.sort(key=_hit_key)
    near: list[dict] = []
    if not any(counts.values()) and len(fold(query)) > 3:
        shorter = _collect_results(index, query[:-1], pubs, arxiv)
        near = _flatten_results(shorter)[:6]
    page = [_strip_hit(item) for item in chosen[offset : offset + limit]]
    return {
        "q": query,
        "total": len(chosen),
        "counts": counts,
        "items": page,
        "offset": offset,
        "limit": limit,
        "near": near,
    }
