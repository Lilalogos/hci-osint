"""Authors, institutions, and labs for the HCI journal papers already added.

Crossref supplies the affiliation. Existing people and organizations are
reused. New authors are marked as authors, not as lab heads. Papers keep
their titles.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
from pathlib import Path

import httpx
from rapidfuzz import fuzz

from hci_osint.geo import COUNTRY_EN
from hci_osint.store import Store
from hci_osint.types import Edge, EdgeType, Node, NodeType
from hci_osint.utils import clean_person_name, node_id, normalize_title

ROOT = Path(__file__).resolve().parents[2]
WORKS = ROOT / "docs" / "data" / "journal-works"
CACHE = ROOT / "data" / "hci_affil_cache.json"
STATE = ROOT / "data" / "hci_author_state.json"
UA = "hci-osint/1.0 (mailto:hci-osint@local.research)"
SOURCE = "hci-topic"

LAB_WORD = re.compile(
    r"\b(lab|laboratory|group|department|dept\.?|school|faculty|centre|center|"
    r"institute|division|unit|лаборатор|кафедр|факультет|институт)\b",
    re.IGNORECASE,
)
GROUP_WORD = re.compile(r"\b(lab|laboratory|group|лаборатор|группа)\b", re.IGNORECASE)
ORG_WORD = re.compile(
    r"university|université|universität|universidad|università|college|"
    r"institute of technology|polytechnic|école|\beth\b",
    re.IGNORECASE,
)
SKIP_AFF = re.compile(r"^(n/?a|none|null|unknown|independent|unafiliated)$", re.I)

COUNTRY_RU = {en.lower(): ru for ru, en in COUNTRY_EN.items()}
COUNTRY_RU.update(
    {
        "usa": "США",
        "u.s.a": "США",
        "u.s": "США",
        "united states of america": "США",
        "uk": "Великобритания",
        "u.k": "Великобритания",
        "england": "Великобритания",
        "scotland": "Великобритания",
        "wales": "Великобритания",
        "great britain": "Великобритания",
        "korea": "Республика Корея",
        "republic of korea": "Республика Корея",
        "south korea": "Республика Корея",
        "the netherlands": "Нидерланды",
        "holland": "Нидерланды",
        "prc": "Китай",
        "people's republic of china": "Китай",
        "czech republic": "Чехия",
        "uae": "ОАЭ",
        "russia": "Россия",
        "russian federation": "Россия",
    }
)
US_STATES = {
    "al", "ak", "az", "ar", "ca", "co", "ct", "de", "fl", "ga", "hi", "ia", "id",
    "il", "in", "ks", "ky", "la", "ma", "md", "me", "mi", "mn", "mo", "ms", "mt",
    "nc", "nd", "ne", "nh", "nj", "nm", "nv", "ny", "oh", "ok", "or", "pa", "ri",
    "sc", "sd", "tn", "tx", "ut", "va", "vt", "wa", "wi", "wv", "wy", "dc",
}


def _client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": UA, "Accept": "application/json"},
        timeout=40,
        follow_redirects=True,
    )


def _get(client: httpx.Client, url: str) -> dict:
    delay = 2.0
    for _ in range(5):
        response = client.get(url)
        if response.status_code in {400, 404}:
            return {}
        if response.status_code in {429, 500, 502, 503, 504}:
            time.sleep(delay)
            delay = min(delay * 2, 40)
            continue
        response.raise_for_status()
        return response.json()
    raise httpx.HTTPError("crossref unavailable")


def _people(message: dict) -> list[dict]:
    found = []
    for person in message.get("author") or []:
        if person.get("name"):
            name = clean_person_name(person["name"])
        else:
            name = clean_person_name(
                " ".join(part for part in (person.get("given"), person.get("family")) if part)
            )
        if len(name) < 5 or " " not in name:
            continue
        aff = ""
        for item in person.get("affiliation") or []:
            text = (item.get("name") or "").strip().strip(",")
            if text and not SKIP_AFF.match(text):
                aff = text
                break
        found.append({"name": name, "affiliation": aff})
    return found


def lookup_doi(client: httpx.Client, doi: str, cache: dict) -> list[dict]:
    key = doi.lower()
    if key in cache:
        return cache[key]
    payload = _get(client, f"https://api.crossref.org/works/{urllib.parse.quote(key)}")
    people = _people(payload.get("message") or {})
    cache[key] = people
    time.sleep(0.05)
    return people


def lookup_title(client: httpx.Client, title: str, cache: dict) -> list[dict]:
    key = "title:" + normalize_title(title)[:120]
    if key in cache:
        return cache[key]
    query = urllib.parse.quote(re.sub(r"[\"'`<>]", " ", title)[:180])
    payload = _get(
        client,
        "https://api.crossref.org/works?rows=5&select=DOI,title,author"
        f"&query.bibliographic={query}",
    )
    best_doi = ""
    best = []
    score = 0
    for item in (payload.get("message") or {}).get("items") or []:
        candidate = " ".join(item.get("title") or [])
        value = fuzz.token_sort_ratio(normalize_title(title), normalize_title(candidate))
        if value > score:
            best, score, best_doi = _people(item), value, item.get("DOI") or ""
    if score < 93:
        people = []
    elif best_doi:
        people = lookup_doi(client, best_doi, cache)
    else:
        people = best
    cache[key] = people
    time.sleep(0.05)
    return people


CITY_COUNTRY = {
    "aarhus": "Дания", "copenhagen": "Дания", "aalborg": "Дания", "odense": "Дания",
    "melbourne": "Австралия", "sydney": "Австралия", "brisbane": "Австралия",
    "burwood": "Австралия", "canberra": "Австралия", "adelaide": "Австралия",
    "perth": "Австралия", "clayton": "Австралия", "hobart": "Австралия",
    "konstanz": "Германия", "berlin": "Германия", "munich": "Германия",
    "münchen": "Германия", "hamburg": "Германия", "stuttgart": "Германия",
    "aachen": "Германия", "darmstadt": "Германия", "karlsruhe": "Германия",
    "saarbrücken": "Германия", "saarbrucken": "Германия", "bremen": "Германия",
    "dresden": "Германия", "heidelberg": "Германия", "bielefeld": "Германия",
    "london": "Великобритания", "oxford": "Великобритания", "manchester": "Великобритания",
    "edinburgh": "Великобритания", "glasgow": "Великобритания", "bristol": "Великобритания",
    "nottingham": "Великобритания", "leeds": "Великобритания", "bath": "Великобритания",
    "cambridge": "Великобритания", "southampton": "Великобритания",
    "paris": "Франция", "lyon": "Франция", "grenoble": "Франция", "toulouse": "Франция",
    "lille": "Франция", "nantes": "Франция", "rennes": "Франция",
    "tokyo": "Япония", "kyoto": "Япония", "osaka": "Япония", "tsukuba": "Япония",
    "seoul": "Республика Корея", "daejeon": "Республика Корея", "suwon": "Республика Корея",
    "beijing": "Китай", "shanghai": "Китай", "hangzhou": "Китай", "nanjing": "Китай",
    "shenzhen": "Китай", "guangzhou": "Китай", "hefei": "Китай", "wuhan": "Китай",
    "singapore": "Сингапур", "taipei": "Тайвань", "hsinchu": "Тайвань",
    "hong kong": "Гонконг (Китай)", "kowloon": "Гонконг (Китай)",
    "toronto": "Канада", "montreal": "Канада", "montréal": "Канада",
    "vancouver": "Канада", "ottawa": "Канада", "waterloo": "Канада",
    "fredericton": "Канада", "calgary": "Канада", "edmonton": "Канада",
    "quebec": "Канада", "québec": "Канада",
    "amsterdam": "Нидерланды", "delft": "Нидерланды", "eindhoven": "Нидерланды",
    "utrecht": "Нидерланды", "leiden": "Нидерланды", "twente": "Нидерланды",
    "enschede": "Нидерланды", "groningen": "Нидерланды",
    "stockholm": "Швеция", "gothenburg": "Швеция", "göteborg": "Швеция",
    "lund": "Швеция", "uppsala": "Швеция", "linköping": "Швеция", "linkoping": "Швеция",
    "helsinki": "Финляндия", "espoo": "Финляндия", "tampere": "Финляндия", "oulu": "Финляндия",
    "zurich": "Швейцария", "zürich": "Швейцария", "lausanne": "Швейцария",
    "geneva": "Швейцария", "bern": "Швейцария", "basel": "Швейцария",
    "vienna": "Австрия", "wien": "Австрия", "graz": "Австрия", "linz": "Австрия",
    "rome": "Италия", "roma": "Италия", "milan": "Италия", "milano": "Италия",
    "trento": "Италия", "pisa": "Италия", "turin": "Италия", "torino": "Италия",
    "madrid": "Испания", "barcelona": "Испания", "valencia": "Испания",
    "lisbon": "Португалия", "lisboa": "Португалия", "porto": "Португалия",
    "brussels": "Бельгия", "bruxelles": "Бельгия", "leuven": "Бельгия", "ghent": "Бельгия",
    "oslo": "Норвегия", "trondheim": "Норвегия", "bergen": "Норвегия",
    "dublin": "Ирландия", "cork": "Ирландия",
    "warsaw": "Польша", "krakow": "Польша", "kraków": "Польша", "wrocław": "Польша",
    "prague": "Чехия", "praha": "Чехия", "brno": "Чехия",
    "budapest": "Венгрия", "athens": "Греция", "thessaloniki": "Греция",
    "istanbul": "Турция", "ankara": "Турция",
    "tel aviv": "Израиль", "haifa": "Израиль", "jerusalem": "Израиль",
    "bangalore": "Индия", "bengaluru": "Индия", "mumbai": "Индия",
    "delhi": "Индия", "hyderabad": "Индия", "chennai": "Индия",
    "são paulo": "Бразилия", "sao paulo": "Бразилия", "rio de janeiro": "Бразилия",
    "campinas": "Бразилия",
    "moscow": "Россия", "saint petersburg": "Россия",
    "atlanta": "США", "stanford": "США", "pittsburgh": "США", "seattle": "США",
    "boston": "США", "chicago": "США", "berkeley": "США", "palo alto": "США",
    "new york": "США", "austin": "США", "ann arbor": "США", "boulder": "США",
    "ithaca": "США", "philadelphia": "США", "san diego": "США",
    "los angeles": "США", "san francisco": "США", "college park": "США",
    "urbana": "США", "champaign": "США", "madison": "США", "minneapolis": "США",
    "houston": "США", "dallas": "США", "denver": "США", "portland": "США",
    "blacksburg": "США", "clemson": "США", "evanston": "США", "baltimore": "США",
    "irvine": "США", "davis": "США", "santa cruz": "США", "santa barbara": "США",
    "cambridge, ma": "США",
}

NAME_COUNTRY = [
    (r"hong kong", "Гонконг (Китай)"),
    (r"new brunswick|university of toronto|university of waterloo|mcgill|university of british columbia|université de montréal", "Канада"),
    (r"university of melbourne|university of sydney|university of queensland|monash|deakin university|australian national", "Австралия"),
    (r"copenhagen|aarhus|aalborg", "Дания"),
    (r"konstanz|technische universität|ludwig-maximilians|rwth", "Германия"),
    (r"university of california|university of michigan|university of maryland|georgia institute|carnegie mellon|massachusetts institute|stanford|new york university|\bmit\b", "США"),
    (r"tsinghua|peking university|fudan|zhejiang university|shanghai jiao", "Китай"),
    (r"university of tokyo|kyoto university|osaka university", "Япония"),
    (r"kaist|seoul national", "Республика Корея"),
    (r"eth zurich|eth zürich|epfl|university of zurich", "Швейцария"),
    (r"tu delft|university of amsterdam|eindhoven", "Нидерланды"),
    (r"kth royal|stockholm university|chalmers|uppsala", "Швеция"),
    (r"aalto university|university of helsinki", "Финляндия"),
    (r"inria|sorbonne|université paris|cnrs", "Франция"),
    (r"university of oxford|university college london|\bucl\b|imperial college|university of cambridge", "Великобритания"),
    (r"national university of singapore|nanyang technological", "Сингапур"),
    (r"politecnico di milano|university of trento", "Италия"),
    (r"universitat politècnica|universidad", "Испания"),
]


def _guess_country(org: str, city: str, raw: str) -> str:
    blob = f"{org} {city} {raw}".lower()
    if city.lower() in CITY_COUNTRY:
        return CITY_COUNTRY[city.lower()]
    for pattern, country in NAME_COUNTRY:
        if re.search(pattern, blob, re.I):
            return country
    return ""


_COUNTRY_TAIL = re.compile(
    r"(?:,|\s)\s*(USA|U\.S\.A\.?|United States(?: of America)?|United Kingdom|"
    r"Republic of Korea|South Korea|P\.?\s*R\.?\s*China|China|Japan|Germany|France|"
    r"Canada|Australia|The Netherlands|Netherlands|Sweden|Denmark|Finland|Switzerland|"
    r"Italy|Spain|Austria|India|Singapore|Taiwan|Hong Kong|Ireland|Norway|Belgium|"
    r"Poland|Israel|Portugal|Brazil|Russia|New Zealand)\.?\s*$",
    re.IGNORECASE,
)
_US_STATE_TAILS = (
    "new york", "new jersey", "new mexico", "new hampshire", "north carolina",
    "north dakota", "south carolina", "south dakota", "west virginia",
    "rhode island", "district of columbia",
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "ohio", "oklahoma", "oregon",
    "pennsylvania", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "wisconsin", "wyoming",
)
_UNIT_WORDS = {
    "department", "school", "faculty", "centre", "center", "division", "group",
    "laboratory", "lab",
}


def _university_name(text: str) -> str:
    of_name = re.search(
        r"\b(University\s+of\s+[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){0,2})\b",
        text,
    )
    if of_name:
        return of_name.group(1)
    hits = list(
        re.finditer(
            r"\b(?:University|Université|Universität|Universidad|College|Institute of Technology)\b",
            text,
            re.IGNORECASE,
        )
    )
    if not hits:
        return ""
    hit = hits[-1]
    kept: list[str] = []
    for word in reversed(text[: hit.start()].split()):
        if word.lower() in _UNIT_WORDS:
            break
        if not (word[:1].isupper() or word.lower() in {"of", "de", "di", "the"}):
            break
        kept.insert(0, word)
        if word.lower() == "the" or len(kept) >= 4:
            break
    tokens = kept + [hit.group()]
    generic = {
        "engineering", "science", "systems", "technology", "design", "research",
        "studies", "aerospace", "mechanical", "electrical", "computer",
    }
    while len(tokens) > 2 and tokens[0].lower() in generic:
        tokens.pop(0)
    return " ".join(tokens).strip()


def _place_key(value: str) -> str:
    """Fold punctuation so 'California-Irvine' and 'California Irvine' are one place."""
    text = (value or "").lower()
    text = text.translate(str.maketrans({
        "à": "a", "á": "a", "â": "a", "ä": "a", "å": "a",
        "è": "e", "é": "e", "ê": "e", "ë": "e",
        "ì": "i", "í": "i", "î": "i", "ï": "i",
        "ò": "o", "ó": "o", "ô": "o", "ö": "o", "ø": "o",
        "ù": "u", "ú": "u", "û": "u", "ü": "u",
        "ñ": "n", "ç": "c", "š": "s", "ž": "z", "č": "c",
    }))
    text = text.replace("&amp;", " and ").replace("&", " and ")
    text = re.sub(r"[''`’]", "", text)
    text = re.sub(r"[-–—/·•]", " ", text)
    text = re.sub(r"[^a-z0-9\u0400-\u04ff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _prepare(raw: str) -> str:
    text = re.sub(
        r"\b(Institute|University|College|School|Department|Faculty|Laboratory|Centre|Center|Academy)of\b",
        r"\1 of",
        raw.strip(),
    )
    text = re.sub(r"\s{2,}", ", ", text)
    text = re.sub(r"\b\d{4,6}\b", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,")
    tail = _COUNTRY_TAIL.search(text)
    if tail:
        text = text[: tail.start()].rstrip(" ,") + ", " + tail.group(1)
    return text


def _split_unit(text: str) -> tuple[str, str]:
    unit = re.search(
        r"\b(Department|School|Faculty|Centre|Center|Division|Group|Laboratory)\b",
        text,
        re.IGNORECASE,
    )
    if unit and unit.start() > 0 and ORG_WORD.search(text[: unit.start()]):
        return text[: unit.start()].strip(" ,"), text[unit.start() :].strip()
    lower = text.lower()
    at = max(lower.rfind(" lab"), lower.rfind(" laboratory"))
    if at <= 0 or not ORG_WORD.search(text[:at]):
        return text, ""
    words = text[:at].split()
    extra: list[str] = []
    while words and len(extra) < 4 and words[-1][:1].isupper() and not ORG_WORD.search(words[-1]):
        extra.insert(0, words.pop())
    org = " ".join(words).strip(" ,")
    if len(org) < 3:
        return text, ""
    return org, (" ".join(extra) + text[at:]).strip()


def parse_affiliation(raw: str) -> dict | None:
    parts = [part.strip(" .;") for part in _prepare(raw).split(",") if part.strip(" .;")]
    if not parts:
        return None
    country = ""
    saw_us_state = False
    while parts:
        token = parts[-1].lower().strip(".")
        if token in COUNTRY_RU:
            country = COUNTRY_RU[token]
            parts.pop()
            continue
        if token in US_STATES:
            saw_us_state = True
            parts.pop()
            continue
        bits = parts[-1].rsplit(None, 1)
        if (
            len(bits) == 2
            and bits[1].lower().strip(".") in US_STATES
            and not ORG_WORD.search(parts[-1])
        ):
            saw_us_state = True
            parts[-1] = bits[0]
            continue
        state_tail = next((name for name in _US_STATE_TAILS if token.endswith(name) and token != name), "")
        if token in _US_STATE_TAILS or (state_tail and not ORG_WORD.search(parts[-1])):
            saw_us_state = True
            if state_tail and token != state_tail:
                parts[-1] = parts[-1][: len(parts[-1]) - len(state_tail)].strip()
                continue
            parts.pop()
            continue
        break
    if saw_us_state:
        country = "США"
    city = ""
    if len(parts) >= 2 and not LAB_WORD.search(parts[-1]) and len(parts[-1]) <= 40:
        if not re.search(r"university|université|universität|institute|polytechnic", parts[-1], re.I):
            city = parts.pop()
    if not parts:
        return None
    universities = [part for part in parts if ORG_WORD.search(part)]
    org = universities[0] if universities else parts[-1]
    if len(org) < 3 or "@" in org or SKIP_AFF.match(org):
        return None
    head, glued = _split_unit(org)
    if glued:
        org = head
    found = _university_name(org)
    if found and found != org and org.find(found) >= 0:
        if not glued:
            glued = org[: org.find(found)].strip(" ,")
        org = found
    units = [part for part in parts if part != org and LAB_WORD.search(part)]
    if glued and LAB_WORD.search(glued):
        units = [glued, *units]
    lab = units[0] if units else org
    lab = re.sub(r"\s{2,}", " ", lab).strip(" ,")
    org = re.sub(r"\s{2,}", " ", org).strip(" ,")
    if not country:
        country = _guess_country(org, city, raw)
    level = (
        "Лаборатория / группа"
        if GROUP_WORD.search(lab)
        else "Центр / институт / подразделение"
    )
    return {
        "org": org,
        "lab": lab,
        "city": city,
        "country": country,
        "level": level,
    }


class Index:
    def __init__(self, store: Store) -> None:
        self.store = store
        self.orgs: dict[str, str] = {}
        self.org_by_norm: dict[str, str] = {}
        self.people: set[str] = set()
        self.labs: set[str] = set()
        with store.connect() as conn:
            for row in conn.execute("SELECT id, label, data FROM nodes WHERE type='Organization'"):
                self.orgs[normalize_title(row["label"])] = row["id"]
                self.org_by_norm.setdefault(_place_key(row["label"]), row["id"])
                data = json.loads(row["data"] or "{}")
                if data.get("full_name"):
                    self.orgs[normalize_title(data["full_name"])] = row["id"]
                    self.org_by_norm.setdefault(_place_key(data["full_name"]), row["id"])
            for row in conn.execute("SELECT id FROM nodes WHERE type='Individual'"):
                self.people.add(row["id"])
            lab_labels = {
                row["id"]: row["label"]
                for row in conn.execute("SELECT id, label FROM nodes WHERE type='Lab'")
            }
            self.labs.update(lab_labels)
            self.labs_by_org: dict[tuple[str, str], str] = {}
            for row in conn.execute("SELECT source, target FROM edges WHERE type='PART_OF'"):
                label = lab_labels.get(row["source"])
                if label:
                    self.labs_by_org.setdefault((row["target"], _place_key(label)), row["source"])
        self._aff_cache: dict[str, str] = {}

    def org_id(self, name: str) -> str:
        key = normalize_title(name)
        if key in self._aff_cache:
            return self._aff_cache[key]
        folded = self.org_by_norm.get(_place_key(name))
        if folded:
            self._aff_cache[key] = folded
            return folded
        if key in self.orgs:
            self._aff_cache[key] = self.orgs[key]
            return self.orgs[key]
        best_id = ""
        best = 0
        if len(key) >= 10:
            for label, oid in self.orgs.items():
                if abs(len(label) - len(key)) > 24:
                    continue
                score = fuzz.token_sort_ratio(key, label)
                if score > best:
                    best, best_id = score, oid
        if best >= 94 and best_id:
            self._aff_cache[key] = best_id
            return best_id
        oid = node_id("org", name)
        self.orgs[key] = oid
        self.org_by_norm.setdefault(_place_key(name), oid)
        self._aff_cache[key] = oid
        return oid

    def lab_for(self, org: str, label: str) -> str:
        key = _place_key(label)
        found = self.labs_by_org.get((org, key))
        if found:
            return found
        if key.endswith(" sigchi"):
            found = self.labs_by_org.get((org, key[: -len(" sigchi")].strip()))
            if found:
                return found
        return ""


def _insert_node(conn, node: Node) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO nodes(id, type, label, data) VALUES(?,?,?,?)",
        (node.id, node.type.value, node.label, json.dumps(node.data, ensure_ascii=False)),
    )


def _edge(conn, source: str, target: str, kind: EdgeType) -> None:
    edge = Edge(
        id=node_id("edge", source, kind.value, target),
        source=source,
        target=target,
        type=kind,
        label=kind.value,
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO edges(id, source, target, type, label, data)
        VALUES(?,?,?,?,?,?)
        """,
        (
            edge.id,
            edge.source,
            edge.target,
            edge.type.value,
            edge.label,
            "{}",
        ),
    )


