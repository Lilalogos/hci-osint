"""Publications of the SCImago HCI journals for the last 10 years.

Crossref is the source: each work carries the article URL on the publisher site,
the authors, and affiliation strings. Institutions become organizations,
departments become labs (so they join the map and the graph), and authors
become people attached to those labs.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from rapidfuzz import fuzz

from hci_osint.geo import COUNTRY_EN
from hci_osint.store import Store
from hci_osint.types import Edge, EdgeType, Node, NodeType, Publication, PubType
from hci_osint.utils import clean_person_name, node_id

ROOT = Path(__file__).resolve().parents[2]
JOURNALS_PATH = ROOT / "docs" / "data" / "journals.json"
WORKS_DIR = ROOT / "docs" / "data" / "journal-works"
STATE_PATH = ROOT / "data" / "journal_harvest_state.json"
SINCE = date(2016, 1, 1)
UNTIL = date(2026, 12, 8)
UA = "hci-osint/1.0 (mailto:hci-osint@local.research)"

_COUNTRY = {name.lower(): ru for ru, name in COUNTRY_EN.items()}
_COUNTRY.update(
    {
        "usa": "США",
        "u.s.a.": "США",
        "u.s.": "США",
        "us": "США",
        "united states": "США",
        "united states of america": "США",
        "uk": "Великобритания",
        "u.k.": "Великобритания",
        "united kingdom": "Великобритания",
        "england": "Великобритания",
        "scotland": "Великобритания",
        "wales": "Великобритания",
        "great britain": "Великобритания",
        "south korea": "Республика Корея",
        "republic of korea": "Республика Корея",
        "korea": "Республика Корея",
        "korea, republic of": "Республика Корея",
        "p.r. china": "Китай",
        "pr china": "Китай",
        "people's republic of china": "Китай",
        "peoples republic of china": "Китай",
        "hong kong": "Гонконг (Китай)",
        "hong kong sar": "Гонконг (Китай)",
        "taiwan": "Тайвань",
        "russian federation": "Россия",
        "the netherlands": "Нидерланды",
        "holland": "Нидерланды",
        "czech republic": "Чехия",
        "czechia": "Чехия",
        "uae": "ОАЭ",
        "united arab emirates": "ОАЭ",
        "iran": "Иран",
        "islamic republic of iran": "Иран",
    }
)

_DEPT = (
    "department",
    "dept",
    "laboratory",
    "laboratories",
    " lab",
    "school of",
    "faculty",
    "centre",
    "center",
    "institute",
    "division",
    "group",
    "кафедр",
    "лаборатор",
    "факультет",
    "институт",
)
_ORG = (
    "university",
    "universit",
    "college",
    "polytechnic",
    "academy",
    "institute of technology",
    "универс",
    "академи",
)
_SKIP_TYPES = {"component", "peer-review", "grant", "dataset", "reference-entry"}
_GENERIC_PATH = {"articles", "article", "doi", "pdf", "content", "science", "full", "abs"}


def _fold(value: str) -> str:
    return " ".join((value or "").lower().replace("–", "-").replace("—", "-").split())


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503) and attempt < 5:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < 5:
                time.sleep(3 * (attempt + 1))
                continue
            raise
    return {}


def _country_ru(text: str) -> str:
    key = _fold(text).strip(" .")
    return _COUNTRY.get(key, "")


def _score(query: str, candidate: str) -> int:
    left = _fold(query)
    right = _fold(candidate)
    if not left or not right:
        return 0
    if left == right:
        return 100
    score = fuzz.token_sort_ratio(left, right)
    if min(len(left), len(right)) < 18:
        return score if score >= 98 else 0
    return score


def resolve_journal(title: str) -> dict | None:
    query = title.replace("(discontinued)", "").replace("(N.Y.)", "").strip()
    url = "https://api.crossref.org/journals?" + urllib.parse.urlencode({"query": query, "rows": "8"})
    payload = _get(url)
    items = (payload.get("message") or {}).get("items") or []
    best = None
    best_score = 0
    for item in items:
        score = _score(query, item.get("title") or "")
        if score > best_score:
            best, best_score = item, score
    if not best or best_score < 92:
        return None
    issn = (best.get("ISSN") or [""])[0]
    if not issn:
        return None
    return {
        "title": best.get("title") or query,
        "issn": issn,
        "publisher": best.get("publisher") or "",
        "score": best_score,
    }


def _issued(item: dict) -> date | None:
    parts = ((item.get("issued") or {}).get("date-parts") or [[]])[0]
    if not parts or not parts[0]:
        return None
    year = int(parts[0])
    month = int(parts[1]) if len(parts) > 1 and parts[1] else 1
    day = int(parts[2]) if len(parts) > 2 and parts[2] else 1
    try:
        return date(year, month, day)
    except ValueError:
        return date(year, 1, 1)


def _article_url(item: dict) -> str:
    links = [link.get("URL") or "" for link in item.get("link") or [] if link.get("URL")]
    html = [
        link.get("URL")
        for link in item.get("link") or []
        if (link.get("content-type") or "").startswith("text/html") and link.get("URL")
    ]
    for url in html + links:
        if "doi.org" not in url:
            return url
    return item.get("URL") or ""


def _split_unit(name: str) -> tuple[str, str]:
    match = re.match(
        r"^(?P<org>.+?\bUniversity)\s+(?P<dept>.+\b(?:Lab|Laboratory|School|Department|Faculty|Centre|Center))$",
        name,
        re.IGNORECASE,
    )
    if not match:
        return name, ""
    return match.group("org").strip(), match.group("dept").strip()


def _parse_affiliation(raw: str, place: str = "") -> dict:
    name = re.sub(r"(,\s*)+", ", ", raw or "")
    name = name.strip(" ,.;")
    country = _country_ru(place)
    parts = [part.strip(" .;") for part in name.split(",") if part.strip(" .;")]
    if parts and not country and _country_ru(parts[-1]):
        country = _country_ru(parts[-1])
        parts = parts[:-1]
    department = ""
    organization = ""
    for part in parts:
        folded = _fold(part)
        if not department and any(hint in folded for hint in _DEPT):
            department = part
        elif not organization and any(hint in folded for hint in _ORG):
            organization = part
    if not organization and parts:
        organization, extra = _split_unit(parts[0] if not department else " ".join(parts))
        if extra and not department:
            department = extra
    if not organization:
        leftovers = [part for part in parts if part != department]
        organization = leftovers[-1] if leftovers else ""
    city = ""
    for part in reversed(parts):
        if part not in (department, organization) and not part[:1].isdigit() and len(part) > 2:
            city = part
            break
    if not organization:
        organization = department
        department = ""
    return {"organization": organization, "department": department, "city": city, "country": country}


def _level(department: str) -> str:
    folded = _fold(department)
    if any(hint in folded for hint in ("lab", "laboratory", "group", "лаборатор", "групп")):
        return "Лаборатория / группа"
    return "Центр / институт / подразделение"


class CatalogWriter:
    def __init__(self, store: Store):
        self.store = store
        self.nodes: dict[str, Node] = {}

    def _node(self, node_id_: str) -> Node | None:
        if node_id_ in self.nodes:
            return self.nodes[node_id_]
        found = self.store.get_node(node_id_)
        if found:
            self.nodes[node_id_] = found
        return found

    def _save_new(self, node: Node) -> None:
        self.store.upsert_node(node)
        self.nodes[node.id] = node

    def _patch(self, node: Node, patch: dict) -> None:
        if not patch:
            return
        self.store.update_node_data(node.id, patch)
        node.data.update(patch)

    def place(self, affiliation: dict, journal_title: str) -> str:
        org_name = (affiliation.get("organization") or "").strip()
        if len(org_name) < 3:
            return ""
        country = affiliation.get("country") or ""
        city = affiliation.get("city") or ""
        department = (affiliation.get("department") or "").strip()
        org_id = node_id("org", org_name)
        org = self._node(org_id)
        if org is None:
            self._save_new(
                Node(
                    id=org_id,
                    type=NodeType.ORGANIZATION,
                    label=org_name,
                    data={
                        "full_name": org_name,
                        "country": country,
                        "city": city,
                        "source": "crossref-journal",
                        "journals": [journal_title],
                        "flowsint_type": "Organization",
                    },
                )
            )
        else:
            journals = list(org.data.get("journals") or [])
            patch = {}
            if journal_title not in journals:
                journals.append(journal_title)
                patch["journals"] = journals[:40]
            if country and not org.data.get("country"):
                patch["country"] = country
            if city and not org.data.get("city"):
                patch["city"] = city
            self._patch(org, patch)

        lab_label = department or org_name
        lab_id = node_id("lab", lab_label, org_name)
        lab = self._node(lab_id)
        if lab is None:
            self._save_new(
                Node(
                    id=lab_id,
                    type=NodeType.LAB,
                    label=lab_label,
                    data={
                        "organization": org_name,
                        "country": country,
                        "city": city,
                        "level": _level(department) if department else "Центр / институт / подразделение",
                        "source": "crossref-journal",
                        "journals": [journal_title],
                        "flowsint_type": "Organization",
                    },
                )
            )
            self.store.upsert_edge(
                Edge(
                    id=node_id("edge", lab_id, "PART_OF", org_id),
                    source=lab_id,
                    target=org_id,
                    type=EdgeType.PART_OF,
                    label="PART_OF",
                )
            )
            self._locate(lab_id, city, country)
        else:
            journals = list(lab.data.get("journals") or [])
            patch = {}
            if journal_title not in journals:
                journals.append(journal_title)
                patch["journals"] = journals[:40]
            if country and not lab.data.get("country"):
                patch["country"] = country
            if city and not lab.data.get("city"):
                patch["city"] = city
            self._patch(lab, patch)
        if country:
            self._locate(lab_id, city, country)
        return lab_id

    def _locate(self, lab_id: str, city: str, country: str) -> None:
        if not country:
            return
        country_id = node_id("loc", country)
        if self._node(country_id) is None:
            self._save_new(
                Node(
                    id=country_id,
                    type=NodeType.LOCATION,
                    label=country,
                    data={"kind": "country", "flowsint_type": "Location"},
                )
            )
        self.store.upsert_edge(
            Edge(
                id=node_id("edge", lab_id, "IN_COUNTRY", country_id),
                source=lab_id,
                target=country_id,
                type=EdgeType.IN_COUNTRY,
                label="IN_COUNTRY",
            )
        )
        if not city:
            return
        city_id = node_id("loc", city, country)
        if self._node(city_id) is None:
            self._save_new(
                Node(
                    id=city_id,
                    type=NodeType.LOCATION,
                    label=city,
                    data={"kind": "city", "country": country, "flowsint_type": "Location"},
                )
            )
        self.store.upsert_edge(
            Edge(
                id=node_id("edge", lab_id, "IN_CITY", city_id),
                source=lab_id,
                target=city_id,
                type=EdgeType.IN_CITY,
                label="IN_CITY",
            )
        )
        self.store.upsert_edge(
            Edge(
                id=node_id("edge", city_id, "IN_COUNTRY", country_id),
                source=city_id,
                target=country_id,
                type=EdgeType.IN_COUNTRY,
                label="IN_COUNTRY",
            )
        )

    def author(self, name: str, orcid: str, lab_id: str, affiliation: dict) -> None:
        name = clean_person_name(name)
        if len(name) < 3:
            return
        person_id = node_id("person", name)
        person = self._node(person_id)
        labs = [lab_id] if lab_id else []
        if person is None:
            self._save_new(
                Node(
                    id=person_id,
                    type=NodeType.INDIVIDUAL,
                    label=name,
                    data={
                        "full_name": name,
                        "orcid": orcid,
                        "organization": affiliation.get("organization") or "",
                        "country": affiliation.get("country") or "",
                        "city": affiliation.get("city") or "",
                        "last_affiliation": affiliation.get("organization") or "",
                        "labs": labs,
                        "source": "crossref-journal",
                        "flowsint_type": "Individual",
                    },
                )
            )
            return
        patch = {}
        if orcid and not person.data.get("orcid"):
            patch["orcid"] = orcid
        if affiliation.get("organization") and not person.data.get("organization"):
            patch["organization"] = affiliation["organization"]
            patch["last_affiliation"] = affiliation["organization"]
        if affiliation.get("country") and not person.data.get("country"):
            patch["country"] = affiliation["country"]
        if affiliation.get("city") and not person.data.get("city"):
            patch["city"] = affiliation["city"]
        have = list(person.data.get("labs") or [])
        if lab_id and lab_id not in have:
            have.append(lab_id)
            patch["labs"] = have[:30]
        self._patch(person, patch)


def _homepage(urls: list[str]) -> str:
    hosts: dict[str, int] = {}
    for url in urls:
        try:
            parsed = urllib.parse.urlparse(url)
        except Exception:
            continue
        host = (parsed.hostname or "").lower()
        if not parsed.scheme or not host or host.endswith("doi.org"):
            continue
        path = [part for part in parsed.path.split("/") if part]
        if path and path[0].lower() not in _GENERIC_PATH:
            key = f"{parsed.scheme}://{parsed.hostname}/{path[0]}"
        else:
            key = f"{parsed.scheme}://{parsed.hostname}"
        hosts[key] = hosts.get(key, 0) + 1
    if not hosts:
        return ""
    return max(hosts, key=hosts.get)


def harvest_journal(store: Store, journal: dict, writer: CatalogWriter) -> dict:
    resolved = resolve_journal(journal["title"])
    if not resolved:
        return {"ok": False, "reason": "journal not resolved"}
    issn = resolved["issn"]
    cursor = "*"
    pubs: list[Publication] = []
    slim: list[dict] = []
    pages = 0
    seen_urls: list[str] = []
    while cursor and pages < 400:
        url = (
            f"https://api.crossref.org/journals/{urllib.parse.quote(issn)}/works?"
            f"filter=from-pub-date:{SINCE.isoformat()},until-pub-date:{UNTIL.isoformat()}"
            f"&rows=200&select=DOI,title,author,issued,URL,link,type,container-title"
            f"&cursor={urllib.parse.quote(cursor, safe='')}"
        )
        payload = _get(url)
        message = payload.get("message") or {}
        items = message.get("items") or []
        if pages == 0:
            print(f"  {journal['rank']} {journal['title']}: {message.get('total-results')} works", flush=True)
        for item in items:
            kind = item.get("type") or ""
            if kind in _SKIP_TYPES:
                continue
            published = _issued(item)
            if published and (published < SINCE or published > UNTIL):
                continue
            title = ((item.get("title") or [""])[0] or "").strip()
            if not title:
                continue
            article = _article_url(item)
            if article:
                seen_urls.append(article)
            names: list[str] = []
            lab_ids: list[str] = []
            country = ""
            for author in (item.get("author") or [])[:30]:
                name = clean_person_name(" ".join(part for part in (author.get("given") or "", author.get("family") or "") if part))
                if not name:
                    name = clean_person_name(author.get("name") or "")
                if not name:
                    continue
                names.append(name)
                affiliation = {"organization": "", "department": "", "city": "", "country": ""}
                raws = author.get("affiliation") or []
                if raws:
                    first = raws[0] or {}
                    place = ((first.get("place") or [""])[0] or "")
                    affiliation = _parse_affiliation(first.get("name") or "", place)
                    if not country and affiliation.get("country"):
                        country = affiliation["country"]
                lab_id = writer.place(affiliation, journal["title"]) if affiliation.get("organization") else ""
                if lab_id and lab_id not in lab_ids:
                    lab_ids.append(lab_id)
                writer.author(name, (author.get("ORCID") or "").replace("https://orcid.org/", ""), lab_id, affiliation)
            doi = (item.get("DOI") or "").lower()
            pub_id = "doi:" + doi if doi else "title:" + node_id("pub", title)[-12:]
            pubs.append(
                Publication(
                    id=pub_id,
                    title=title,
                    authors=", ".join(names[:12]),
                    venue=journal["title"],
                    pub_type=PubType.ARTICLE,
                    published=published,
                    doi=doi or None,
                    url=article or (f"https://doi.org/{doi}" if doi else None),
                    sources=["crossref-journal"],
                    lab_ids=lab_ids[:30],
                    country=country,
                    confidence=0.9,
                    data={
                        "journal_rank": journal["rank"],
                        "journal_title": journal["title"],
                        "issn": issn,
                        "crossref_type": kind,
                    },
                )
            )
            slim.append(
                {
                    "title": title,
                    "authors": ", ".join(names[:12]),
                    "published": published.isoformat() if published else "",
                    "url": article or (f"https://doi.org/{doi}" if doi else ""),
                }
            )
        if len(pubs) >= 80:
            store.upsert_publications(pubs)
            pubs = []
        cursor = message.get("next-cursor") if items else ""
        pages += 1
        if not items:
            break
        time.sleep(0.35)
    if pubs:
        store.upsert_publications(pubs)
    homepage = _homepage(seen_urls)
    WORKS_DIR.mkdir(parents=True, exist_ok=True)
    slim.sort(key=lambda row: row.get("published") or "", reverse=True)
    (WORKS_DIR / f"{journal['rank']}.json").write_text(
        json.dumps(
            {
                "rank": journal["rank"],
                "title": journal["title"],
                "homepage": homepage,
                "issn": issn,
                "publisher": resolved["publisher"],
                "total": len(slim),
                "works": slim,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "issn": issn,
        "publisher": resolved["publisher"],
        "homepage": homepage,
        "works": len(slim),
    }


def harvest(ranks: list[int] | None = None) -> None:
    catalog = json.loads(JOURNALS_PATH.read_text(encoding="utf-8"))
    state = json.loads(STATE_PATH.read_text(encoding="utf-8")) if STATE_PATH.exists() else {"done": []}
    done = set(state.get("done") or [])
    store = Store()
    writer = CatalogWriter(store)
    journals = catalog["journals"]
    if ranks:
        journals = [row for row in journals if row["rank"] in set(ranks)]
    for journal in journals:
        if journal["rank"] in done and not ranks:
            continue
        print(f"journal {journal['rank']}/{catalog['count']} {journal['title']}", flush=True)
        try:
            result = harvest_journal(store, journal, writer)
        except Exception as exc:
            print(f"  FAILED {journal['rank']}: {exc}", flush=True)
            state.setdefault("failed", []).append({"rank": journal["rank"], "error": str(exc)})
            STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
            continue
        journal.update({key: result.get(key) for key in ("issn", "publisher", "homepage", "works") if result.get(key)})
        if result.get("ok"):
            done.add(journal["rank"])
            state["done"] = sorted(done)
        else:
            print(f"  skip {journal['rank']}: {result.get('reason')}", flush=True)
            state.setdefault("failed", []).append({"rank": journal["rank"], "error": result.get("reason")})
        STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATE_PATH.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        JOURNALS_PATH.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
        print(f"  saved {result}", flush=True)


if __name__ == "__main__":
    import sys

    chosen = [int(arg) for arg in sys.argv[1:]]
    harvest(chosen or None)
