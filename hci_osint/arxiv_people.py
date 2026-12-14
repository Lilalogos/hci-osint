"""Authors, labs, centers, and institutions of the cs.HC arXiv list, matched to the graph.

OpenAlex answers for the arXiv DOIs (10.48550/arXiv.<id>) with authorships:
the author, the institutions, and the affiliation line as printed in the
paper. The answers are cached in data/, so the export matches them against
the current graph without the network.
"""

from __future__ import annotations

import html
import json
import re
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "arxiv_affil_cache.json"
OPENALEX = "https://api.openalex.org/works"
UA = "hci-osint/1.0 (mailto:hci-osint@local.research)"
BATCH = 50

ORG_LEVEL = "Организация"
LAB_LEVEL = "Лаборатория / группа"
CENTER_LEVEL = "Центр / институт / подразделение"

ISO_RU = {
    "US": "США", "GB": "Великобритания", "CA": "Канада", "AU": "Австралия", "NZ": "Новая Зеландия",
    "DE": "Германия", "FR": "Франция", "NL": "Нидерланды", "BE": "Бельгия", "LU": "Люксембург",
    "CH": "Швейцария", "AT": "Австрия", "IT": "Италия", "ES": "Испания", "PT": "Португалия",
    "IE": "Ирландия", "DK": "Дания", "SE": "Швеция", "NO": "Норвегия", "FI": "Финляндия",
    "IS": "Исландия", "PL": "Польша", "CZ": "Чехия", "SK": "Словакия", "HU": "Венгрия",
    "RO": "Румыния", "BG": "Болгария", "GR": "Греция", "CY": "Кипр", "MT": "Мальта",
    "SI": "Словения", "HR": "Хорватия", "RS": "Сербия", "EE": "Эстония", "LV": "Латвия",
    "LT": "Литва", "UA": "Украина", "RU": "Россия", "BY": "Беларусь", "TR": "Турция",
    "IL": "Израиль", "AE": "ОАЭ", "SA": "Саудовская Аравия", "QA": "Катар", "IR": "Иран",
    "EG": "Египет", "MA": "Марокко", "TN": "Тунис", "NG": "Нигерия", "KE": "Кения",
    "ZA": "ЮАР", "GH": "Гана", "ET": "Эфиопия", "CN": "Китай", "HK": "Гонконг (Китай)",
    "MO": "Макао (Китай)", "TW": "Тайвань", "JP": "Япония", "KR": "Республика Корея",
    "SG": "Сингапур", "MY": "Малайзия", "TH": "Таиланд", "VN": "Вьетнам", "ID": "Индонезия",
    "PH": "Филиппины", "IN": "Индия", "PK": "Пакистан", "BD": "Бангладеш", "LK": "Шри-Ланка",
    "NP": "Непал", "KZ": "Казахстан", "BR": "Бразилия", "AR": "Аргентина", "CL": "Чили",
    "CO": "Колумбия", "MX": "Мексика", "PE": "Перу", "EC": "Эквадор", "UY": "Уругвай",
}


def load_cache(path: Path = CACHE) -> dict:
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _compact(authorship: dict) -> dict:
    author = authorship.get("author") or {}
    return {
        "n": author.get("display_name") or authorship.get("raw_author_name") or "",
        "a": (author.get("id") or "").rsplit("/", 1)[-1],
        "i": [
            [inst.get("display_name") or "", inst.get("country_code") or "", inst.get("type") or ""]
            for inst in authorship.get("institutions") or []
            if inst.get("display_name")
        ],
        "r": [text for text in authorship.get("raw_affiliation_strings") or [] if text],
    }


