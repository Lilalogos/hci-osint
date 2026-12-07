"""Collect books and book chapters written by the tracked authors.

Publications stay as they are. This pass asks OpenAlex only for
``type:book`` and ``type:book-chapter`` and writes a shelf snapshot.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

from hci_osint.enrichers.openalex_leaders import OPENALEX, _oa_params
from hci_osint.http_client import HttpClient
from hci_osint.store import Store
from hci_osint.topics import map_openalex_label
from hci_osint.types import NodeType

BOOKS_PATH = Path(__file__).resolve().parents[2] / "docs" / "data" / "books.json"
_SELECT = "id,display_name,publication_year,doi,type,primary_location,authorships,topics"
_PAGE = 50
_BATCH = 25


def load_books() -> dict:
    if not BOOKS_PATH.exists():
        return {"count": 0, "books_n": 0, "chapters_n": 0, "books": []}
    import json

    return json.loads(BOOKS_PATH.read_text(encoding="utf-8"))


def _short_id(url: Optional[str]) -> str:
    if not url:
        return ""
    return url.rstrip("/").split("/")[-1]


def _work_to_row(work: dict, people_by_short: dict, labs_by_id: dict) -> Optional[dict]:
    kind = work.get("type") or ""
    if kind not in ("book", "book-chapter"):
        return None
    title = (work.get("display_name") or "").strip()
    if not title or title == "(untitled)":
        return None
    names: list[str] = []
    people: list[dict] = []
    labs: dict[str, dict] = {}
    tags: set[str] = set()
    seen_people: set[str] = set()
    for slot in work.get("authorships") or []:
        author = slot.get("author") or {}
        name = (author.get("display_name") or "").strip()
        if name and len(names) < 12:
            names.append(name)
        short = _short_id(author.get("id"))
        person = people_by_short.get(short)
        if not person or person.id in seen_people:
            continue
        seen_people.add(person.id)
        people.append({"id": person.id, "label": person.label})
        for lab_id in person.data.get("labs") or []:
            lab = labs_by_id.get(lab_id)
            if not lab or lab.id in labs:
                continue
            primary = lab.data.get("primary_tag") or ""
            if primary:
                tags.add(primary)
            labs[lab.id] = {
                "id": lab.id,
                "label": lab.label,
                "organization": lab.data.get("organization") or "",
            }
    if not people:
        return None
    topics: list[str] = []
    for topic in work.get("topics") or []:
        label = (topic.get("display_name") or "").strip()
        if not label or label in topics:
            continue
        topics.append(label)
        for tag in map_openalex_label(label):
            tags.add(tag)
        if len(topics) >= 6:
            break
    doi = (work.get("doi") or "").removeprefix("https://doi.org/").strip()
    oa = _short_id(work.get("id"))
    loc = work.get("primary_location") or {}
    source = (loc.get("source") or {}).get("display_name") or ""
    url = loc.get("landing_page_url") or (f"https://doi.org/{doi}" if doi else work.get("id") or "")
    year = work.get("publication_year")
    try:
        year = int(year) if year else None
    except (TypeError, ValueError):
        year = None
    # Living HCI authors. Earlier years are almost always a wrong OpenAlex namesake.
    if year is not None and year < 1960:
        return None
    return {
        "id": f"doi:{doi.lower()}" if doi else f"oa:{oa}",
        "title": title,
        "authors": ", ".join(names),
        "year": year,
        "venue": source,
        "url": url,
        "kind": "book" if kind == "book" else "chapter",
        "tags": sorted(tags),
        "topics": topics,
        "labs": list(labs.values())[:6],
        "people": people[:8],
    }


def _merge(into: dict, row: dict) -> None:
    for person in row["people"]:
        if person["id"] not in {item["id"] for item in into["people"]}:
            into["people"].append(person)
    into["people"] = into["people"][:8]
    have = {item["id"] for item in into["labs"]}
    for lab in row["labs"]:
        if lab["id"] not in have:
            into["labs"].append(lab)
            have.add(lab["id"])
    into["labs"] = into["labs"][:6]
    into["tags"] = sorted(set(into["tags"]) | set(row["tags"]))
    for topic in row["topics"]:
        if topic not in into["topics"] and len(into["topics"]) < 6:
            into["topics"].append(topic)
    if not into.get("url") and row.get("url"):
        into["url"] = row["url"]
    if not into.get("venue") and row.get("venue"):
        into["venue"] = row["venue"]


async def _fetch_batch(http: HttpClient, chunk: list[str]) -> list[dict]:
    filt = "|".join(chunk)
    pages: list[dict] = []
    cursor = "*"
    seen_cursors = {cursor}
    for _ in range(80):
        url = f"{OPENALEX}/works?{urlencode({'filter': f'authorships.author.id:{filt},type:book|book-chapter', 'per_page': str(_PAGE), 'select': _SELECT, 'cursor': cursor})}&{_oa_params()}"
        data = None
        for attempt in range(3):
            data = await http.get_json(url, max_body=4_000_000, use_cache=False)
            if not data.get("_error"):
                break
            await asyncio.sleep(1.2 * (attempt + 1))
        if not data or data.get("_error"):
            break
        pages.extend(data.get("results") or [])
        cursor = (data.get("meta") or {}).get("next_cursor") or ""
        if not cursor or cursor in seen_cursors or not data.get("results"):
            break
        seen_cursors.add(cursor)
    return pages


async def collect_books(store: Store, progress=None) -> dict:
    people = [
        person
        for person in store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
        if person.data.get("openalex_id")
    ]
    labs_by_id = {
        lab.id: lab for lab in store.get_nodes(type=NodeType.LAB, limit=100_000)
    }
    people_by_short = {}
    for person in people:
        short = _short_id(person.data.get("openalex_id"))
        if short:
            people_by_short[short] = person
    shorts = list(people_by_short)
    batches = [shorts[i : i + _BATCH] for i in range(0, len(shorts), _BATCH)]
    found: dict[str, dict] = {}
    lock = asyncio.Lock()
    done = 0

    if progress:
        progress(f"Books for {len(shorts)} authors", 0, len(batches))

    async with HttpClient(store, concurrency=5, per_host=4, timeout=40) as http:
        sem = asyncio.Semaphore(4)

        async def one(chunk: list[str]) -> None:
            nonlocal done
            async with sem:
                works = await _fetch_batch(http, chunk)
            rows = []
            for work in works:
                row = _work_to_row(work, people_by_short, labs_by_id)
                if row:
                    rows.append(row)
            async with lock:
                for row in rows:
                    current = found.get(row["id"])
                    if current:
                        _merge(current, row)
                    else:
                        found[row["id"]] = row
                done += 1
                if progress:
                    progress(f"Books {len(found)}", done, len(batches))

        await asyncio.gather(*(one(chunk) for chunk in batches))

    books = list(found.values())
    books.sort(key=lambda row: (-(row["year"] or 0), row["title"].lower()))
    payload = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "count": len(books),
        "books_n": sum(1 for row in books if row["kind"] == "book"),
        "chapters_n": sum(1 for row in books if row["kind"] == "chapter"),
        "books": books,
    }
    BOOKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    import json

    BOOKS_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return {
        "authors": len(shorts),
        "books": payload["books_n"],
        "chapters": payload["chapters_n"],
        "total": payload["count"],
        "path": str(BOOKS_PATH),
    }
