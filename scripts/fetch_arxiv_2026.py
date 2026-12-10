"""Download the 2026 cs.HC arXiv listing, tag it, and translate it into Russian.

The source list is https://arxiv.org/list/cs.HC/2026 . Abstracts come from the
export API. Translations come from the public Google translate endpoint.
Intermediate files live in data/ so a stopped run can continue.
"""

from __future__ import annotations

import json
import re
import sys
import time
from html import unescape
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hci_osint.topic_library import _syn_hit
from hci_osint.topics import HCI_TAGS, TAG_LABELS_RU, TAG_SYNONYMS

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "docs" / "data" / "arxiv-2026.json"
INDEX_PATH = ROOT / "docs" / "data" / "arxiv-index.json"
ABS_DIR = ROOT / "docs" / "data" / "arxiv-abs"
PAGE_SIZE = 100
LIST_URL = "https://arxiv.org/list/cs.HC/2026"
API = "https://export.arxiv.org/api/query"
UA = "HCI-OSINT/0.1 (arxiv cs.HC 2026 harvest; mailto:hci-osint@local)"
ATOM = "http://www.w3.org/2005/Atom"
ARXIV_NS = "http://arxiv.org/schemas/atom"

# These phrases are true of the whole cs.HC list, so they are not a topic.
SKIP_SYNONYMS = {
    "human-computer interaction",
    "human computer interaction",
    "человеко-компьютерн взаимодейств",
    "человекокомпьютерн взаимодейств",
    "взаимодействие человек-компьютер",
    "hci-лаборатор",
    "hci-центр",
    "hci group",
    "hci lab",
    "hci@",
}

META_PATH = DATA / "arxiv_2026_meta.json"
RU_PATH = DATA / "arxiv_2026_ru.json"


