"""Import SIGCHI award recipients from the Lilalogos/SIGHCI dataset.

People and universities already in the graph are reused. Missing centers,
authors, papers, and topic clusters are added. Running twice does not
create a second copy.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from rapidfuzz import fuzz

from hci_osint.store import Store
from hci_osint.topics import SIGHCI_CLUSTERS
from hci_osint.types import Edge, EdgeType, Node, NodeType, PubType, Publication
from hci_osint.utils import node_id

DEFAULT_PATH = Path("/tmp/sighci/people.json")

# Folded university string -> folded name that already exists in the graph.
ALIASES = {
    "georgia tech": "georgia institute of technology",
    "penn state university": "pennsylvania state university",
    "penn state": "pennsylvania state university",
    "uc berkeley": "university of california berkeley",
    "uc san diego": "university of california san diego",
    "uc san francisco": "university of california san francisco",
    "uc santa cruz": "university of california santa cruz",
    "uc irvine": "university of california irvine",
    "uc davis": "university of california davis",
    "ucla": "university of california los angeles",
    "university of campinas": "campinas",
    "university of grenoble": "grenoble",
    "university of lisbon": "lisboa",
    "goldsmiths": "goldsmiths university of london",
    "weill cornell medicine": "weill cornell",
    "mbzuai": "mohamed bin zayed university of artificial intelligence",
    "unsw canberra": "unsw sydney",
    "kth": "kth royal institute of technology",
    "cmu": "carnegie mellon university",
    "mit": "massachusetts institute of technology",
    "nyu": "new york university",
}

# Used only when the affiliation text has no country.
UNI_COUNTRY = {
    "apple": "США",
    "google": "США",
    "openai": "США",
    "ibm research": "США",
    "microsoft research": "США",
    "bloomberg": "США",
    "boeing": "США",
    "parc": "США",
    "princeton university": "США",
    "stanford university": "США",
}

NICK = {
    "elizabeth": {"liz", "beth"},
    "liz": {"elizabeth"},
    "robert": {"bob", "rob"},
    "bob": {"robert"},
    "william": {"bill", "will"},
    "bill": {"william"},
    "james": {"jim"},
    "jim": {"james"},
    "michael": {"mike"},
    "mike": {"michael"},
    "christopher": {"chris"},
    "chris": {"christopher"},
    "nicholas": {"nick"},
    "nick": {"nicholas"},
    "benjamin": {"ben"},
    "ben": {"benjamin"},
    "daniel": {"dan"},
    "dan": {"daniel"},
    "david": {"dave"},
    "dave": {"david"},
    "alexander": {"alex"},
    "alex": {"alexander"},
    "katherine": {"kate", "kathy"},
    "kate": {"katherine"},
    "jennifer": {"jen"},
    "thomas": {"tom"},
    "tom": {"thomas"},
    "richard": {"rick"},
    "steven": {"steve"},
    "steve": {"steven", "stephen"},
    "stephen": {"steve"},
    "andrew": {"andy"},
    "anthony": {"tony"},
    "gregory": {"greg"},
    "greg": {"gregory"},
    "joseph": {"joe"},
    "joe": {"joseph"},
    "jonathan": {"jon"},
    "jon": {"jonathan"},
}

EN_COUNTRIES = [
    ("united states of america", "США"),
    ("united states", "США"),
    ("united kingdom", "Великобритания"),
    ("south korea", "Республика Корея"),
    ("hong kong", "Гонконг (Китай)"),
    ("new zealand", "Новая Зеландия"),
    ("south africa", "ЮАР"),
    ("costa rica", "Коста-Рика"),
    ("saudi arabia", "Саудовская Аравия"),
    ("sri lanka", "Шри-Ланка"),
    ("united arab emirates", "ОАЭ"),
    ("czech republic", "Чехия"),
    ("germany", "Германия"),
    ("denmark", "Дания"),
    ("sweden", "Швеция"),
    ("finland", "Финляндия"),
    ("france", "Франция"),
    ("canada", "Канада"),
    ("australia", "Австралия"),
    ("japan", "Япония"),
    ("china", "Китай"),
    ("netherlands", "Нидерланды"),
    ("switzerland", "Швейцария"),
    ("austria", "Австрия"),
    ("italy", "Италия"),
    ("spain", "Испания"),
    ("portugal", "Португалия"),
    ("brazil", "Бразилия"),
    ("india", "Индия"),
    ("singapore", "Сингапур"),
    ("belgium", "Бельгия"),
    ("ireland", "Ирландия"),
    ("norway", "Норвегия"),
    ("israel", "Израиль"),
    ("taiwan", "Тайвань"),
    ("mexico", "Мексика"),
    ("chile", "Чили"),
    ("greece", "Греция"),
    ("poland", "Польша"),
    ("russia", "Россия"),
    ("egypt", "Египет"),
    ("namibia", "Намибия"),
    ("kenya", "Кения"),
    ("qatar", "Катар"),
    ("turkey", "Турция"),
    ("czechia", "Чехия"),
    ("korea", "Республика Корея"),
    ("usa", "США"),
    ("uae", "ОАЭ"),
    ("uk", "Великобритания"),
]

RU_COUNTRIES = [
    "Гонконг (Китай)",
    "Республика Корея",
    "Великобритания",
    "Новая Зеландия",
    "Саудовская Аравия",
    "Коста-Рика",
    "Шри-Ланка",
    "Нидерланды",
    "Швейцария",
    "Австралия",
    "Германия",
    "Португалия",
    "Сингапур",
    "Финляндия",
    "Австрия",
    "Бельгия",
    "Бразилия",
    "Ирландия",
    "Канада",
    "Мексика",
    "Норвегия",
    "Россия",
    "Франция",
    "Швеция",
    "Япония",
    "Греция",
    "Дания",
    "Израиль",
    "Индия",
    "Испания",
    "Италия",
    "Китай",
    "Польша",
    "Тайвань",
    "Чехия",
    "Чили",
    "Египет",
    "Намибия",
    "Кения",
    "Катар",
    "Турция",
    "ОАЭ",
    "США",
    "ЮАР",
]


def fold(text: str | None) -> str:
    raw = unicodedata.normalize("NFKD", text or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = raw.lower().replace("ё", "е")
    raw = re.sub(r"[^a-z0-9 ]+", " ", raw)
    return re.sub(r"\s+", " ", raw).strip()


def _tokens(name: str) -> list[str]:
    return [part for part in fold(name).split() if len(part) > 1]


def _same_first(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right:
        return True
    if right in NICK.get(left, ()) or left in NICK.get(right, ()):
        return True
    if len(left) >= 3 and len(right) >= 3 and (left.startswith(right) or right.startswith(left)):
        return True
    return False


def country_of(affiliation: str, university: str) -> str:
    raw = affiliation or ""
    for name in sorted(RU_COUNTRIES, key=len, reverse=True):
        if name in raw:
            return name
    folded = fold(raw)
    for key, label in sorted(EN_COUNTRIES, key=lambda item: len(item[0]), reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(key)}(?![a-z])", folded):
            return label
    uni = fold(university)
    if "africa" in uni:
        return ""
    return UNI_COUNTRY.get(uni, "")


def _awards(person: dict) -> str:
    parts = []
    for award in person.get("awards") or []:
        label = (award.get("label") or award.get("type") or "").strip()
        year = award.get("year")
        if label and year and str(year) not in label:
            parts.append(f"{label} ({year})")
        elif label:
            parts.append(label)
    return "; ".join(parts)


def _personal_site(links: dict | None) -> str:
    url = ((links or {}).get("website") or "").strip()
    if not url.startswith("http"):
        return ""
    host = url.lower()
    if "scholar.google" in host or "dblp.org/search" in host:
        return ""
    return url


def _topic(cluster: str) -> tuple[str, str]:
    return SIGHCI_CLUSTERS.get(cluster) or ("Human-computer interaction foundations", "Interaction_Design")


class _Index:
    def __init__(self, store: Store):
        self.people_by_last: dict[str, list[Node]] = defaultdict(list)
        self.people: dict[str, Node] = {}
        self.orgs: list[Node] = []
        self.labs: dict[str, Node] = {}
        self.lab_org: dict[str, str] = {}
        self.org_labs: dict[str, list[str]] = defaultdict(list)
        self.leads: set[tuple[str, str]] = set()
        self.titles: dict[str, dict] = {}
        for person in store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000):
            self.people[person.id] = person
            parts = _tokens(person.label)
            if parts:
                self.people_by_last[parts[-1]].append(person)
        for org in store.get_nodes(type=NodeType.ORGANIZATION, limit=100_000):
            self.orgs.append(org)
        for lab in store.get_nodes(type=NodeType.LAB, limit=100_000):
            self.labs[lab.id] = lab
        with store.connect() as conn:
            for row in conn.execute(
                "SELECT source, target FROM edges WHERE type='PART_OF'"
            ):
                if row["source"] in self.labs:
                    self.lab_org[row["source"]] = row["target"]
                    self.org_labs[row["target"]].append(row["source"])
            for row in conn.execute("SELECT source, target FROM edges WHERE type='LEADS'"):
                self.leads.add((row["source"], row["target"]))
            for row in conn.execute("SELECT id, title, lab_ids, sources, data FROM publications"):
                key = fold(row["title"])
                if key and key not in self.titles:
                    self.titles[key] = {
                        "id": row["id"],
                        "lab_ids": row["lab_ids"],
                        "sources": row["sources"],
                        "data": row["data"],
                    }

    def match_person(self, name: str) -> Node | None:
        parts = _tokens(name)
        if len(parts) < 2:
            return None
        exact = fold(name)
        hits = []
        for person in self.people_by_last.get(parts[-1], []):
            other = _tokens(person.label)
            if not other or other[-1] != parts[-1]:
                continue
            if fold(person.label) == exact or _same_first(parts[0], other[0]):
                hits.append(person)
        if not hits:
            return None
        identical = [person for person in hits if fold(person.label) == exact]
        if len(identical) == 1:
            return identical[0]
        if len(hits) == 1:
            return hits[0]
        return None

    def match_org(self, university: str) -> Node | None:
        query = fold(university)
        if not query or query in {"independent", "independent consultant", "sigchi volunteer service"}:
            return None
        query = ALIASES.get(query, query)
        best: tuple[int, int, Node | None] = (0, 0, None)
        for org in self.orgs:
            full = fold(org.data.get("full_name") or "")
            label = fold(org.label)
            score = max(fuzz.token_set_ratio(query, label), fuzz.token_set_ratio(query, full))
            if query == label or query == full:
                score = 100
            elif len(query) >= 8 and (query in full or (full and full in query)):
                score = max(score, 95)
            length = len(full or label)
            if score > best[0] or (score == best[0] and score >= 90 and length < best[1]):
                best = (score, length or 999, org)
        if best[0] >= 90 and best[2] is not None:
            return best[2]
        if len(query) >= 12:
            best_lab: tuple[int, Node | None] = (0, None)
            for lab in self.labs.values():
                for cand in (fold(lab.label), fold(lab.data.get("organization") or "")):
                    if not cand:
                        continue
                    score = fuzz.token_set_ratio(query, cand)
                    if score > best_lab[0]:
                        best_lab = (score, lab)
            if best_lab[0] >= 92 and best_lab[1] is not None:
                org_id = self.lab_org.get(best_lab[1].id)
                if org_id:
                    for org in self.orgs:
                        if org.id == org_id:
                            return org
        parts = [part.strip() for part in re.split(r"\s*/\s*", university) if part.strip()]
        if len(parts) > 1:
            for part in parts:
                found = self.match_org(part)
                if found is not None:
                    return found
        return None


def load_people(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    people = payload.get("people") if isinstance(payload, dict) else payload
    if not isinstance(people, list):
        raise ValueError(f"No people in {path}")
    return people


def import_sighci(store: Store, path: Path = DEFAULT_PATH, write: bool = False) -> dict:
    people = load_people(path)
    index = _Index(store)
    stats = Counter()
    fuzzy = []
    missing_unis = []
    new_orgs: dict[str, Node] = {}
    new_labs: dict[str, dict] = {}
    lab_people: dict[str, list[dict]] = defaultdict(list)
    pub_groups: dict[str, dict] = {}

    for person in people:
        name = (person.get("name") or "").strip()
        if not name:
            continue
        university = (person.get("university") or "").strip() or "Independent"
        cluster = person.get("cluster") or "foundations"
        topic_en, tag = _topic(cluster)
        country = country_of(person.get("affiliation") or "", university)
        matched = index.match_person(name)
        if matched is not None:
            stats["people_already"] += 1
            if fold(matched.label) != fold(name):
                fuzzy.append((name, matched.label))
        else:
            stats["people_added"] += 1
        org = index.match_org(university)
        if org is None and university in {item[0] for item in missing_unis}:
            pass
        home_lab = None
        if matched is not None and org is not None:
            org_lab_ids = set(index.org_labs.get(org.id, []))
            for lab_id in matched.data.get("labs") or []:
                if lab_id in org_lab_ids or fold(index.labs[lab_id].data.get("organization") or "") == fold(
                    org.data.get("full_name") or org.label
                ):
                    home_lab = lab_id
                    break
        if home_lab is None:
            if org is None:
                stats_key = "org:" + fold(university)
                if stats_key not in new_orgs and not any(item[0] == university for item in missing_unis):
                    missing_unis.append((university, country))
                org_id = node_id("org", university)
                if org_id not in new_orgs:
                    new_orgs[org_id] = Node(
                        id=org_id,
                        type=NodeType.ORGANIZATION,
                        label=university.split(",")[0].strip(),
                        data={
                            "full_name": university,
                            "country": country,
                            "city": "",
                            "root": True,
                            "source": "sighci",
                            "flowsint_type": "Organization",
                        },
                    )
                org_key = org_id
                org_name = university
                has_labs = False
            else:
                org_key = org.id
                org_name = (org.data.get("full_name") or org.label or university).strip()
                has_labs = bool(index.org_labs.get(org.id))
            lab_key = "sighci-lab:" + org_key
            if lab_key not in new_labs:
                label = f"{org_name} · SIGCHI" if has_labs else org_name
                new_labs[lab_key] = {
                    "id": node_id("lab", org_name, "sighci"),
                    "label": label,
                    "organization": org_name,
                    "org_id": org.id if org is not None else org_key,
                    "org_is_new": org is None,
                    "countries": Counter(),
                    "tags": Counter(),
                    "clusters": [],
                }
            bucket = new_labs[lab_key]
            if country:
                bucket["countries"][country] += 1
            bucket["tags"][tag] += 1
            label_ru = (person.get("clusterLabel") or topic_en).strip()
            if label_ru not in bucket["clusters"]:
                bucket["clusters"].append(label_ru)
            home_lab = bucket["id"]
            stats["people_new_lab"] += 1
        else:
            stats["people_kept_lab"] += 1
        record = {
            "source": person,
            "name": name,
            "matched": matched,
            "home_lab": home_lab,
            "university": university,
            "country": country,
            "topic_en": topic_en,
            "tag": tag,
            "cluster": cluster,
        }
        lab_people[home_lab].append(record)

        for paper in person.get("papersScholar") or []:
            title = (paper.get("title") or "").strip()
            key = fold(title)
            if len(key) < 12:
                continue
            group = pub_groups.get(key)
            if group is None:
                group = {
                    "title": title,
                    "title_ru": (paper.get("titleRu") or "").strip(),
                    "url": (paper.get("url") or "").strip(),
                    "authors": [],
                    "labs": [],
                    "country": country,
                }
                pub_groups[key] = group
            if name not in group["authors"]:
                group["authors"].append(name)
            if home_lab and home_lab not in group["labs"]:
                group["labs"].append(home_lab)
            if not group["title_ru"] and paper.get("titleRu"):
                group["title_ru"] = paper["titleRu"].strip()
            if not group["country"] and country:
                group["country"] = country

    for key in pub_groups:
        if key in index.titles:
            stats["papers_already"] += 1
        else:
            stats["papers_added"] += 1
    stats["orgs_added"] = len(new_orgs)
    stats["labs_added"] = len(new_labs)
    stats["topics"] = len({item["topic_en"] for rows in lab_people.values() for item in rows})

    plan = {
        "people": stats["people_already"] + stats["people_added"],
        "people_already": stats["people_already"],
        "people_added": stats["people_added"],
        "people_kept_lab": stats["people_kept_lab"],
        "people_new_lab": stats["people_new_lab"],
        "orgs_added": stats["orgs_added"],
        "labs_added": stats["labs_added"],
        "papers": len(pub_groups),
        "papers_already": stats["papers_already"],
        "papers_added": stats["papers_added"],
        "topics": stats["topics"],
        "fuzzy": fuzzy[:30],
        "new_orgs": [node.label for node in new_orgs.values()],
    }
    if not write:
        return plan

    for org in new_orgs.values():
        if not org.data.get("country"):
            for bucket in new_labs.values():
                if bucket["org_id"] == org.id and bucket["countries"]:
                    org.data["country"] = bucket["countries"].most_common(1)[0][0]
                    break
        if store.get_node(org.id) is None:
            store.upsert_node(org)
            if org.data.get("country"):
                country_id = node_id("loc", org.data["country"])
                if store.get_node(country_id) is None:
                    store.upsert_node(
                        Node(
                            id=country_id,
                            type=NodeType.LOCATION,
                            label=org.data["country"],
                            data={"kind": "country", "flowsint_type": "Location"},
                        )
                    )

    for bucket in new_labs.values():
        country = bucket["countries"].most_common(1)[0][0] if bucket["countries"] else ""
        if not country and not bucket["org_is_new"]:
            for lab_id in index.org_labs.get(bucket["org_id"], []):
                country = (index.labs[lab_id].data.get("country") or "").strip()
                if country:
                    break
        tag = bucket["tags"].most_common(1)[0][0]
        extra_tags = [item for item, _count in bucket["tags"].most_common(3) if item != tag]
        leaders = []
        for record in lab_people.get(bucket["id"], []):
            parts = record["name"].split()
            leaders.append(
                {
                    "full_name": record["name"],
                    "first_name": parts[0] if parts else "",
                    "last_name": parts[-1] if len(parts) > 1 else "",
                    "role": "SIGCHI",
                }
            )
        existing = store.get_node(bucket["id"])
        if existing is None:
            store.upsert_node(
                Node(
                    id=bucket["id"],
                    type=NodeType.LAB,
                    label=bucket["label"],
                    data={
                        "organization": bucket["organization"],
                        "country": country,
                        "city": "",
                        "level": "Центр / институт / подразделение",
                        "topic": "; ".join(bucket["clusters"]),
                        "website": "",
                        "sigchi": "; ".join(leader["full_name"] for leader in leaders),
                        "leaders": leaders,
                        "source": "sighci",
                        "primary_tag": tag,
                        "tags": [tag, *extra_tags],
                        "site_status": "не проверен",
                        "flowsint_type": "Organization",
                    },
                )
            )
        else:
            store.update_node_data(
                existing.id,
                {
                    "sigchi": "; ".join(leader["full_name"] for leader in leaders),
                    "leaders": leaders,
                    "source": "sighci",
                },
            )
        store.upsert_edge(
            Edge(
                id=node_id("edge", bucket["id"], "PART_OF", bucket["org_id"]),
                source=bucket["id"],
                target=bucket["org_id"],
                type=EdgeType.PART_OF,
                label="PART_OF",
                data={"source": "sighci"},
            )
        )
        if country:
            country_id = node_id("loc", country)
            if store.get_node(country_id) is None:
                store.upsert_node(
                    Node(
                        id=country_id,
                        type=NodeType.LOCATION,
                        label=country,
                        data={"kind": "country", "flowsint_type": "Location"},
                    )
                )
            store.upsert_edge(
                Edge(
                    id=node_id("edge", bucket["id"], "IN_COUNTRY", country_id),
                    source=bucket["id"],
                    target=country_id,
                    type=EdgeType.IN_COUNTRY,
                    label="IN_COUNTRY",
                )
            )

    for records in lab_people.values():
        for record in records:
            person = record["source"]
            topic_en = record["topic_en"]
            cluster = record["cluster"]
            awards = _awards(person)
            site = _personal_site(person.get("links"))
            note = ""
            if person.get("deceased"):
                note = person.get("deathNote") or (
                    f"умер в {person['deathYear']}" if person.get("deathYear") else "умер"
                )
            topic_row = {
                "display_name": topic_en,
                "source": "sighci",
                "id": f"sighci:{cluster}",
            }
            matched = record["matched"]
            home = record["home_lab"]
            if matched is None:
                parts = record["name"].split()
                topics = [topic_row]
                store.upsert_node(
                    Node(
                        id=node_id("person", record["name"]),
                        type=NodeType.INDIVIDUAL,
                        label=record["name"],
                        data={
                            "full_name": record["name"],
                            "first_name": parts[0] if parts else "",
                            "last_name": parts[-1] if len(parts) > 1 else "",
                            "role": "SIGCHI",
                            "labs": [home] if home else [],
                            "organization": record["university"],
                            "last_affiliation": person.get("affiliation") or record["university"],
                            "website": site,
                            "topic": (person.get("clusterLabel") or topic_en),
                            "name_ru": person.get("nameRu") or "",
                            "sighci": True,
                            "sighci_id": person.get("id") or "",
                            "sighci_awards": awards,
                            "sighci_cluster": person.get("clusterLabel") or topic_en,
                            "sighci_note": note,
                            "cited_by": person.get("citedBy") or 0,
                            "openalex_topics": topics,
                            "flowsint_type": "Individual",
                            "source": "sighci",
                        },
                    )
                )
                person_id = node_id("person", record["name"])
            else:
                person_id = matched.id
                labs = list(matched.data.get("labs") or [])
                if home and home not in labs:
                    labs.append(home)
                topics = list(matched.data.get("openalex_topics") or [])
                have = set()
                for item in topics:
                    if isinstance(item, dict):
                        have.add((item.get("display_name") or "").lower())
                if topic_en.lower() not in have:
                    topics.append(topic_row)
                patch = {
                    "labs": labs,
                    "sighci": True,
                    "sighci_id": person.get("id") or "",
                    "sighci_awards": awards,
                    "sighci_cluster": person.get("clusterLabel") or topic_en,
                    "name_ru": person.get("nameRu") or matched.data.get("name_ru") or "",
                    "openalex_topics": topics,
                    "source_sighci": True,
                }
                if note:
                    patch["sighci_note"] = note
                if person.get("citedBy"):
                    patch["cited_by"] = person["citedBy"]
                if not matched.data.get("website") and site:
                    patch["website"] = site
                if not matched.data.get("last_affiliation"):
                    patch["last_affiliation"] = person.get("affiliation") or record["university"]
                if not matched.data.get("topic"):
                    patch["topic"] = person.get("clusterLabel") or topic_en
                if not matched.data.get("organization"):
                    patch["organization"] = record["university"]
                store.update_node_data(person_id, patch)
            if home and (person_id, home) not in index.leads:
                store.upsert_edge(
                    Edge(
                        id=node_id("edge", person_id, "LEADS", home),
                        source=person_id,
                        target=home,
                        type=EdgeType.LEADS,
                        label="SIGCHI",
                        data={"role": "SIGCHI", "source": "sighci"},
                    )
                )
                index.leads.add((person_id, home))

    fresh: list[Publication] = []
    attached = 0
    with store.connect() as conn:
        for key, group in pub_groups.items():
            existing = index.titles.get(key)
            if existing is None:
                continue
            old_labs = set(json.loads(existing["lab_ids"] or "[]"))
            old_sources = set(json.loads(existing["sources"] or "[]"))
            try:
                data = json.loads(existing["data"] or "{}")
            except json.JSONDecodeError:
                data = {}
            labs = sorted(old_labs | set(group["labs"]))
            sources = sorted(old_sources | {"sighci"})
            if group["title_ru"] and not data.get("title_ru"):
                data["title_ru"] = group["title_ru"]
            data["sighci"] = True
            if labs == sorted(old_labs) and sources == sorted(old_sources):
                continue
            conn.execute(
                "UPDATE publications SET lab_ids=?, sources=?, data=? WHERE id=?",
                (
                    json.dumps(labs, ensure_ascii=False),
                    json.dumps(sources, ensure_ascii=False),
                    json.dumps(data, ensure_ascii=False),
                    existing["id"],
                ),
            )
            attached += 1
    for key, group in pub_groups.items():
        if key in index.titles:
            continue
        fresh.append(
            Publication(
                id="sighci:" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16],
                title=group["title"],
                authors="; ".join(group["authors"]),
                pub_type=PubType.ARTICLE,
                url=group["url"] or None,
                sources=["sighci"],
                lab_ids=group["labs"],
                country=group["country"],
                is_new=False,
                data={
                    "sighci": True,
                    "title_ru": group["title_ru"],
                },
            )
        )
    store.upsert_publications(fresh)
    plan["papers_attached"] = attached
    plan["papers_inserted"] = len(fresh)
    return plan


def fetch_portraits(store: Store, path: Path = DEFAULT_PATH) -> dict:
    """Save SIGCHI portraits for people who do not have one yet."""
    import httpx

    from hci_osint.enrichers.leader_photos import PHOTOS_DIR, _save_thumb

    people = load_people(path)
    by_id = {person.get("id"): person for person in people if person.get("id")}
    targets = []
    for node in store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000):
        if node.data.get("photo"):
            continue
        src = by_id.get(node.data.get("sighci_id") or "")
        url = (src or {}).get("portraitUrl") or ""
        if url.startswith("http"):
            targets.append((node.id, url))
    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    saved = 0
    failed = 0

    def pull(item: tuple[str, str]) -> tuple[str, bool]:
        node_id, url = item
        try:
            response = httpx.get(
                url,
                timeout=20,
                follow_redirects=True,
                headers={
                    "User-Agent": "HCI-OSINT/1.0 (portraits)",
                    "Referer": "https://scholar.google.com/",
                },
            )
        except Exception:
            return node_id, False
        body = response.content or b""
        if response.status_code != 200 or len(body) < 2500:
            return node_id, False
        dest = PHOTOS_DIR / f"{node_id.split(':')[-1]}.jpg"
        return node_id, _save_thumb(body, dest)

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=8) as pool:
        for node_id, ok in pool.map(pull, targets):
            if not ok:
                failed += 1
                continue
            store.update_node_data(
                node_id,
                {
                    "photo": f"static/photos/{node_id.split(':')[-1]}.jpg",
                    "photo_source": "sighci",
                    "photo_checked": True,
                },
            )
            saved += 1
    return {"tried": len(targets), "saved": saved, "failed": failed}


def main() -> None:
    import sys

    path = Path(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else DEFAULT_PATH
    write = "--write" in sys.argv
    store = Store()
    if "--photos" in sys.argv:
        print(json.dumps(fetch_portraits(store, path), ensure_ascii=False))
        return
    result = import_sighci(store, path, write=write)
    print(json.dumps({k: v for k, v in result.items() if k != "fuzzy"}, ensure_ascii=False, indent=2))
    print("fuzzy", len(result.get("fuzzy") or []))
    for left, right in result.get("fuzzy") or []:
        print(f"  {left}  =  {right}")
    print("new orgs", len(result.get("new_orgs") or []))
    for name in result.get("new_orgs") or []:
        print(f"  {name}")


if __name__ == "__main__":
    main()
