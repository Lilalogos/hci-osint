"""Put the authors, labs, centers, and institutions of the cs.HC arXiv list on the graph.

The OpenAlex authorships cached by hci_osint.arxiv_people supply the
affiliations. Existing people, organizations, and labs are reused. A new
institution without a named unit gets a lab of its own name, as the journal
harvest does, because the country graphs are built from labs. New people are
authors, not lab heads, and stay off the default web like the journal authors.
"""

from __future__ import annotations

import json
import sys
from collections import Counter

from hci_osint.arxiv_people import (
    CENTER_LEVEL,
    GraphIndex,
    _align,
    _units,
    clean_institution,
    load_cache,
    name_key,
    org_key,
)
from hci_osint.enrichers.journal_authors import _attach_lab, _bind_publication, _edge, _insert_node
from hci_osint.store import Store
from hci_osint.types import EdgeType, Node, NodeType
from hci_osint.utils import clean_person_name, node_id

SOURCE = "arxiv"
TOPIC = "Human-computer interaction"


class Placer:
    def __init__(self, conn, dry_run: bool = False) -> None:
        self.conn = conn
        self.dry_run = dry_run
        rows = [
            {"id": row["id"], "type": row["type"], "label": row["label"], "data": json.loads(row["data"] or "{}")}
            for row in conn.execute("SELECT id, type, label, data FROM nodes WHERE type IN ('Individual','Organization','Lab')")
        ]
        self.graph = GraphIndex(rows)
        self.kind = {row["id"]: row["type"] for row in rows}
        self.label = {row["id"]: row["label"] for row in rows}
        self.country = {row["id"]: row["data"].get("country") or "" for row in rows}
        self.person_oa = {
            row["id"]: str(row["data"].get("openalex_id") or "").rsplit("/", 1)[-1]
            for row in rows
            if row["type"] == "Individual"
        }
        self.added: Counter = Counter()
        self.countries: Counter = Counter()

    def _node(self, node: Node) -> None:
        self.kind[node.id] = node.type.value
        self.label[node.id] = node.label
        if not self.dry_run:
            _insert_node(self.conn, node)

    def _link(self, source: str, target: str, kind: EdgeType) -> None:
        if not self.dry_run:
            _edge(self.conn, source, target, kind)

    def org(self, name: str, country: str, kind: str = "") -> str:
        found = self.graph.org(name)
        if found:
            return found
        oid = node_id("org", name)
        if oid not in self.kind:
            data = {"full_name": name, "country": country, "source": SOURCE, "flowsint_type": "Organization"}
            if kind:
                data["openalex_type"] = kind
            self._node(Node(id=oid, type=NodeType.ORGANIZATION, label=name, data=data))
            self.added["orgs"] += 1
        key = org_key(name)
        self.graph.orgs[key] = oid
        self.graph._org_memo[key] = oid
        self.graph._org_choices.append(key)
        return oid

    def lab(self, org_id: str, org_name: str, label: str, country: str, level: str) -> str:
        found = self.graph.lab(org_name, label)
        if found:
            return found
        lab_id = node_id("lab", label, org_name)
        if lab_id not in self.kind:
            self._node(
                Node(
                    id=lab_id,
                    type=NodeType.LAB,
                    label=label,
                    data={
                        "organization": self.label.get(org_id) or org_name,
                        "country": country,
                        "city": "",
                        "level": level,
                        "topic": TOPIC,
                        "source": SOURCE,
                        "flowsint_type": "Organization",
                    },
                )
            )
            self._link(lab_id, org_id, EdgeType.PART_OF)
            self.added["labs" if level != CENTER_LEVEL else "centers"] += 1
            self.countries[country or "Без страны"] += 1
        key = org_key(label)
        self.graph.labs[(org_id, key)] = lab_id
        self.graph.labs_in_org[org_id].append((key, lab_id))
        self.graph.labs_by_name[key].add(lab_id)
        return lab_id

    def units(self, ship: dict) -> list[str]:
        """Lab ids for one authorship; an institution counts only when none of its units is named."""
        units = _units(ship)
        kinds = {org_key(clean_institution(name)): kind for name, _code, kind in ship.get("i") or []}
        named = {org_key(org) for kind, _label, org, _country, _level in units if kind == "lab"}
        out: list[str] = []
        for kind, label, org, country, level in units:
            # Without a country a new unit lands in no country graph, and the line is mostly noise.
            if kind == "lab":
                found = self.graph.lab(org, label)
                if not found and country:
                    found = self.lab(self.org(org, country), org, label, country, level)
            else:
                if org_key(org) in named:
                    continue
                found = self.graph.institution(org)
                if found and self.kind.get(found) == "Organization":
                    home = self.label.get(found) or org
                    country = country or self.country.get(found, "")
                    found = self.lab(found, home, home, country, CENTER_LEVEL) if country else ""
                elif not found and country:
                    oid = self.org(org, country, kinds.get(org_key(org), ""))
                    found = self.lab(oid, org, org, country, CENTER_LEVEL)
            if found and found not in out:
                out.append(found)
        return out

    def person(self, name: str, ship: dict, lab_ids: list[str]) -> str:
        oa = ship.get("a") or ""
        key = name_key(name)
        pid = self.graph.people_oa.get(oa, "") if oa else ""
        if not pid:
            candidate = self.graph.people_name.get(key, "")
            if candidate and self.person_oa.get(candidate, "") in ("", oa):
                pid = candidate
        if pid:
            for lab_id in lab_ids:
                if not self.dry_run:
                    _attach_lab(self.conn, pid, lab_id)
            self.added["people_linked"] += 1
            return pid
        pid = node_id("person", name)
        if pid in self.kind:
            pid = node_id("person", name, oa or ",".join(lab_ids))
        first = self.label.get(lab_ids[0], "") if lab_ids else ""
        self._node(
            Node(
                id=pid,
                type=NodeType.INDIVIDUAL,
                label=name,
                data={
                    "full_name": name,
                    "role": "автор",
                    "source": SOURCE,
                    "openalex_id": oa,
                    "organization": first,
                    "labs": lab_ids,
                    "flowsint_type": "Individual",
                },
            )
        )
        for lab_id in lab_ids:
            self._link(pid, lab_id, EdgeType.LEADS)
        if oa:
            self.graph.people_oa[oa] = pid
        if key:
            self.graph.people_name.setdefault(key, pid)
        self.person_oa[pid] = oa
        self.added["people"] += 1
        return pid