def fetch_affiliations(paper_ids: list[str], path: Path = CACHE, progress=print) -> dict:
    """Fill the cache for every paper id not in it yet. Papers OpenAlex lacks get []."""
    import httpx

    cache = load_cache(path)
    todo = [pid for pid in dict.fromkeys(paper_ids) if pid and pid not in cache]
    progress(f"arXiv papers {len(paper_ids)}, cached {len(paper_ids) - len(todo)}, to fetch {len(todo)}")
    with httpx.Client(headers={"User-Agent": UA}, timeout=60, follow_redirects=True) as client:
        for start in range(0, len(todo), BATCH):
            chunk = todo[start : start + BATCH]
            dois = "|".join(f"10.48550/arxiv.{pid}" for pid in chunk)
            params = {
                "filter": f"doi:{dois}",
                "per_page": str(BATCH),
                "select": "doi,authorships",
                "mailto": "hci-osint@local.research",
            }
            payload = None
            delay = 2.0
            for _ in range(6):
                response = client.get(OPENALEX, params=params)
                if response.status_code in {429, 500, 502, 503, 504}:
                    time.sleep(delay)
                    delay = min(delay * 2, 60)
                    continue
                response.raise_for_status()
                payload = response.json()
                break
            if payload is None:
                progress(f"  stopped at {start}: OpenAlex keeps refusing")
                break
            found = {}
            for work in payload.get("results") or []:
                doi = (work.get("doi") or "").lower()
                pid = doi.split("arxiv.", 1)[-1] if "arxiv." in doi else ""
                if pid:
                    found[pid] = [_compact(item) for item in work.get("authorships") or []]
            for pid in chunk:
                cache[pid] = found.get(pid, [])
            if (start // BATCH) % 10 == 9 or start + BATCH >= len(todo):
                path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
                progress(f"  {min(start + BATCH, len(todo))}/{len(todo)}")
            time.sleep(0.15)
    path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return cache


_ORG_STOP = {"the", "of", "at", "and", "in", "for", "de", "di", "du", "la", "le", "und", "der"}


def _fold(text: str) -> str:
    raw = unicodedata.normalize("NFKD", html.unescape(text or ""))
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return raw.lower().replace("ё", "е")


def name_key(name: str) -> str:
    """First and last word of a name, initials dropped, in either order."""
    text = re.sub(r"[^\w\s]", " ", _fold(name).replace("-", " "))
    tokens = [token for token in text.split() if len(token) > 1 and not token.isdigit()]
    if len(tokens) < 2:
        return ""
    return " ".join(sorted((tokens[0], tokens[-1])))


def org_key(name: str) -> str:
    text = re.sub(r"[^\w\s]", " ", _fold(name).replace("&", " and ").replace("-", " "))
    return " ".join(token for token in text.split() if token not in _ORG_STOP)


ALIASES = {
    org_key(full): short
    for full, short in {
        "Centre National de la Recherche Scientifique": "cnrs",
        "Institut national de recherche en sciences et technologies du numérique": "inria",
        "German Research Centre for Artificial Intelligence": "dfki",
        "Massachusetts Institute of Technology": "mit",
        "Korea Advanced Institute of Science and Technology": "kaist",
        "École Polytechnique Fédérale de Lausanne": "epfl",
        "University College London": "ucl",
        "Carnegie Mellon University": "cmu",
        "Delft University of Technology": "tu delft",
        "Technical University of Munich": "tum",
        "KTH Royal Institute of Technology": "kth",
        "Hong Kong University of Science and Technology": "hkust",
        "National University of Singapore": "nus",
        "Nanyang Technological University": "ntu",
    }.items()
}
_COUNTRY_PAREN = re.compile(r"\s*\(([^)]*)\)\s*$")
_GENERIC_UNIT = re.compile(r"^(department|dept|school|faculty|college|division|institute|center|centre)\b")


def clean_institution(name: str) -> str:
    """OpenAlex writes companies as «Microsoft (United States)»; the country is not part of the name."""
    from hci_osint.geo import COUNTRY_EN

    text = html.unescape(name or "").strip()
    match = _COUNTRY_PAREN.search(text)
    if match and match.group(1).strip().lower() in {en.lower() for en in COUNTRY_EN.values()} | {"united states"}:
        text = text[: match.start()].strip()
    return text


def _name_variants(label: str) -> list[str]:
    """A graph label and its plain heads: before a comma, before a bracket, each «/» part."""
    text = html.unescape(label or "").strip()
    out = [text]
    head = re.split(r"\s*[,;(—–]\s*", text, maxsplit=1)[0].strip()
    if head and head != text:
        out.append(head)
    if " / " in head:
        out.extend(part.strip() for part in head.split(" / ") if part.strip())
    return out


class GraphIndex:
    """People, organizations, and labs of the graph, keyed for matching."""

    def __init__(self, nodes: list[dict]):
        from collections import defaultdict

        self.people_oa: dict[str, str] = {}
        self.people_name: dict[str, str] = {}
        self.orgs: dict[str, str] = {}
        lab_rows: list[tuple[str, str, str]] = []
        for node in nodes:
            data = node.get("data") or {}
            kind = node.get("type")
            if kind == "Individual":
                oa = str(data.get("openalex_id") or "").rsplit("/", 1)[-1]
                if oa:
                    self.people_oa[oa] = node["id"]
                for name in (node.get("label"), data.get("full_name")):
                    key = name_key(name or "")
                    if key:
                        self.people_name.setdefault(key, node["id"])
            elif kind == "Organization":
                for name in (node.get("label"), data.get("full_name")):
                    for variant in _name_variants(name or ""):
                        key = org_key(variant)
                        if key:
                            self.orgs.setdefault(key, node["id"])
            elif kind == "Lab":
                lab_rows.append((node["id"], data.get("organization") or "", node.get("label") or ""))
        self._org_choices = list(self.orgs)
        self._org_memo: dict[str, str] = {}
        self.labs: dict[tuple[str, str], str] = {}
        self.labs_in_org: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self.labs_by_name: dict[str, set[str]] = defaultdict(set)
        for lab_id, org_name, label in lab_rows:
            home = self._canon(org_name)
            key = org_key(label)
            if not key:
                continue
            self.labs.setdefault((home, key), lab_id)
            self.labs_in_org[home].append((key, lab_id))
            self.labs_by_name[key].add(lab_id)

    def org(self, name: str) -> str:
        key = org_key(clean_institution(name))
        if not key:
            return ""
        if key in self._org_memo:
            return self._org_memo[key]
        found = self.orgs.get(key, "") or self.orgs.get(ALIASES.get(key, ""), "")
        if not found and " at " not in f" {_fold(name)} ":
            words = key.split()
            for cut in (1, 2):
                shorter = " ".join(words[:-cut])
                if len(words) - cut >= 2 and shorter in self.orgs:
                    found = self.orgs[shorter]
                    break
        if not found and len(key) >= 8 and self._org_choices:
            from rapidfuzz import fuzz, process

            best = process.extractOne(key, self._org_choices, scorer=fuzz.token_sort_ratio, score_cutoff=93)
            if best:
                found = self.orgs[best[0]]
        self._org_memo[key] = found
        return found

    def institution(self, name: str) -> str:
        """An institution is on the graph as an organization or as a lab of the same name."""
        found = self.org(name)
        if found:
            return found
        ids = self.labs_by_name.get(org_key(name))
        return next(iter(ids)) if ids and len(ids) == 1 else ""

    def _canon(self, org_name: str) -> str:
        variants = _name_variants(org_name)
        for variant in variants[1:] + variants[:1]:
            found = self.org(variant)
            if found:
                return found
        return "k:" + org_key(variants[-1] if len(variants) > 1 else org_name)

    def lab(self, org_name: str, label: str) -> str:
        key = org_key(label)
        if not key:
            return ""
        home = self._canon(org_name)
        found = self.labs.get((home, key))
        if found:
            return found
        if len(key) >= 6 and self.labs_in_org.get(home):
            from rapidfuzz import fuzz

            best, best_id = 0.0, ""
            for other, lab_id in self.labs_in_org[home]:
                score = fuzz.token_sort_ratio(key, other)
                if score > best:
                    best, best_id = score, lab_id
            if best >= 90:
                return best_id
        if len(key.split()) >= 3 and not _GENERIC_UNIT.match(key):
            ids = self.labs_by_name.get(key)
            if ids and len(ids) == 1:
                return next(iter(ids))
            if key in self.orgs:
                return self.orgs[key]
        return ""


def _pick_institution(org: str, institutions: list) -> list | None:
    if not institutions:
        return None
    if len(institutions) == 1:
        return institutions[0]
    from rapidfuzz import fuzz

    return max(institutions, key=lambda inst: fuzz.token_set_ratio(org_key(org), org_key(inst[0])))


def _trim_fragment(text: str) -> str:
    """Drop the stray bracket or conjunction a split affiliation line leaves at either end."""
    text = (text or "").strip(" ,;.-&")
    text = re.sub(r"^[)\]}]\s*|^(?:and|&)\s+", "", text, flags=re.I)
    text = re.sub(r"\s+(?:at|of|and|in)(?:\s+the)?$|\s+the$|\s*[(\[{]$", "", text, flags=re.I)
    if text.count("(") > text.count(")"):
        text = text[: text.rfind("(")].strip()
    return text.strip(" ,;.-&")


def _units(ship: dict) -> list[tuple[str, str, str, str, str]]:
    """(kind, label, organization, country, level) for one authorship."""
    from hci_osint.enrichers.journal_authors import parse_affiliation

    from rapidfuzz import fuzz

    out: list[tuple[str, str, str, str, str]] = []
    institutions = [[clean_institution(name), code, kind] for name, code, kind in ship.get("i") or []]
    for name, code, _kind in institutions:
        out.append(("org", name, name, ISO_RU.get(code, code), ORG_LEVEL))
    for raw in ship.get("r") or []:
        aff = parse_affiliation(raw)
        if not aff:
            continue
        lab = _trim_fragment(aff["lab"])
        org = _trim_fragment(aff["org"])
        inst = _pick_institution(org, institutions)
        home = inst[0] if inst else org
        lab_key = org_key(lab)
        echo = any(
            key and (key in lab_key or fuzz.token_set_ratio(lab_key, key) >= 90)
            for key in (org_key(org), org_key(home))
        )
        if not lab or echo or len(lab) > 90 or len(lab_key.split()) < 2:
            if not institutions and org:
                out.append(("org", org, org, aff["country"], ORG_LEVEL))
            continue
        country = (ISO_RU.get(inst[1], inst[1]) if inst and inst[1] else "") or aff["country"]
        out.append(("lab", lab, home, country, aff["level"]))
    seen: set[tuple[str, str, str]] = set()
    unique = []
    for unit in out:
        mark = (unit[0], org_key(unit[1]), org_key(unit[2]))
        if mark in seen:
            continue
        seen.add(mark)
        unique.append(unit)
    return unique


def _align(names: list[str], ships: list[dict]) -> list[dict | None]:
    by_key: dict[str, dict] = {}
    for ship in ships:
        by_key.setdefault(name_key(ship.get("n") or ""), ship)
    same_length = len(names) == len(ships)
    out: list[dict | None] = []
    for i, name in enumerate(names):
        ship = by_key.get(name_key(name))
        if ship is None and same_length:
            ship = ships[i]
        out.append(ship)
    return out


def build_coverage(papers: list[dict], cache: dict, graph_nodes: list[dict]) -> dict:
    """Every author and affiliation unit of the arXiv list, with its graph node or ""."""
    graph = GraphIndex(graph_nodes)
    units: list[dict] = []
    unit_ix: dict[str, int] = {}
    unit_papers: list[set[str]] = []
    unit_people: list[set[int]] = []
    people: list[dict] = []
    by_author: dict[str, int] = {}
    by_name: dict[str, int] = {}
    rows: list[list] = []
    with_affiliation = 0
    for paper in papers:
        paper_id = str(paper.get("id") or "")
        names = paper.get("authors") or []
        if isinstance(names, str):
            names = [part.strip() for part in names.split(",") if part.strip()]
        ships = cache.get(paper_id) or []
        if any(ship.get("i") or ship.get("r") for ship in ships):
            with_affiliation += 1
        person_ids: list[int] = []
        unit_ids: list[int] = []
        for name, ship in zip(names, _align(names, ships)):
            author = (ship or {}).get("a") or ""
            key = name_key(name) or _fold(name).strip()
            index = by_author.get(author) if author else by_name.get(key)
            if index is None:
                node = (graph.people_oa.get(author, "") if author else "") or graph.people_name.get(name_key(name), "")
                index = len(people)
                people.append({"n": name, "g": node, "u": [], "p": 0})
                if author:
                    by_author[author] = index
                by_name.setdefault(key, index)
            person = people[index]
            person["p"] += 1
            for kind, label, org, country, level in _units(ship) if ship else []:
                unit_key = f"{kind}|{org_key(org)}|{org_key(label) if kind == 'lab' else ''}"
                at = unit_ix.get(unit_key)
                if at is None:
                    node = graph.institution(org) if kind == "org" else graph.lab(org, label)
                    at = len(units)
                    unit_ix[unit_key] = at
                    units.append({"l": label, "o": org if kind == "lab" else "", "c": country, "v": level, "g": node})
                    unit_papers.append(set())
                    unit_people.append(set())
                elif country and not units[at]["c"]:
                    units[at]["c"] = country
                unit_papers[at].add(paper_id)
                unit_people[at].add(index)
                if at not in person["u"]:
                    person["u"].append(at)
                if at not in unit_ids:
                    unit_ids.append(at)
            person_ids.append(index)
        rows.append([paper_id, person_ids, unit_ids])
    for at, unit in enumerate(units):
        unit["p"] = len(unit_papers[at])
        unit["a"] = len(unit_people[at])

    def tally(items: list[dict]) -> dict:
        return {"total": len(items), "in_graph": sum(1 for item in items if item["g"])}

    return {
        "source": "OpenAlex authorships of the arXiv DOIs",
        "papers": len(papers),
        "with_affiliation": with_affiliation,
        "stats": {
            "people": tally(people),
            "labs": tally([unit for unit in units if unit["v"] == LAB_LEVEL]),
            "centers": tally([unit for unit in units if unit["v"] == CENTER_LEVEL]),
            "orgs": tally([unit for unit in units if unit["v"] == ORG_LEVEL]),
        },
        "units": units,
        "people": people,
        "rows": rows,
    }


if __name__ == "__main__":
    from hci_osint.search import load_arxiv_catalog

    papers = load_arxiv_catalog().get("papers") or []
    done = fetch_affiliations([str(paper.get("id") or "") for paper in papers])
    print("cached", len(done), "with authorships", sum(1 for value in done.values() if value))
