"""HCI-topic papers from the journals already in the catalog.

Keeps a work only when its subject, title, or abstract names HCI or
human-computer interaction. Authors stay on the paper. No new people,
laboratories, or organizations are created.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from datetime import date
from pathlib import Path

import httpx
from rapidfuzz import fuzz

from hci_osint.store import Store
from hci_osint.types import PubType
from hci_osint.utils import clamp_pub_date, normalize_title

ROOT = Path(__file__).resolve().parents[2]
JOURNALS = ROOT / "docs" / "data" / "journals.json"
WORKS = ROOT / "docs" / "data" / "journal-works"
STATE = ROOT / "data" / "hci_topic_state.json"
UA = "hci-osint/1.0 (mailto:hci-osint@local.research)"
SOURCE = "hci-topic"
SINCE = "2016-01-01"
UNTIL = "2026-12-08"
SKIP_TYPES = {"component", "peer-review", "grant", "reference-book"}
GENERIC = {
    "www", "articles", "article", "doi", "pdf", "abs", "full", "content",
    "science", "document", "documents", "action", "servlet",
}
HCI = re.compile(
    r"human[\s\-–—]*computer interaction|\bhci\b",
    re.IGNORECASE,
)
JUNK = re.compile(
    r"^(correction|erratum|retraction|retracted article|reviewers)\b",
    re.IGNORECASE,
)


def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=90,
        follow_redirects=True,
    )


def _get(client: httpx.Client, url: str) -> dict:
    delay = 2.0
    for _ in range(6):
        response = client.get(url)
        if response.status_code == 404:
            return {}
        if response.status_code in {429, 500, 502, 503, 504}:
            time.sleep(delay)
            delay = min(delay * 2, 60)
            continue
        response.raise_for_status()
        time.sleep(0.2)
        return response.json()
    response.raise_for_status()
    return {}


def _plain(value: str) -> str:
    return re.sub(r"<[^>]+>", " ", value or "")


def is_hci(title: str, abstract: str, subjects: list[str]) -> bool:
    blob = " ".join([title, _plain(abstract), " ".join(subjects)])
    return bool(HCI.search(blob))


def _year(item: dict) -> str:
    for key in ("published", "issued", "created"):
        parts = ((item.get(key) or {}).get("date-parts") or [[]])[0]
        if parts and parts[0]:
            return str(parts[0])
    return ""


def _authors(item: dict) -> str:
    names = []
    for person in item.get("author") or []:
        if person.get("name"):
            names.append(person["name"])
            continue
        name = " ".join(
            part for part in (person.get("given"), person.get("family")) if part
        )
        if name:
            names.append(name)
    return ", ".join(names[:12])


def _url(item: dict, doi: str) -> str:
    for link in item.get("link") or []:
        href = link.get("URL") or ""
        if href.lower().endswith(".pdf"):
            return href
    for link in item.get("link") or []:
        href = link.get("URL") or ""
        if href and "doi.org" not in href:
            return href
    return f"https://doi.org/{doi}" if doi else (item.get("URL") or "")


def _homepage(item: dict) -> str:
    for link in item.get("link") or []:
        href = link.get("URL") or ""
        parsed = urllib.parse.urlparse(href)
        if not parsed.netloc or "doi.org" in parsed.netloc:
            continue
        parts = [part for part in parsed.path.split("/") if part]
        if len(parts) == 1 and parts[0].lower() in GENERIC:
            continue
        if parts and parts[0].lower() not in GENERIC:
            return f"{parsed.scheme}://{parsed.netloc}/{parts[0]}"
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def resolve_journal(client: httpx.Client, title: str) -> dict:
    query = urllib.parse.quote(title)
    payload = _get(client, f"https://api.crossref.org/journals?query={query}&rows=8")
    best = None
    score = 0
    for item in payload.get("message", {}).get("items", []):
        candidate = item.get("title") or ""
        value = fuzz.token_sort_ratio(normalize_title(title), normalize_title(candidate))
        if value > score:
            best, score = item, value
    if not best or score < 92 or (len(title) < 18 and score < 98):
        return {}
    issns = best.get("ISSN") or []
    return {
        "issn": issns[0] if issns else "",
        "publisher": best.get("publisher") or "",
        "crossref_title": best.get("title") or "",
    }


def works_for(client: httpx.Client, issn: str) -> tuple[list[dict], str]:
    found: list[dict] = []
    homepage = ""
    cursor = "*"
    pages = 0
    while cursor:
        url = (
            f"https://api.crossref.org/journals/{issn}/works"
            f"?filter=from-pub-date:{SINCE},until-pub-date:{UNTIL}"
            "&rows=200&select=DOI,title,author,issued,published,created,URL,link,type,abstract,subject"
            f"&cursor={urllib.parse.quote(cursor, safe='')}"
        )
        page = _get(client, url).get("message", {})
        for item in page.get("items") or []:
            if (item.get("type") or "") in SKIP_TYPES:
                continue
            title = " ".join(item.get("title") or []).strip()
            if len(title) < 8 or JUNK.match(title):
                continue
            abstract = item.get("abstract") or ""
            subjects = [str(part) for part in (item.get("subject") or [])]
            if not is_hci(title, abstract, subjects):
                continue
            doi = (item.get("DOI") or "").lower()
            found.append(
                {
                    "id": f"doi:{doi}" if doi else f"title:{normalize_title(title)[:80]}",
                    "title": title,
                    "authors": _authors(item),
                    "year": _year(item),
                    "doi": doi,
                    "url": _url(item, doi),
                    "abstract": _plain(abstract)[:1200].strip(),
                }
            )
            homepage = homepage or _homepage(item)
        pages += 1
        if pages == 1 or pages % 10 == 0:
            print(f"  {issn} page {pages}, kept {len(found)}", flush=True)
        cursor = page.get("next-cursor") or ""
        if not page.get("items"):
            break
    found.sort(key=lambda row: row.get("year") or "", reverse=True)
    return found, homepage


def _insert_new(store: Store, rows: list[dict], venue: str, rank: int) -> int:
    added = 0
    with store.connect() as conn:
        for row in rows:
            if conn.execute(
                "SELECT 1 FROM publications WHERE id=?", (row["id"],)
            ).fetchone():
                continue
            published = None
            if row.get("year") and str(row["year"]).isdigit():
                published = clamp_pub_date(date(int(row["year"]), 1, 1))
                published = published.isoformat() if published else None
            conn.execute(
                """
                INSERT INTO publications (
                    id, title, authors, venue, pub_type, published, doi, arxiv_id,
                    url, sources, lab_ids, country, confidence, is_new, data
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '', ?, ?, '[]', '', 0.7, 1, ?)
                """,
                (
                    row["id"],
                    row["title"],
                    row["authors"],
                    venue,
                    PubType.ARTICLE.value,
                    published,
                    row.get("doi") or None,
                    row.get("url") or None,
                    json.dumps([SOURCE]),
                    json.dumps(
                        {
                            "source": SOURCE,
                            "topic": "Human-computer interaction",
                            "journal_rank": rank,
                            "abstract": row.get("abstract") or "",
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
            added += 1
    return added


def harvest(store: Store | None = None, only: int | None = None) -> dict:
    catalog = json.loads(JOURNALS.read_text(encoding="utf-8"))
    done = set()
    if STATE.exists():
        done = set(json.loads(STATE.read_text(encoding="utf-8")).get("done") or [])
    WORKS.mkdir(parents=True, exist_ok=True)
    summary = {"journals": 0, "works": 0, "inserted": 0}
    with _client() as client:
        for row in catalog["journals"]:
            rank = int(row["rank"])
            if only and rank != only:
                continue
            if rank in done and not only:
                continue
            resolved = resolve_journal(client, row["title"])
            papers, homepage = ([], "")
            if resolved.get("issn"):
                papers, homepage = works_for(client, resolved["issn"])
            payload = {
                "rank": rank,
                "title": row["title"],
                "issn": resolved.get("issn", ""),
                "publisher": resolved.get("publisher", ""),
                "homepage": homepage,
                "topic": "Human-computer interaction",
                "since": SINCE,
                "until": UNTIL,
                "works": papers,
            }
            (WORKS / f"{rank}.json").write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            inserted = _insert_new(store, papers, row["title"], rank) if store else 0
            row["hci_works"] = len(papers)
            if resolved.get("issn"):
                row["issn"] = resolved["issn"]
            if homepage:
                row["homepage"] = homepage
            summary["journals"] += 1
            summary["works"] += len(papers)
            summary["inserted"] += inserted
            done.add(rank)
            STATE.write_text(
                json.dumps({"done": sorted(done)}, ensure_ascii=False),
                encoding="utf-8",
            )
            JOURNALS.write_text(
                json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(
                f"[{rank}] {row['title']}: {len(papers)} HCI, +{inserted}",
                flush=True,
            )
    return summary


if __name__ == "__main__":
    import sys

    only = int(sys.argv[1]) if len(sys.argv) > 1 else None
    print(harvest(Store(), only=only), flush=True)