def harvest(store: Store | None = None, dry_run: bool = False) -> dict:
    from hci_osint.search import load_arxiv_catalog

    store = store or Store()
    papers = load_arxiv_catalog().get("papers") or []
    cache = load_cache()
    print(f"papers {len(papers)} cached {len(cache)}", flush=True)
    skipped = 0
    with store.connect() as conn:
        placer = Placer(conn, dry_run=dry_run)
        pubs: dict[str, list[str]] = {}
        for row in conn.execute("SELECT id, arxiv_id FROM publications WHERE arxiv_id IS NOT NULL AND arxiv_id != ''"):
            pubs.setdefault(row["arxiv_id"].split("v")[0], []).append(row["id"])
        for i, paper in enumerate(papers, 1):
            paper_id = str(paper.get("id") or "")
            names = paper.get("authors") or []
            if isinstance(names, str):
                names = [part.strip() for part in names.split(",") if part.strip()]
            ships = cache.get(paper_id) or []
            paper_labs: list[str] = []
            for name, ship in zip(names, _align(names, ships)):
                name = clean_person_name(name)
                if not ship or len(name) < 4:
                    continue
                lab_ids = placer.units(ship)
                if not lab_ids:
                    skipped += 1
                    continue
                placer.person(name, ship, lab_ids)
                paper_labs.extend(lab_id for lab_id in lab_ids if lab_id not in paper_labs)
            if paper_labs and not dry_run:
                for pub_id in pubs.get(paper_id, []):
                    _bind_publication(conn, pub_id, names, paper_labs)
            if i % 1000 == 0:
                print(f"  {i}/{len(papers)} {dict(placer.added)}", flush=True)
    return {
        "added": dict(placer.added),
        "authors_without_affiliation": skipped,
        "new_units_by_country": dict(placer.countries.most_common(12)),
        "dry_run": dry_run,
    }


if __name__ == "__main__":
    print(json.dumps(harvest(dry_run="--dry-run" in sys.argv), ensure_ascii=False, indent=1), flush=True)