def _clean(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_list(html: str) -> list[dict]:
    papers = []
    seen = set()
    for part in re.split(r"<dt>", html)[1:]:
        found = re.search(r'href\s*=\s*"/abs/(\d{4}\.\d+)"', part)
        if not found:
            continue
        arxiv_id = found.group(1)
        if arxiv_id in seen:
            continue
        seen.add(arxiv_id)
        title = re.search(r"list-title.*?</span>(.*?)</div>", part, re.S)
        authors = re.search(r"list-authors\">(.*?)</div>", part, re.S)
        subjects = re.search(r"list-subjects\">(.*?)</div>", part, re.S)
        subject_html = subjects.group(1) if subjects else ""
        parsed_subjects = []
        for name, code in re.findall(r"([^<>()]{2,90}?)\s*\(([a-z0-9.]+)\)", subject_html):
            parsed_subjects.append({"code": code, "name": _clean(name)})
        author_names = [_clean(item) for item in re.findall(r">([^<]+)</a>", authors.group(1) if authors else "")]
        papers.append(
            {
                "id": arxiv_id,
                "title": _clean(title.group(1) if title else ""),
                "authors": [name for name in author_names if name],
                "subjects": parsed_subjects,
            }
        )
    return papers


def download_list(client: httpx.Client) -> list[dict]:
    papers: list[dict] = []
    seen = set()
    skip = 0
    total = None
    while total is None or skip < total:
        response = client.get(LIST_URL, params={"skip": skip, "show": 2000})
        response.raise_for_status()
        html = response.text
        if total is None:
            found = re.search(r"Total of (\d+) entries", html)
            total = int(found.group(1)) if found else 0
            print(f"list total {total}", flush=True)
        batch = parse_list(html)
        added = 0
        for paper in batch:
            if paper["id"] in seen:
                continue
            seen.add(paper["id"])
            papers.append(paper)
            added += 1
        print(f"  skip {skip}: parsed {len(batch)} new {added}", flush=True)
        if not batch:
            break
        skip += 2000
        if skip < (total or 0):
            time.sleep(3)
    return papers


def fetch_abstracts(client: httpx.Client, papers: list[dict]) -> None:
    by_id = {paper["id"]: paper for paper in papers}
    pending = [paper["id"] for paper in papers if not paper.get("abstract")]
    print(f"abstracts to fetch {len(pending)}", flush=True)
    for start in range(0, len(pending), 100):
        chunk = pending[start : start + 100]
        for attempt in range(5):
            try:
                response = client.get(API, params={"id_list": ",".join(chunk), "max_results": len(chunk)})
                response.raise_for_status()
                root = ET.fromstring(response.text)
                break
            except (httpx.HTTPError, ET.ParseError) as exc:
                wait = 5 * (attempt + 1)
                print(f"  api retry {start} ({exc}) in {wait}s", flush=True)
                time.sleep(wait)
        else:
            print(f"  api gave up at {start}", flush=True)
            continue
        got = 0
        for entry in root.findall(f"{{{ATOM}}}entry"):
            raw_id = (entry.findtext(f"{{{ATOM}}}id") or "").rstrip("/")
            arxiv_id = raw_id.rsplit("/", 1)[-1]
            arxiv_id = re.sub(r"v\d+$", "", arxiv_id)
            paper = by_id.get(arxiv_id)
            if not paper:
                continue
            title = re.sub(r"\s+", " ", (entry.findtext(f"{{{ATOM}}}title") or "")).strip()
            summary = re.sub(r"\s+", " ", (entry.findtext(f"{{{ATOM}}}summary") or "")).strip()
            published = (entry.findtext(f"{{{ATOM}}}published") or "")[:10]
            authors = [
                re.sub(r"\s+", " ", (node.findtext(f"{{{ATOM}}}name") or "")).strip()
                for node in entry.findall(f"{{{ATOM}}}author")
            ]
            if title:
                paper["title"] = title
            if authors:
                paper["authors"] = [name for name in authors if name]
            paper["abstract"] = summary
            paper["published"] = published
            primary = entry.find(f"{{{ARXIV_NS}}}primary_category")
            if primary is not None and primary.get("term"):
                paper["primary"] = primary.get("term")
            got += 1
        print(f"  abstracts {start + len(chunk)}/{len(pending)} got {got}", flush=True)
        META_PATH.write_text(json.dumps(papers, ensure_ascii=False), encoding="utf-8")
        time.sleep(3)


def tag_paper(title: str, abstract: str) -> list[str]:
    title_l = (title or "").lower()
    blob = f"{title or ''}\n{abstract or ''}".lower()
    scored: list[tuple[int, int, str]] = []
    for index, tag in enumerate(HCI_TAGS):
        title_hits = 0
        body_hits = 0
        for synonym in TAG_SYNONYMS.get(tag, ()):
            needle = synonym.lower().strip()
            if not needle or needle in SKIP_SYNONYMS:
                continue
            if _syn_hit(title_l, synonym):
                title_hits += 1
            elif _syn_hit(blob, synonym):
                body_hits += 1
        if title_hits or body_hits:
            scored.append((title_hits * 3 + body_hits, -index, tag))
    scored.sort(reverse=True)
    return [tag for _score, _index, tag in scored[:4]]


def translate_batch(client: httpx.Client, texts: list[str]) -> list[str]:
    import urllib.parse

    body = urllib.parse.urlencode([("q", text) for text in texts]).encode("utf-8")
    response = client.post(
        "https://translate.googleapis.com/translate_a/t",
        params={"client": "gtx", "sl": "en", "tl": "ru"},
        content=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=60,
    )
    response.raise_for_status()
    payload = response.json()
    if isinstance(payload, str):
        payload = [payload]
    if len(payload) != len(texts):
        raise ValueError(f"translate returned {len(payload)} for {len(texts)}")
    return [re.sub(r"\s+", " ", str(item)).strip() for item in payload]


def _translate_chunk(chunk: list[dict]) -> list[tuple[str, str, str]]:
    titles = [paper.get("title") or paper["id"] for paper in chunk]
    abstracts = [(paper.get("abstract") or " ").strip() or " " for paper in chunk]
    abstracts = [text[:4500] for text in abstracts]
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=60) as client:
        for attempt in range(6):
            try:
                title_ru = translate_batch(client, titles)
                abstract_ru = translate_batch(client, abstracts)
                break
            except (httpx.HTTPError, ValueError, json.JSONDecodeError, TypeError) as exc:
                wait = min(90, 3 * (2**attempt))
                print(f"  translate retry ({exc}) in {wait}s", flush=True)
                time.sleep(wait)
        else:
            return []
    rows = []
    for paper, ru_title, ru_abstract in zip(chunk, title_ru, abstract_ru):
        if not (paper.get("abstract") or "").strip():
            ru_abstract = ""
        rows.append((paper["id"], ru_title, ru_abstract))
    return rows


def translate_all(papers: list[dict]) -> dict[str, dict[str, str]]:
    from concurrent.futures import ThreadPoolExecutor

    done: dict[str, dict[str, str]] = {}
    if RU_PATH.exists():
        done = json.loads(RU_PATH.read_text(encoding="utf-8"))
    pending = [paper for paper in papers if paper["id"] not in done or "title_ru" not in done[paper["id"]]]
    print(f"translate {len(pending)} papers, already {len(done)}", flush=True)
    chunks = [pending[start : start + 8] for start in range(0, len(pending), 8)]
    finished = 0
    with ThreadPoolExecutor(max_workers=5) as pool:
        for rows in pool.map(_translate_chunk, chunks):
            for arxiv_id, ru_title, ru_abstract in rows:
                done[arxiv_id] = {"title_ru": ru_title, "abstract_ru": ru_abstract}
            finished += len(rows)
            if finished % 80 < 8:
                RU_PATH.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            if finished % 40 < 8:
                print(f"  translated {finished}/{len(pending)}", flush=True)
    RU_PATH.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
    return done