def _attach_lab(conn, person_id: str, lab_id: str) -> None:
    row = conn.execute("SELECT data FROM nodes WHERE id=?", (person_id,)).fetchone()
    if not row:
        return
    data = json.loads(row["data"] or "{}")
    labs = list(data.get("labs") or [])
    if lab_id not in labs:
        labs.append(lab_id)
        data["labs"] = labs
        conn.execute(
            "UPDATE nodes SET data=? WHERE id=?",
            (json.dumps(data, ensure_ascii=False), person_id),
        )
    _edge(conn, person_id, lab_id, EdgeType.LEADS)


def place(conn, index: Index, person_name: str, aff: dict | None) -> str:
    person = node_id("person", person_name)
    lab_id = ""
    if aff:
        org = index.org_id(aff["org"])
        if org == node_id("org", aff["org"]):
            _insert_node(
                conn,
                Node(
                    id=org,
                    type=NodeType.ORGANIZATION,
                    label=aff["org"].split(",")[0].strip(),
                    data={
                        "full_name": aff["org"],
                        "country": aff["country"],
                        "city": aff["city"],
                        "source": SOURCE,
                        "flowsint_type": "Organization",
                    },
                ),
            )
        lab_id = index.lab_for(org, aff["lab"]) or node_id("lab", aff["lab"], aff["org"])
        if lab_id not in index.labs:
            _insert_node(
                conn,
                Node(
                    id=lab_id,
                    type=NodeType.LAB,
                    label=aff["lab"],
                    data={
                        "organization": aff["org"],
                        "country": aff["country"],
                        "city": aff["city"],
                        "level": aff["level"],
                        "topic": "Human-computer interaction",
                        "source": SOURCE,
                        "flowsint_type": "Organization",
                    },
                ),
            )
            index.labs.add(lab_id)
            index.labs_by_org[(org, _place_key(aff["lab"]))] = lab_id
            _edge(conn, lab_id, org, EdgeType.PART_OF)
    if person not in index.people:
        _insert_node(
            conn,
            Node(
                id=person,
                type=NodeType.INDIVIDUAL,
                label=person_name,
                data={
                    "full_name": person_name,
                    "role": "автор",
                    "source": SOURCE,
                    "organization": aff["org"] if aff else "",
                    "country": aff["country"] if aff else "",
                    "labs": [lab_id] if lab_id else [],
                    "flowsint_type": "Individual",
                },
            ),
        )
        index.people.add(person)
        if lab_id:
            _edge(conn, person, lab_id, EdgeType.LEADS)
    elif lab_id:
        _attach_lab(conn, person, lab_id)
    return lab_id


