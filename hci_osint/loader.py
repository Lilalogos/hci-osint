"""Load HCI_centers_world.xlsx into the graph store."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from openpyxl import load_workbook

from hci_osint.store import Store
from hci_osint.types import Edge, EdgeType, LabRecord, Node, NodeType
from hci_osint.utils import domain_from_url, node_id, normalize_url, parse_leaders

SHEET = "Лаборатории и группы"
COLUMNS = {
    "№": "row_num",
    "Лаборатория / группа": "name",
    "Организация": "organization",
    "Страна": "country",
    "Город": "city",
    "Уровень": "level",
    "Руководители": "leaders_raw",
    "Чем занимается": "topic",
    "Сайт": "website",
    "Лауреаты SIGCHI среди руководителей": "sigchi",
    "Проверка ссылки": "link_check",
}


def read_records(
    path: Path | str,
    limit: Optional[int] = None,
    country: Optional[str] = None,
) -> list[LabRecord]:
    wb = load_workbook(path, read_only=True, data_only=True)
    if SHEET not in wb.sheetnames:
        raise ValueError(f"Sheet '{SHEET}' not found in {path}")
    ws = wb[SHEET]
    rows = ws.iter_rows(values_only=True)
    header = next(rows)
    idx = {}
    for i, h in enumerate(header):
        if h in COLUMNS:
            idx[COLUMNS[h]] = i
    records: list[LabRecord] = []
    for row in rows:
        if not row or row[idx["name"]] is None:
            continue
        data = {k: row[i] if i < len(row) else None for k, i in idx.items()}
        # coerce
        data["row_num"] = int(data["row_num"]) if data.get("row_num") else len(records) + 1
        for key in ("name", "organization", "country", "city", "level", "topic"):
            data[key] = str(data.get(key) or "").strip()
        for key in ("leaders_raw", "website", "sigchi", "link_check"):
            v = data.get(key)
            data[key] = str(v).strip() if v not in (None, "") else None
        if country and data["country"] != country:
            continue
        records.append(LabRecord(**data))
        if limit and len(records) >= limit:
            break
    wb.close()
    return records


def _org_chain(organization: str) -> list[str]:
    """Split 'Uni, Faculty, Dept' into nested org names (outermost first)."""
    parts = [p.strip() for p in organization.split(",") if p.strip()]
    if not parts:
        return [organization]
    # Build cumulative names from left: Uni; Uni, Faculty; Uni, Faculty, Dept
    chain = []
    for i in range(len(parts)):
        chain.append(", ".join(parts[: i + 1]))
    return chain


def build_graph(records: list[LabRecord], store: Store, clear: bool = True) -> dict:
    if clear:
        store.clear_graph()

    nodes: dict[str, Node] = {}
    edges: dict[str, Edge] = {}

    def add_node(n: Node) -> Node:
        existing = nodes.get(n.id)
        if existing:
            # merge data lightly
            for k, v in n.data.items():
                if v and not existing.data.get(k):
                    existing.data[k] = v
            return existing
        nodes[n.id] = n
        return n

    def add_edge(e: Edge) -> None:
        edges[e.id] = e

    for rec in records:
        lab_id = node_id("lab", rec.name, rec.organization)
        leaders = parse_leaders(rec.leaders_raw)
        is_catalog = bool(
            rec.link_check
            and (
                "П5-каталог" in rec.link_check
                or "сводная страница" in rec.link_check.lower()
            )
        )
        lab = add_node(
            Node(
                id=lab_id,
                type=NodeType.LAB,
                label=rec.name,
                data={
                    "row_num": rec.row_num,
                    "organization": rec.organization,
                    "country": rec.country,
                    "city": rec.city,
                    "level": rec.level,
                    "topic": rec.topic,
                    "website": rec.website,
                    "sigchi": rec.sigchi,
                    "link_check": rec.link_check,
                    "leaders_raw": rec.leaders_raw,
                    "leaders": leaders,
                    "is_catalog_page": is_catalog,
                    "site_status": "не проверен",
                    "flowsint_type": "Organization",
                },
            )
        )

        # Organization chain
        chain = _org_chain(rec.organization)
        parent_id = None
        for i, org_name in enumerate(chain):
            oid = node_id("org", org_name)
            add_node(
                Node(
                    id=oid,
                    type=NodeType.ORGANIZATION,
                    label=org_name.split(",")[0].strip() if i == 0 else org_name,
                    data={
                        "full_name": org_name,
                        "country": rec.country,
                        "city": rec.city,
                        "root": i == 0,
                        "flowsint_type": "Organization",
                    },
                )
            )
            if parent_id:
                eid = node_id("edge", oid, "PART_OF", parent_id)
                add_edge(
                    Edge(
                        id=eid,
                        source=oid,
                        target=parent_id,
                        type=EdgeType.PART_OF,
                        label="PART_OF",
                    )
                )
            parent_id = oid
        # Lab belongs to innermost org
        innermost = node_id("org", chain[-1])
        add_edge(
            Edge(
                id=node_id("edge", lab_id, "PART_OF", innermost),
                source=lab_id,
                target=innermost,
                type=EdgeType.PART_OF,
                label="PART_OF",
            )
        )

        # Location: city -> country
        if rec.city:
            city_id = node_id("loc", rec.city, rec.country)
            add_node(
                Node(
                    id=city_id,
                    type=NodeType.LOCATION,
                    label=rec.city,
                    data={
                        "kind": "city",
                        "country": rec.country,
                        "flowsint_type": "Location",
                    },
                )
            )
            add_edge(
                Edge(
                    id=node_id("edge", lab_id, "IN_CITY", city_id),
                    source=lab_id,
                    target=city_id,
                    type=EdgeType.IN_CITY,
                    label="IN_CITY",
                )
            )
        if rec.country:
            country_id = node_id("loc", rec.country)
            add_node(
                Node(
                    id=country_id,
                    type=NodeType.LOCATION,
                    label=rec.country,
                    data={"kind": "country", "flowsint_type": "Location"},
                )
            )
            add_edge(
                Edge(
                    id=node_id("edge", lab_id, "IN_COUNTRY", country_id),
                    source=lab_id,
                    target=country_id,
                    type=EdgeType.IN_COUNTRY,
                    label="IN_COUNTRY",
                )
            )
            if rec.city:
                add_edge(
                    Edge(
                        id=node_id("edge", city_id, "IN_COUNTRY", country_id),
                        source=city_id,
                        target=country_id,
                        type=EdgeType.IN_COUNTRY,
                        label="IN_COUNTRY",
                    )
                )

        # Leaders
        for leader in leaders:
            person_id = node_id("person", leader["full_name"])
            add_node(
                Node(
                    id=person_id,
                    type=NodeType.INDIVIDUAL,
                    label=leader["full_name"],
                    data={
                        "full_name": leader["full_name"],
                        "first_name": leader["first_name"],
                        "last_name": leader["last_name"],
                        "role": leader.get("role") or "",
                        "labs": [lab_id],
                        "flowsint_type": "Individual",
                    },
                )
            )
            # if already existed, append lab
            existing = nodes[person_id]
            labs = existing.data.setdefault("labs", [])
            if lab_id not in labs:
                labs.append(lab_id)
            add_edge(
                Edge(
                    id=node_id("edge", person_id, "LEADS", lab_id),
                    source=person_id,
                    target=lab_id,
                    type=EdgeType.LEADS,
                    label=leader.get("role") or "LEADS",
                    data={"role": leader.get("role") or ""},
                )
            )

        # Website / domain
        url = normalize_url(rec.website)
        if url:
            site_id = node_id("site", url)
            add_node(
                Node(
                    id=site_id,
                    type=NodeType.WEBSITE,
                    label=url,
                    data={
                        "url": url,
                        "original": rec.website,
                        "flowsint_type": "Website",
                    },
                )
            )
            add_edge(
                Edge(
                    id=node_id("edge", lab_id, "HAS_WEBSITE", site_id),
                    source=lab_id,
                    target=site_id,
                    type=EdgeType.HAS_WEBSITE,
                    label="HAS_WEBSITE",
                )
            )
            domain = domain_from_url(url)
            if domain:
                dom_id = node_id("domain", domain)
                add_node(
                    Node(
                        id=dom_id,
                        type=NodeType.DOMAIN,
                        label=domain,
                        data={"domain": domain, "flowsint_type": "Domain"},
                    )
                )
                add_edge(
                    Edge(
                        id=node_id("edge", site_id, "ON_DOMAIN", dom_id),
                        source=site_id,
                        target=dom_id,
                        type=EdgeType.ON_DOMAIN,
                        label="ON_DOMAIN",
                    )
                )

    store.upsert_nodes(list(nodes.values()))
    store.upsert_edges(list(edges.values()))
    store.set_meta("labs_loaded", str(sum(1 for n in nodes.values() if n.type == NodeType.LAB)))

    return {
        "nodes": len(nodes),
        "edges": len(edges),
        "labs": sum(1 for n in nodes.values() if n.type == NodeType.LAB),
        "people": sum(1 for n in nodes.values() if n.type == NodeType.INDIVIDUAL),
        "orgs": sum(1 for n in nodes.values() if n.type == NodeType.ORGANIZATION),
        "sites": sum(1 for n in nodes.values() if n.type == NodeType.WEBSITE),
    }


def load_xlsx(
    path: Path | str,
    store: Store,
    limit: Optional[int] = None,
    country: Optional[str] = None,
    clear: bool = True,
) -> dict:
    records = read_records(path, limit=limit, country=country)
    stats = build_graph(records, store, clear=clear)
    stats["records"] = len(records)
    return stats
