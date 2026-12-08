"""Topic library: 17 HCI sections plus the 100 most common OpenAlex topics.

Each entry lists the labs and organizations on that topic, the people who
work on it (including people whose home lab is tagged differently), and
publications whose title or abstract matches the topic.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from hci_osint.store import Store
from hci_osint.sighci_topics import catalog as sighci_catalog
from hci_osint.sighci_topics import fold as fold_text
from hci_osint.topics import (
    HCI_TAGS,
    SIGHCI_TOPIC_NAMES,
    TAG_COLORS,
    TAG_LABELS_RU,
    TAG_SYNONYMS,
    map_openalex_label,
)
from hci_osint.types import NodeType

GENERIC = {
    "computer science",
    "engineering",
    "medicine",
    "psychology",
    "sociology",
    "political science",
    "biology",
    "physics",
    "chemistry",
    "mathematics",
    "economics",
    "philosophy",
    "art",
    "geography",
    "history",
    "business",
    "law",
    "environmental science",
    "geology",
    "materials science",
    "statistics",
    "neuroscience",
    "linguistics",
    "world wide web",
    "the internet",
    "german",
    "french",
    "spanish",
    "chinese",
    "japanese",
    "english",
    "russian",
    "italian",
    "korean",
}


def _syn_hit(text: str, synonym: str) -> bool:
    needle = synonym.lower().strip()
    if len(needle) < 5:
        return re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", text) is not None
    return needle in text

_DROP = {
    "and",
    "the",
    "of",
    "for",
    "with",
    "from",
    "into",
    "their",
    "its",
    "applications",
    "application",
    "impacts",
    "impact",
    "systems",
    "system",
    "techniques",
    "technique",
    "methods",
    "method",
    "based",
    "using",
    "towards",
}
_PUBS_CAP = 24
_AUTHORS_CAP = 60


def _slug(name: str) -> str:
    text = name.lower().replace("–", " ").replace("—", " ").replace("-", " ")
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text[:80] or "topic"


def _needles(name: str) -> tuple[str, list[str]]:
    phrase = name.lower().replace("–", " ").replace("—", " ").replace("-", " ")
    phrase = re.sub(r"[^a-z0-9 ]+", " ", phrase)
    phrase = re.sub(r"\s+", " ", phrase).strip()
    tokens = [
        token
        for token in phrase.split()
        if token not in _DROP and (len(token) >= 4 or token in {"hri", "hci", "xai", "vr", "ar"})
    ]
    tokens.sort(key=len, reverse=True)
    return phrase, tokens[:3]


def _hit(text: str, phrase: str, tokens: list[str]) -> bool:
    if phrase and phrase in text:
        return True
    if len(tokens) >= 2:
        return all(token in text for token in tokens[:2])
    if len(tokens) == 1 and len(tokens[0]) >= 5:
        return re.search(rf"(?<![a-z0-9]){re.escape(tokens[0])}(?![a-z0-9])", text) is not None
    return False


def _pub_row(row: dict) -> dict:
    return {
        "title": row["title"],
        "authors": (row.get("authors") or "")[:180],
        "published": (row.get("published") or "")[:10],
        "url": row.get("url") or "",
    }


def build_sighci_topics(store: Store) -> list[dict]:
    """One entry per SIGCHI cluster, with the laureates who belong to it."""
    labs = {lab.id: lab for lab in store.get_nodes(type=NodeType.LAB, limit=100_000)}
    people = list(store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000))
    by_cluster: dict[str, list] = defaultdict(list)
    for person in people:
        cluster = ""
        for item in person.data.get("openalex_topics") or []:
            if isinstance(item, dict) and str(item.get("id") or "").startswith("sighci:"):
                cluster = str(item["id"]).split(":", 1)[1]
                break
        if not cluster and (person.data.get("sighci") or person.data.get("source_sighci")):
            label = fold_text(person.data.get("sighci_cluster") or "")
            for topic in sighci_catalog():
                if fold_text(topic["ru"]) in label or fold_text(topic["en"]) in label:
                    cluster = topic["cluster"]
                    break
        if cluster:
            by_cluster[cluster].append(person)

    pubs = []
    with store.connect() as conn:
        for row in conn.execute("SELECT title, authors, published, url FROM publications"):
            title = (row["title"] or "").strip()
            if not title or title.startswith("DOI ") or title.startswith("arXiv "):
                continue
            pubs.append(
                {
                    "title": title,
                    "authors": row["authors"] or "",
                    "published": row["published"] or "",
                    "url": row["url"] or "",
                    "text": fold_text(title),
                }
            )

    entries = []
    for index, topic in enumerate(sighci_catalog(), start=1):
        members = by_cluster.get(topic["cluster"], [])
        members.sort(key=lambda person: person.label.lower())
        lab_map = {}
        authors = []
        for person in members:
            lab_ids = [lab_id for lab_id in (person.data.get("labs") or []) if lab_id in labs]
            lab = labs[lab_ids[0]] if lab_ids else None
            if lab and lab.id not in lab_map:
                lab_map[lab.id] = lab
            authors.append(
                {
                    "id": person.id,
                    "label": person.label,
                    "name_ru": person.data.get("name_ru") or "",
                    "lab_id": lab.id if lab else "",
                    "lab": lab.label if lab else "",
                    "organization": (lab.data.get("organization") if lab else "")
                    or person.data.get("organization")
                    or person.data.get("last_affiliation")
                    or "",
                    "elsewhere": False,
                    "photo": person.data.get("photo") or "",
                }
            )
        orgs: dict[str, int] = defaultdict(int)
        for lab in lab_map.values():
            org = (lab.data.get("organization") or "").strip()
            if org:
                orgs[org] += 1
        ordered_labs = sorted(lab_map.values(), key=lambda lab: lab.label.lower())
        needles = [fold_text(topic["en"]), fold_text(topic["ru"])]
        needles = [needle for needle in needles if len(needle) >= 5]
        matched = [pub for pub in pubs if any(needle in pub["text"] for needle in needles)]
        matched.sort(key=lambda pub: pub["published"] or "", reverse=True)
        entries.append(
            {
                "id": topic["id"],
                "kind": "sighci",
                "n": index,
                "key": topic["cluster"],
                "name": topic["ru"],
                "name_en": topic["en"],
                "color": topic["color"],
                "tag": topic["tag"],
                "aliases": topic["aliases"],
                "labs": [
                    {
                        "n": i + 1,
                        "id": lab.id,
                        "label": lab.label,
                        "organization": lab.data.get("organization") or "",
                        "country": lab.data.get("country") or "",
                    }
                    for i, lab in enumerate(ordered_labs)
                ],
                "organizations": [
                    {"name": name, "labs": count}
                    for name, count in sorted(orgs.items(), key=lambda kv: (-kv[1], kv[0].lower()))
                ],
                "authors": authors[:_AUTHORS_CAP],
                "authors_n": len(authors),
                "publications": [_pub_row(pub) for pub in matched[:_PUBS_CAP]],
                "pubs_n": len(matched),
            }
        )
    return entries


# SIGCHI clusters that are the same subject as an existing library section.
SECTION_OF = {
    "games": "Games_Play",
    "accessibility": "Accessibility",
    "health": "Health_Wellbeing",
    "vis": "Visualization",
    "cscw": "CSCW_Collaboration",
    "privacy": "Privacy_Security",
    "hri": "HRI_Robotics",
    "xr": "XR_VR_AR",
    "socialcomputing": "Social_Computing",
    "ubicomp": "Ubicomp_Wearables",
    "wearable": "Ubicomp_Wearables",
    "learning": "HCI_Education",
    "ethics": "Ethics_Responsible_AI",
    "ai": "Design_AI",
    "input": "Input_Sensing",
    "foundations": "Interaction_Design",
}


def _merge_people(host: dict, entry: dict | None, aliases: list[str]) -> None:
    have = {author.get("id") for author in host.get("authors") or []}
    extra = [author for author in (entry or {}).get("authors") or [] if author.get("id") not in have]
    host["authors"] = ((host.get("authors") or []) + extra)[:80]
    host["authors_n"] = max(int(host.get("authors_n") or 0), len(have) + len(extra))
    merged = list(host.get("aliases") or [])
    for alias in aliases:
        if alias and alias not in merged:
            merged.append(alias)
    host["aliases"] = merged


def reconcile_sighci(library: dict, sighci_entries: list[dict]) -> dict:
    """Fold SIGCHI clusters into existing topics. Keep a topic only when it is new."""
    from hci_osint.topics import SIGHCI_CLUSTERS

    by_cluster = {entry.get("key"): entry for entry in sighci_entries}
    pin_en = {cid: pair[0] for cid, pair in SIGHCI_CLUSTERS.items()}
    sections = {section.get("key"): section for section in library.get("sections") or []}
    popular = list(library.get("popular") or [])
    added = []
    search_rows = []

    def drop_pin(cluster: str) -> None:
        nonlocal popular
        pin = fold_text(pin_en.get(cluster) or "")
        if not pin:
            return
        popular = [item for item in popular if fold_text(item.get("name") or "") != pin]

    for topic in sighci_catalog():
        cluster = topic["cluster"]
        entry = by_cluster.get(cluster)
        if cluster in SECTION_OF:
            section = sections.get(SECTION_OF[cluster])
            if section:
                _merge_people(section, entry, topic["aliases"])
                search_rows.append({**topic, "id": f"tag:{SECTION_OF[cluster]}", "added": False, "authors_n": (entry or {}).get("authors_n") or 0})
            drop_pin(cluster)
            continue
        host = None
        wanted = {fold_text(pin_en.get(cluster) or ""), fold_text(topic["en"]), fold_text(topic["ru"])}
        wanted.discard("")
        for item in popular:
            if fold_text(item.get("name") or "") in wanted:
                host = item
                break
        if host is not None:
            host["name"] = topic["ru"]
            host["name_en"] = topic["en"]
            host["color"] = topic["color"]
            _merge_people(host, entry, topic["aliases"])
            search_rows.append({**topic, "id": host["id"], "added": False, "authors_n": host.get("authors_n") or 0})
            continue
        drop_pin(cluster)
        if entry:
            entry = dict(entry)
            entry["name"] = topic["ru"]
            entry["name_en"] = topic["en"]
            entry["aliases"] = topic["aliases"]
            entry["kind"] = "added"
            entry["color"] = topic["color"]
            added.append(entry)
            search_rows.append({**topic, "id": entry["id"], "added": True, "authors_n": entry.get("authors_n") or 0})
        else:
            search_rows.append({**topic, "id": topic["id"], "added": True, "authors_n": 0})
            added.append(
                {
                    "id": topic["id"],
                    "kind": "added",
                    "key": cluster,
                    "name": topic["ru"],
                    "name_en": topic["en"],
                    "color": topic["color"],
                    "aliases": topic["aliases"],
                    "labs": [],
                    "organizations": [],
                    "authors": [],
                    "authors_n": 0,
                    "publications": [],
                    "pubs_n": 0,
                }
            )

    for index, item in enumerate(added, start=1):
        item["n"] = index
    for index, item in enumerate(popular, start=1):
        item["n"] = index
    library["popular"] = popular
    library["added"] = added
    library["sighci"] = []
    library["sighci_search"] = search_rows
    return library


def load_topic_library(store: Store) -> dict:
    """Prefer the exported snapshot so the first page open does not rebuild it."""
    path = Path(__file__).resolve().parents[1] / "docs" / "data" / "topic-library.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return build_topic_library(store)


def build_topic_library(store: Store) -> dict:
    labs = list(store.get_nodes(type=NodeType.LAB, limit=100_000))
    people = list(store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000))
    labs_by_id = {lab.id: lab for lab in labs}

    people_by_lab: dict[str, list] = defaultdict(list)
    for person in people:
        for lab_id in person.data.get("labs") or []:
            people_by_lab[lab_id].append(person)

    # OpenAlex topic -> people
    oa_people: dict[str, list] = defaultdict(list)
    for person in people:
        seen = set()
        for item in person.data.get("openalex_topics") or []:
            if not isinstance(item, dict):
                continue
            name = (item.get("display_name") or "").strip()
            if not name or name.lower() in GENERIC or name in seen:
                continue
            seen.add(name)
            oa_people[name].append(person)

    pubs = []
    with store.connect() as conn:
        for row in conn.execute(
            "SELECT title, authors, published, url, data FROM publications"
        ):
            title = (row["title"] or "").strip()
            if not title or title.startswith("DOI ") or title.startswith("arXiv "):
                continue
            abstract = ""
            try:
                abstract = (json.loads(row["data"] or "{}").get("abstract") or "")[:400]
            except json.JSONDecodeError:
                abstract = ""
            pubs.append(
                {
                    "title": title,
                    "authors": row["authors"] or "",
                    "published": row["published"] or "",
                    "url": row["url"] or "",
                    "text": f"{title} {abstract}".lower().replace("–", " ").replace("—", " ").replace("-", " "),
                }
            )

    def match_pubs(phrase: str, tokens: list[str]) -> tuple[int, list[dict]]:
        hit = [pub for pub in pubs if _hit(pub["text"], phrase, tokens)]
        hit.sort(key=lambda pub: pub["published"] or "", reverse=True)
        return len(hit), [_pub_row(pub) for pub in hit[:_PUBS_CAP]]

    def lab_brief(lab, number: int) -> dict:
        return {
            "n": number,
            "id": lab.id,
            "label": lab.label,
            "organization": lab.data.get("organization") or "",
            "country": lab.data.get("country") or "",
        }

    def author_brief(person, elsewhere: bool) -> dict:
        lab_ids = [lab_id for lab_id in (person.data.get("labs") or []) if lab_id in labs_by_id]
        lab = labs_by_id[lab_ids[0]] if lab_ids else None
        return {
            "id": person.id,
            "label": person.label,
            "lab_id": lab.id if lab else "",
            "lab": lab.label if lab else "",
            "organization": (lab.data.get("organization") if lab else "") or person.data.get("last_affiliation") or "",
            "elsewhere": elsewhere,
            "photo": person.data.get("photo") or "",
        }

    sections = []
    for tag in HCI_TAGS:
        tagged = [lab for lab in labs if lab.data.get("primary_tag") == tag]
        tagged.sort(key=lambda lab: lab.label.lower())
        lab_ids = {lab.id for lab in tagged}
        orgs: dict[str, int] = defaultdict(int)
        for lab in tagged:
            org = (lab.data.get("organization") or "").strip()
            if org:
                orgs[org] += 1
        members = []
        seen_people = set()
        for lab in tagged:
            for person in people_by_lab.get(lab.id, []):
                if person.id in seen_people:
                    continue
                seen_people.add(person.id)
                members.append(author_brief(person, elsewhere=False))
        for person in people:
            if person.id in seen_people:
                continue
            mapped = []
            for item in person.data.get("openalex_topics") or []:
                if isinstance(item, dict):
                    mapped.extend(map_openalex_label(item.get("display_name") or ""))
            if tag not in mapped:
                continue
            home = [
                labs_by_id[lab_id]
                for lab_id in (person.data.get("labs") or [])
                if lab_id in labs_by_id
            ]
            elsewhere = not any(
                tag == lab.data.get("primary_tag") or tag in (lab.data.get("tags") or [])
                for lab in home
            )
            if not elsewhere and any(lab.id in lab_ids for lab in home):
                continue
            seen_people.add(person.id)
            members.append(author_brief(person, elsewhere=True))
        synonyms = [syn.lower() for syn in TAG_SYNONYMS.get(tag, ()) if syn.strip()]
        matched = [pub for pub in pubs if any(_syn_hit(pub["text"], syn) for syn in synonyms)]
        matched.sort(key=lambda pub: pub["published"] or "", reverse=True)
        sections.append(
            {
                "id": f"tag:{tag}",
                "kind": "section",
                "key": tag,
                "name": TAG_LABELS_RU.get(tag, tag),
                "name_en": tag.replace("_", " "),
                "color": TAG_COLORS.get(tag, "#94a3b8"),
                "labs": [lab_brief(lab, i + 1) for i, lab in enumerate(tagged)],
                "organizations": [
                    {"name": name, "labs": count}
                    for name, count in sorted(orgs.items(), key=lambda kv: (-kv[1], kv[0].lower()))
                ],
                "authors": members[:_AUTHORS_CAP],
                "authors_n": len(members),
                "publications": [_pub_row(pub) for pub in matched[:_PUBS_CAP]],
                "pubs_n": len(matched),
            }
        )
    sections.sort(key=lambda item: len(item["labs"]), reverse=True)
    for index, item in enumerate(sections, start=1):
        item["n"] = index

    popular = []
    for name, persons in oa_people.items():
        phrase, tokens = _needles(name)
        lab_map = {}
        for person in persons:
            for lab_id in person.data.get("labs") or []:
                lab = labs_by_id.get(lab_id)
                if lab and lab.id not in lab_map:
                    lab_map[lab.id] = lab
        pubs_n, pub_rows = match_pubs(phrase, tokens)
        mapped_tags = set(map_openalex_label(name))
        authors = []
        for person in persons:
            home = [
                labs_by_id[lab_id]
                for lab_id in (person.data.get("labs") or [])
                if lab_id in labs_by_id
            ]
            elsewhere = bool(mapped_tags) and not any(
                lab.data.get("primary_tag") in mapped_tags for lab in home
            )
            authors.append(author_brief(person, elsewhere))
        orgs: dict[str, int] = defaultdict(int)
        for lab in lab_map.values():
            org = (lab.data.get("organization") or "").strip()
            if org:
                orgs[org] += 1
        ordered_labs = sorted(lab_map.values(), key=lambda lab: lab.label.lower())
        if len(persons) < 2 and name not in SIGHCI_TOPIC_NAMES:
            continue
        popular.append(
            {
                "id": f"oa:{_slug(name)}",
                "kind": "popular",
                "name": name,
                "labs": [lab_brief(lab, i + 1) for i, lab in enumerate(ordered_labs)],
                "organizations": [
                    {"name": org, "labs": count}
                    for org, count in sorted(orgs.items(), key=lambda kv: (-kv[1], kv[0].lower()))
                ],
                "authors": authors[:_AUTHORS_CAP],
                "authors_n": len(authors),
                "publications": pub_rows,
                "pubs_n": pubs_n,
                "score": len(persons) * 10 + len(ordered_labs),
            }
        )
    popular.sort(key=lambda item: (-item["score"], item["name"].lower()))
    # Keep the 100 busiest OpenAlex topics, and always keep SIGCHI clusters
    # even when a cluster has only a few laureates.
    head = [item for item in popular if item["name"] not in SIGHCI_TOPIC_NAMES][:100]
    pinned = [item for item in popular if item["name"] in SIGHCI_TOPIC_NAMES]
    popular = head + pinned
    for index, item in enumerate(popular, start=1):
        item["n"] = index
        item.pop("score", None)

    library = {"sections": sections, "popular": popular}
    return reconcile_sighci(library, build_sighci_topics(store))