def _bind_publication(conn, pub_id: str, names: list[str], lab_ids: list[str]) -> None:
    row = conn.execute(
        "SELECT authors, lab_ids FROM publications WHERE id=?", (pub_id,)
    ).fetchone()
    if not row:
        return
    authors = row["authors"] or ""
    if not authors and names:
        authors = ", ".join(names[:12])
    old = set(json.loads(row["lab_ids"] or "[]"))
    merged = sorted(old | set(lab_ids))
    conn.execute(
        "UPDATE publications SET authors=?, lab_ids=? WHERE id=?",
        (authors, json.dumps(merged), pub_id),
    )


def _works_index() -> dict[str, list[tuple[Path, int]]]:
    index: dict[str, list[tuple[Path, int]]] = {}
    if not WORKS.exists():
        return index
    for path in WORKS.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        for i, work in enumerate(payload.get("works") or []):
            doi = (work.get("doi") or "").lower()
            if doi:
                index.setdefault("doi:" + doi, []).append((path, i))
            if work.get("url"):
                index.setdefault("url:" + work["url"], []).append((path, i))
    return index


def _fill_work_authors(index: dict, pub: dict, names: list[str]) -> None:
    if not names:
        return
    keys = []
    if pub["doi"]:
        keys.append("doi:" + pub["doi"].lower())
    if pub["url"]:
        keys.append("url:" + pub["url"])
    text = ", ".join(names[:12])
    seen = set()
    for key in keys:
        for path, pos in index.get(key) or []:
            mark = (str(path), pos)
            if mark in seen:
                continue
            seen.add(mark)
            payload = json.loads(path.read_text(encoding="utf-8"))
            work = payload["works"][pos]
            if not work.get("authors"):
                work["authors"] = text
                path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def harvest(store: Store | None = None) -> dict:
    store = store or Store()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    done = set(json.loads(STATE.read_text()).get("done") or []) if STATE.exists() else set()
    index = Index(store)
    works = _works_index()
    summary = {"papers": 0, "authors": 0, "labs": 0}
    with store.connect() as conn:
        pubs = [
            dict(row)
            for row in conn.execute(
                """
                SELECT id, title, doi, url, authors
                FROM publications
                WHERE sources LIKE '%hci-topic%'
                """
            )
        ]
    print(f"papers {len(pubs)} done {len(done)}", flush=True)
    with _client() as client:
        for i, pub in enumerate(pubs, 1):
            if pub["id"] in done:
                continue
            doi = (pub["doi"] or "")
            if not doi and str(pub["id"]).startswith("doi:"):
                doi = pub["id"][4:]
            try:
                if doi:
                    people = lookup_doi(client, doi, cache)
                elif pub["title"]:
                    people = lookup_title(client, pub["title"], cache)
                else:
                    people = []
            except httpx.HTTPError as exc:
                print(f"retry later {pub['id']}: {exc}", flush=True)
                continue
            names = []
            lab_ids = []
            with store.connect() as conn:
                for person in people:
                    aff = parse_affiliation(person["affiliation"]) if person["affiliation"] else None
                    lab_id = place(conn, index, person["name"], aff)
                    names.append(person["name"])
                    if lab_id:
                        lab_ids.append(lab_id)
                if names or lab_ids:
                    _bind_publication(conn, pub["id"], names, lab_ids)
            if names:
                _fill_work_authors(works, {**pub, "doi": doi}, names)
            summary["papers"] += 1
            summary["authors"] += len(names)
            summary["labs"] += len(set(lab_ids))
            done.add(pub["id"])
            if i % 25 == 0:
                CACHE.write_text(json.dumps(cache), encoding="utf-8")
                STATE.write_text(json.dumps({"done": sorted(done)}), encoding="utf-8")
                print(
                    f"  {i}/{len(pubs)} authors {summary['authors']} labs {summary['labs']}",
                    flush=True,
                )
    CACHE.write_text(json.dumps(cache), encoding="utf-8")
    STATE.write_text(json.dumps({"done": sorted(done)}), encoding="utf-8")
    return summary


if __name__ == "__main__":
    print(harvest(), flush=True)
