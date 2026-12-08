"""Bilingual suggestions: SIGCHI topics, laureates, labs, and organizations."""

from __future__ import annotations

from hci_osint.sighci_topics import catalog, fold, match_topics
from hci_osint.store import Store
from hci_osint.types import NodeType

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


def suggest(index: list[dict], query: str, limit: int = 6) -> dict:
    folded = fold(query)
    topics = []
    for topic in match_topics(query if len(folded) >= 2 else ""):
        if folded and len(folded) < 2:
            if not (fold(topic["ru"]).startswith(folded) or fold(topic["en"]).startswith(folded)):
                continue
        topics.append(
            {
                "id": topic["id"],
                "ru": topic["ru"],
                "en": topic["en"],
                "color": topic["color"],
            }
        )
    people, labs, orgs = [], [], []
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
    return {"q": query, "topics": topics[: 12 if folded else 33], "people": people, "labs": labs, "organizations": orgs}
