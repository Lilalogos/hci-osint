"""Bilingual suggestions: topics, people, labs, organizations, and papers."""

from __future__ import annotations

import json
from pathlib import Path

from hci_osint.sighci_topics import catalog, fold
from hci_osint.store import Store
from hci_osint.types import NodeType

TOPICS_PATH = Path(__file__).resolve().parents[1] / "docs" / "data" / "sighci-topics.json"

_KINDS = (NodeType.INDIVIDUAL, NodeType.LAB, NodeType.ORGANIZATION)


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
                }
            )
    return rows


def search_topics() -> list[dict]:
    if TOPICS_PATH.exists():
        payload = json.loads(TOPICS_PATH.read_text(encoding="utf-8"))
        rows = payload.get("clusters") or []
        if rows:
            return rows
    return catalog()


def build_pub_index(store: Store) -> list[dict]:
    rows = []
    with store.connect() as conn:
        for row in conn.execute(
            "SELECT id, title, authors, published, url, pub_type, data FROM publications"
        ):
            kind = row["pub_type"] or ""
            if kind not in ("статья", "препринт"):
                continue
            title = (row["title"] or "").strip()
            if not title or title.startswith("DOI ") or title.startswith("arXiv "):
                continue
            try:
                data = json.loads(row["data"] or "{}")
            except json.JSONDecodeError:
                data = {}
            title_ru = (data.get("title_ru") or "").strip()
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


def suggest(index: list[dict], query: str, limit: int = 6, pubs: list[dict] | None = None) -> dict:
    folded = fold(query)
    topics = []
    for topic in search_topics():
        phrases = [topic.get("ru") or "", topic.get("en") or "", *(topic.get("aliases") or [])]
        blob = fold(" ".join(phrases))
        if not folded:
            pass
        elif len(folded) < 2:
            if not (fold(topic.get("ru")).startswith(folded) or fold(topic.get("en")).startswith(folded)):
                continue
        elif folded not in blob:
            continue
        topics.append(
            {
                "id": topic["id"],
                "ru": topic.get("ru") or "",
                "en": topic.get("en") or "",
                "color": topic.get("color") or "",
            }
        )
    people, labs, orgs, papers = [], [], [], []
    if len(folded) >= 2:
        ranked = []
        for row in index:
            if folded not in row["hay"]:
                continue
            label = fold(row["label"])
            ru = fold(row["name_ru"])
            starts = label.startswith(folded) or ru.startswith(folded)
            ranked.append((0 if row["sighci"] else 1, 0 if starts else 1, label, row))
        ranked.sort(key=lambda item: (item[0], item[1], item[2]))
        for _sig, _start, _label, row in ranked:
            bucket = people if row["type"] == "Individual" else labs if row["type"] == "Lab" else orgs
            if len(bucket) >= limit:
                continue
            bucket.append({key: row[key] for key in ("id", "type", "label", "name_ru", "organization", "country", "sighci")})
            if len(people) >= limit and len(labs) >= limit and len(orgs) >= limit:
                break
        ranked_pubs = []
        for row in pubs or []:
            if folded not in row["hay"]:
                continue
            in_title = folded in row["title_fold"]
            starts = row["title_fold"].startswith(folded)
            ranked_pubs.append((0 if in_title else 1, 0 if starts else 1, row["title_fold"], row))
        ranked_pubs.sort(key=lambda item: (item[0], item[1], item[2]))
        for _title, _start, _name, row in ranked_pubs[:limit]:
            papers.append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "title_ru": row["title_ru"],
                    "authors": row["authors"],
                    "published": row["published"],
                    "url": row["url"],
                    "pub_type": row["pub_type"],
                }
            )
    return {
        "q": query,
        "topics": topics[:12],
        "people": people,
        "labs": labs,
        "organizations": orgs,
        "publications": papers,
    }