def write_bundle(payload: dict) -> None:
    """Write the list without abstracts, and one abstract file per page of 100."""
    papers = payload.get("papers") or []
    index_papers = []
    pages: dict[int, dict] = {}
    for index, paper in enumerate(papers):
        page = index // PAGE_SIZE + 1
        pages.setdefault(page, {})[paper["id"]] = {
            "abstract": paper.get("abstract") or "",
            "abstract_ru": paper.get("abstract_ru") or "",
        }
        index_papers.append(
            {key: value for key, value in paper.items() if key not in ("abstract", "abstract_ru")}
        )
    index = {key: value for key, value in payload.items() if key != "papers"}
    index["papers"] = index_papers
    index["page_size"] = PAGE_SIZE
    index["pages"] = len(pages)
    ABS_DIR.mkdir(parents=True, exist_ok=True)
    for old in ABS_DIR.glob("*.json"):
        old.unlink()
    INDEX_PATH.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for page, body in pages.items():
        (ABS_DIR / f"{page}.json").write_text(
            json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
    if OUT.exists():
        OUT.unlink()
    print(f"wrote {INDEX_PATH.name} papers {len(index_papers)}, abstract pages {len(pages)}", flush=True)


def assemble(papers: list[dict], translations: dict[str, dict[str, str]]) -> None:
    rows = []
    for paper in papers:
        topics = tag_paper(paper.get("title") or "", paper.get("abstract") or "")
        ru = translations.get(paper["id"]) or {}
        rows.append(
            {
                "id": paper["id"],
                "title": paper.get("title") or "",
                "title_ru": ru.get("title_ru") or "",
                "authors": paper.get("authors") or [],
                "published": paper.get("published") or "",
                "abstract": paper.get("abstract") or "",
                "abstract_ru": ru.get("abstract_ru") or "",
                "subjects": paper.get("subjects") or [],
                "primary": paper.get("primary") or ((paper.get("subjects") or [{}])[0].get("code") if paper.get("subjects") else ""),
                "topics": topics,
                "url": f"https://arxiv.org/abs/{paper['id']}",
                "pdf": f"https://arxiv.org/pdf/{paper['id']}",
            }
        )
    rows.sort(key=lambda row: (row["published"], row["id"]), reverse=True)
    counts = {tag: 0 for tag in HCI_TAGS}
    counts["Other"] = 0
    for row in rows:
        if not row["topics"]:
            counts["Other"] += 1
        for tag in row["topics"]:
            counts[tag] = counts.get(tag, 0) + 1
    topics = [
        {"id": tag, "label": TAG_LABELS_RU.get(tag, tag), "n": counts[tag]}
        for tag in HCI_TAGS
        if counts[tag]
    ]
    if counts["Other"]:
        topics.append({"id": "Other", "label": "Без узкой темы", "n": counts["Other"]})
    payload = {
        "source": LIST_URL,
        "year": 2026,
        "count": len(rows),
        "topics": topics,
        "papers": rows,
    }
    write_bundle(payload)
    print(f"papers {len(rows)}", flush=True)
    for topic in topics:
        print(f"  {topic['n']:5}  {topic['label']}", flush=True)


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    if META_PATH.exists():
        papers = json.loads(META_PATH.read_text(encoding="utf-8"))
        print(f"resume meta {len(papers)}", flush=True)
    else:
        with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as client:
            papers = download_list(client)
            META_PATH.write_text(json.dumps(papers, ensure_ascii=False), encoding="utf-8")
            print(f"list saved {len(papers)}", flush=True)
            fetch_abstracts(client, papers)
        META_PATH.write_text(json.dumps(papers, ensure_ascii=False), encoding="utf-8")
    missing = sum(1 for paper in papers if not paper.get("abstract"))
    if missing:
        print(f"still missing abstracts {missing}", flush=True)
        with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as client:
            fetch_abstracts(client, papers)
        META_PATH.write_text(json.dumps(papers, ensure_ascii=False), encoding="utf-8")
    translations = translate_all(papers)
    assemble(papers, translations)


if __name__ == "__main__":
    main()
