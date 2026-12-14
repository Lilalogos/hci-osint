"""FastAPI server for the HCI OSINT browser UI."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from hci_osint.enrichers.leader_photos import published_photo
from hci_osint.feed_countries import (
    OTHER_SOURCES,
    countries_of_labs,
    country_selected,
    site_buckets,
    split_country,
)
from hci_osint.store import Store
from hci_osint.types import NodeType
from hci_osint.utils import fold_same_institutions

STATIC = Path(__file__).parent / "static"

# Feeds discovered on the university root (Habr, Medium, campus-wide RSS) are not
# the lab's own site. The feed shows crawl hits from the lab page instead.
_AGGREGATOR_HOSTS = {
    "habr.com",
    "medium.com",
    "vc.ru",
    "dzen.ru",
    "news.ycombinator.com",
    "reddit.com",
    "telegraph.ph",
}


def _url_host(url: str) -> str:
    from urllib.parse import urlparse

    host = (urlparse(url or "").netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _is_aggregator(url: str) -> bool:
    host = _url_host(url)
    if not host:
        return False
    if host in _AGGREGATOR_HOSTS:
        return True
    return any(host == h or host.endswith("." + h) for h in _AGGREGATOR_HOSTS)


def _placeholder_title(title: str) -> bool:
    t = (title or "").strip()
    return t.startswith("DOI ") or t.startswith("arXiv ")

# simple in-process event bus for enricher progress
_subscribers: list[asyncio.Queue] = []
_jobs: dict[str, dict] = {}


def _broadcast(event: dict) -> None:
    for q in list(_subscribers):
        try:
            q.put_nowait(event)
        except Exception:
            pass


def _is_blank_country(country: Optional[str]) -> bool:
    return (country or "").strip() in ("Без страны", "__none__")


def _baked_graph(country: Optional[str], level: Optional[str]) -> Optional[dict]:
    """Precomputed cobweb. Same picture as fcose, without running it in the browser."""
    root = Path(__file__).resolve().parents[2]
    manifest_path = root / "docs" / "data" / "manifest.json"
    if not manifest_path.exists():
        return None
    graphs = json.loads(manifest_path.read_text(encoding="utf-8")).get("graphs") or {}
    if country:
        key = "Без страны" if _is_blank_country(country) else country
        rel = graphs.get(key)
    else:
        rel = graphs.get("all")
    if not rel:
        return None
    path = root / "docs" / "data" / rel
    if not path.exists():
        return None
    from hci_osint.export.graph_pack import expand_graph

    payload = expand_graph(json.loads(path.read_text(encoding="utf-8")))
    if payload.get("layout") != "fcose":
        return None
    if not level:
        return payload
    drop = {
        n["id"]
        for n in payload.get("nodes") or []
        if n.get("type") == "Lab" and (n.get("data") or {}).get("level") != level
    }
    if not drop:
        return payload
    nodes = [n for n in payload["nodes"] if n["id"] not in drop]
    ids = {n["id"] for n in nodes}
    edges = [e for e in payload.get("edges") or [] if e["source"] in ids and e["target"] in ids]
    linked = {e["source"] for e in edges} | {e["target"] for e in edges}
    kept = [n for n in nodes if n.get("type") == "Lab" or n["id"] in linked]
    payload = dict(payload)
    payload["nodes"] = kept
    payload["edges"] = edges
    payload["total_labs"] = sum(1 for n in kept if n.get("type") == "Lab")
    return payload


def _graph_payload(labs, scope: str, nodes_map: dict, edges: list) -> dict:
    return {
        "total_labs": len(labs),
        "scope": scope,
        "nodes": [
            {
                "id": n.id,
                "type": n.type.value if hasattr(n.type, "value") else n.type,
                "label": n.label,
                    "data": {
                        k: n.data.get(k)
                        for k in (
                            "country",
                            "city",
                            "cities",
                            "level",
                            "site_status",
                            "organization",
                            "openalex_id",
                            "possibly_moved",
                            "pub_count_12m",
                            "lab_count",
                            "tags",
                            "primary_tag",
                            "tag_confidence",
                        )
                    },
            }
            for n in nodes_map.values()
        ],
        "edges": [
            {
                "id": e.id if hasattr(e, "id") else e["id"],
                "source": e.source if hasattr(e, "source") else e["source"],
                "target": e.target if hasattr(e, "target") else e["target"],
                "type": (
                    e.type.value
                    if hasattr(e, "type") and hasattr(e.type, "value")
                    else (e.type if hasattr(e, "type") else e["type"])
                ),
                "label": e.label if hasattr(e, "label") else e.get("label", ""),
                "data": e.data if hasattr(e, "data") else e.get("data", {}),
            }
            for e in edges
        ],
    }


def _community_graph(
    store: Store,
    labs: list,
    scope: str = "core",
    projection: str = "web",
) -> dict:
    """Community graph.

    projection=web|full — Lab + Organization + Individual + bridges.
    web keeps denser city/domain cliques for a classic analytical cobweb.
    """
    from collections import defaultdict

    web_mode = (projection or "web").lower() in ("web", "orgs", "org", "паутина")
    lab_ids = {l.id for l in labs}
    # Always include labs; orgs/people attached below
    nodes_map: dict = {l.id: l for l in labs}
    edges: list[dict] = []
    seen_e: set[str] = set()
    # undirected weight accumulator for web projection (merged later)
    bridge_w: dict[tuple[str, str, str], dict] = {}

    def add_edge(
        eid: str,
        source: str,
        target: str,
        etype: str,
        label: str = "",
        data: Optional[dict] = None,
        weight: float = 1.0,
    ) -> None:
        if source == target:
            return
        if web_mode and etype in (
            "SAME_CITY",
            "SAME_DOMAIN",
            "SHARED_LEADER",
            "SIMILAR_NAME",
            "SAME_COUNTRY",
        ):
            a, b = sorted([source, target])
            key = (a, b, etype)
            prev = bridge_w.get(key)
            if prev:
                prev["weight"] = float(prev.get("weight") or 1) + weight
                if label and not prev.get("label"):
                    prev["label"] = label
                return
            bridge_w[key] = {
                "id": eid,
                "source": a,
                "target": b,
                "type": etype,
                "label": label or etype,
                "data": {**(data or {}), "weight": weight},
                "weight": weight,
            }
            return
        if eid in seen_e or source not in nodes_map or target not in nodes_map:
            return
        seen_e.add(eid)
        payload = dict(data or {})
        payload["weight"] = weight
        edges.append(
            {
                "id": eid,
                "source": source,
                "target": target,
                "type": etype,
                "label": label or etype,
                "data": payload,
            }
        )

    lab_org: dict[str, str] = {}
    org_labs: dict[str, set[str]] = defaultdict(set)
    org_countries: dict[str, set[str]] = defaultdict(set)
    org_cities: dict[str, set[str]] = defaultdict(set)
    people_ids: set[str] = set()
    person_labs: dict[str, set[str]] = defaultdict(set)

    with store.connect() as conn:
        # ---- PART_OF Lab→Org (always resolve orgs) ----
        if lab_ids:
            ph = ",".join("?" * len(lab_ids))
            rows = conn.execute(
                f"""
                SELECT e.id, e.source, e.target, e.label
                FROM edges e
                JOIN nodes o ON o.id = e.target AND o.type = 'Organization'
                WHERE e.type = 'PART_OF' AND e.source IN ({ph})
                """,
                list(lab_ids),
            ).fetchall()
            org_ids = {r["target"] for r in rows}
            if org_ids:
                oph = ",".join("?" * len(org_ids))
                for r in conn.execute(
                    f"SELECT * FROM nodes WHERE id IN ({oph})", list(org_ids)
                ):
                    n = store._row_to_node(r)
                    nodes_map[n.id] = n
            for r in rows:
                lab_org[r["source"]] = r["target"]
                org_labs[r["target"]].add(r["source"])
                add_edge(
                    r["id"],
                    r["source"],
                    r["target"],
                    "PART_OF",
                    r["label"] or "PART_OF",
                    weight=1.5,
                )

            # Org→Org PART_OF (hierarchy)
            if org_ids:
                oph = ",".join("?" * len(org_ids))
                for r in conn.execute(
                    f"""
                    SELECT e.id, e.source, e.target, e.label
                    FROM edges e
                    JOIN nodes a ON a.id = e.source AND a.type = 'Organization'
                    JOIN nodes b ON b.id = e.target AND b.type = 'Organization'
                    WHERE e.type = 'PART_OF'
                      AND e.source IN ({oph}) AND e.target IN ({oph})
                    """,
                    list(org_ids) + list(org_ids),
                ):
                    for oid in (r["source"], r["target"]):
                        if oid not in nodes_map:
                            row = conn.execute(
                                "SELECT * FROM nodes WHERE id=?", (oid,)
                            ).fetchone()
                            if row:
                                nodes_map[oid] = store._row_to_node(row)
                    add_edge(
                        r["id"],
                        r["source"],
                        r["target"],
                        "PART_OF",
                        r["label"] or "PART_OF",
                        weight=2.0,
                    )

        # country/city per org from labs
        for lab in labs:
            org = lab_org.get(lab.id)
            if not org:
                continue
            country = (lab.data.get("country") or "").strip()
            city = (lab.data.get("city") or "").strip()
            if country:
                org_countries[org].add(country)
            if city and city not in ("—", "-", "?"):
                org_cities[org].add(city)

        # annotate orgs
        for oid, labset in org_labs.items():
            n = nodes_map.get(oid)
            if not n:
                continue
            countries = sorted(org_countries.get(oid) or [])
            cities = sorted(org_cities.get(oid) or [])
            n.data["lab_count"] = len(labset)
            n.data["country"] = countries[0] if countries else n.data.get("country")
            n.data["city"] = cities[0] if cities else n.data.get("city")
            n.data["cities"] = cities

        # ---- people + lab↔lab relations (both web and full) ----
        if lab_ids:
            ph = ",".join("?" * len(lab_ids))
            lead_sql = f"""
                SELECT e.id, e.source, e.target, e.label
                FROM edges e
                JOIN nodes p ON p.id = e.source AND p.type = 'Individual'
                WHERE e.type = 'LEADS' AND e.target IN ({ph})
            """
            # Coauthors of the journal and arXiv harvests stay off the default web:
            # drawing every one of them freezes the layout. They still open
            # from search and from a lab's neighborhood.
            if web_mode:
                lead_sql += """
                  AND NOT (
                    json_extract(p.data,'$.source') IN ('hci-topic', 'arxiv')
                    AND json_extract(p.data,'$.role') = 'автор'
                  )
                """
            rows = conn.execute(lead_sql, list(lab_ids)).fetchall()
            people_ids = {r["source"] for r in rows}
            if people_ids:
                pph = ",".join("?" * len(people_ids))
                for r in conn.execute(
                    f"SELECT * FROM nodes WHERE id IN ({pph})", list(people_ids)
                ):
                    n = store._row_to_node(r)
                    nodes_map[n.id] = n
            for r in rows:
                person_labs[r["source"]].add(r["target"])
                add_edge(r["id"], r["source"], r["target"], "LEADS", r["label"] or "LEADS")

            for etype in ("POSSIBLE_DUPLICATE", "COAUTHOR", "SAME_TOPIC"):
                for r in conn.execute(
                    f"""
                    SELECT e.id, e.source, e.target, e.label, e.type, e.data
                    FROM edges e
                    WHERE e.type = ?
                      AND e.source IN ({ph}) AND e.target IN ({ph})
                    """,
                    [etype, *lab_ids, *lab_ids],
                ):
                    edata = {}
                    try:
                        edata = json.loads(r["data"] or "{}")
                    except Exception:
                        edata = {}
                    add_edge(
                        r["id"],
                        r["source"],
                        r["target"],
                        r["type"],
                        r["label"] or r["type"],
                        data=edata,
                        weight=float(edata.get("weight") or 1),
                    )

            if people_ids:
                pph = ",".join("?" * len(people_ids))
                for r in conn.execute(
                    f"""
                    SELECT e.id, e.source, e.target, e.label
                    FROM edges e
                    WHERE e.type = 'COAUTHOR'
                      AND e.source IN ({pph}) AND e.target IN ({pph})
                    """,
                    list(people_ids) + list(people_ids),
                ):
                    add_edge(
                        r["id"],
                        r["source"],
                        r["target"],
                        "COAUTHOR",
                        r["label"] or "COAUTHOR",
                    )

            # Lab↔Lab SAME_CITY only in full mode, and only as a light k-NN
            # (full cliques smear the analytical view)
            if not web_mode:
                city_labs: dict[str, list[str]] = defaultdict(list)
                for lab in labs:
                    city = (lab.data.get("city") or "").strip()
                    if city and city not in ("—", "-", "?"):
                        city_labs[city].append(lab.id)
                for city, lids in city_labs.items():
                    if len(lids) < 2:
                        continue
                    sample = lids[:10]
                    for i, a in enumerate(sample):
                        for b in sample[i + 1 : i + 3]:
                            add_edge(
                                f"bridge:lab_city:{a}:{b}",
                                a,
                                b,
                                "SAME_CITY",
                                city,
                                {"city": city},
                                weight=0.5,
                            )

        # ---- SHARED_LEADER Org↔Org ----
        for person, ls in person_labs.items():
            orgs = sorted({lab_org[l] for l in ls if l in lab_org})
            for i in range(len(orgs)):
                for j in range(i + 1, len(orgs)):
                    add_edge(
                        f"bridge:shared_leader:{orgs[i]}:{orgs[j]}",
                        orgs[i],
                        orgs[j],
                        "SHARED_LEADER",
                        "общий руководитель",
                        {"person_id": person},
                        weight=3.0,
                    )

        # ---- SAME_CITY Org↔Org (dense cliques = cobwebs) ----
        city_orgs: dict[str, set[str]] = defaultdict(set)
        for lab in labs:
            city = (lab.data.get("city") or "").strip()
            org = lab_org.get(lab.id)
            if city and org and city not in ("—", "-", "?"):
                city_orgs[city].add(org)
        for city, orgs in city_orgs.items():
            olist = sorted(orgs)
            # denser cap in web mode — cobweb needs clique
            cap = 40 if web_mode else 25
            if len(olist) > cap:
                olist = sorted(
                    olist, key=lambda o: len(org_labs.get(o, ())), reverse=True
                )[:cap]
            for i in range(len(olist)):
                for j in range(i + 1, len(olist)):
                    add_edge(
                        f"bridge:same_city:{olist[i]}:{olist[j]}",
                        olist[i],
                        olist[j],
                        "SAME_CITY",
                        city,
                        {"city": city},
                        weight=2.5,
                    )

        # ---- SAME_DOMAIN Org↔Org ----
        if lab_ids:
            ph = ",".join("?" * len(lab_ids))
            site_rows = conn.execute(
                f"""
                SELECT e.source AS lab_id, e.target AS site_id
                FROM edges e
                WHERE e.type = 'HAS_WEBSITE' AND e.source IN ({ph})
                """,
                list(lab_ids),
            ).fetchall()
            lab_site = {r["lab_id"]: r["site_id"] for r in site_rows}
            site_ids = list(set(lab_site.values()))
            site_dom: dict[str, str] = {}
            if site_ids:
                sph = ",".join("?" * len(site_ids))
                for r in conn.execute(
                    f"""
                    SELECT source, target FROM edges
                    WHERE type = 'ON_DOMAIN' AND source IN ({sph})
                    """,
                    site_ids,
                ):
                    site_dom[r["source"]] = r["target"]
            dom_orgs: dict[str, set[str]] = defaultdict(set)
            for lab_id, site_id in lab_site.items():
                dom = site_dom.get(site_id)
                org = lab_org.get(lab_id)
                if dom and org:
                    dom_orgs[dom].add(org)
            for dom, orgs in dom_orgs.items():
                olist = sorted(orgs)
                if len(olist) < 2:
                    continue
                if len(olist) > 20:
                    olist = olist[:20]
                for i in range(len(olist)):
                    for j in range(i + 1, len(olist)):
                        add_edge(
                            f"bridge:same_domain:{olist[i]}:{olist[j]}",
                            olist[i],
                            olist[j],
                            "SAME_DOMAIN",
                            "общий домен",
                            {"domain_id": dom},
                            weight=2.0,
                        )

        # ---- SIMILAR_NAME only within same country (avoids Utah↔Karlsruhe chains) ----
        try:
            from rapidfuzz import fuzz

            org_nodes = [nodes_map[oid] for oid in org_labs if oid in nodes_map]
            by_country: dict[str, list] = defaultdict(list)
            for n in org_nodes:
                c = (n.data.get("country") or "—").strip() or "—"
                by_country[c].append(n)
            pairs_added = 0
            max_pairs = 200 if web_mode else 80
            for _country, group in by_country.items():
                group.sort(key=lambda n: n.label.lower())
                for i, a in enumerate(group):
                    if pairs_added >= max_pairs:
                        break
                    for b in group[i + 1 : i + 14]:
                        if pairs_added >= max_pairs:
                            break
                        score = fuzz.token_set_ratio(a.label, b.label)
                        if score >= 84 and a.label.lower() != b.label.lower():
                            add_edge(
                                f"bridge:similar_name:{a.id}:{b.id}",
                                a.id,
                                b.id,
                                "SIMILAR_NAME",
                                f"похоже ({score})",
                                {"score": score},
                                weight=1.2,
                            )
                            pairs_added += 1
        except Exception:
            pass

    # flush accumulated bridge edges (web mode)
    for item in bridge_w.values():
        if item["source"] not in nodes_map or item["target"] not in nodes_map:
            continue
        if item["id"] in seen_e:
            continue
        seen_e.add(item["id"])
        item["data"]["weight"] = item["weight"]
        edges.append(
            {
                "id": item["id"],
                "source": item["source"],
                "target": item["target"],
                "type": item["type"],
                "label": item["label"],
                "data": item["data"],
            }
        )

    # Drop dangling edges
    edges = [
        e
        for e in edges
        if e["source"] in nodes_map and e["target"] in nodes_map
    ]

    payload = _graph_payload(labs, scope, nodes_map, edges)
    payload["projection"] = "web" if web_mode else "full"
    return fold_same_institutions(payload)


def create_app(store: Store) -> FastAPI:
    app = FastAPI(title="HCI OSINT", version="0.1.0")
    app.state.store = store

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/network")
    def network_explorer():
        """Standalone HCI lab force-graph (sample JSON / OpenAlex-ready)."""
        return FileResponse(STATIC / "network" / "index.html")

    @app.get("/api/stats")
    def stats():
        return store.stats()

    @app.get("/api/photos")
    def photos():
        out = {}
        for kind in (NodeType.INDIVIDUAL, NodeType.ORGANIZATION, NodeType.LAB):
            for n in store.get_nodes(type=kind, limit=100_000):
                url = published_photo(n.data.get("photo") or "")
                if url:
                    out[n.id] = url
        return out

    def _arxiv_ready():
        from hci_osint.search import build_arxiv_index, load_arxiv_catalog

        if getattr(app.state, "arxiv_catalog", None) is None:
            app.state.arxiv_catalog = load_arxiv_catalog()
            app.state.arxiv_index = build_arxiv_index(app.state.arxiv_catalog.get("papers") or [])
        return app.state.arxiv_catalog

    def _search_ready():
        from hci_osint.search import build_index, build_pub_index

        if getattr(app.state, "search_index", None) is None:
            app.state.search_index = build_index(store)
            app.state.pub_index = build_pub_index(store)
        _arxiv_ready()
        return app.state.search_index, app.state.pub_index, app.state.arxiv_index

    @app.get("/api/search")
    def search(q: str = Query("", min_length=1), limit: int = 30):
        from hci_osint.search import suggest

        index, pubs, _arxiv = _search_ready()
        payload = suggest(index, q, limit=limit, pubs=pubs)
        return [*payload["people"], *payload["labs"], *payload["organizations"]]

    @app.get("/api/suggest")
    def suggest_query(q: str = ""):
        from hci_osint.search import suggest

        index, pubs, arxiv = _search_ready()
        return suggest(index, q, pubs=pubs, arxiv=arxiv)

    @app.get("/api/search/results")
    def search_results_query(
        q: str = "",
        type: str = "",
        offset: int = Query(0, ge=0),
        limit: int = Query(24, ge=1, le=50),
    ):
        from hci_osint.search import search_results

        index, pubs, arxiv = _search_ready()
        return search_results(index, q, pubs=pubs, arxiv=arxiv, kind=type, offset=offset, limit=limit)

    # More specific /node/.../suffix routes BEFORE /node/{path} catch-all
    @app.get("/api/node/{node_id:path}/publications")
    def node_publications(
        node_id: str,
        years: int = Query(5, ge=0, le=20),
        limit: int = Query(500, ge=1, le=2000),
        offset: int = Query(0, ge=0),
        q: Optional[str] = None,
    ):
        """Full publication list for a Lab (or an Individual's labs).

        years=0 → all time; years=1..N → last N years (+ undated, to match preview).
        """
        from datetime import date, timedelta

        n = store.get_node(node_id)
        if not n:
            raise HTTPException(404, "Node not found")
        until = date.today().isoformat()
        since = (
            None
            if int(years) <= 0
            else (date.today() - timedelta(days=365 * int(years))).isoformat()
        )

        lab_ids: list[str] = []
        if n.type == NodeType.LAB:
            lab_ids = [node_id]
        elif n.type == NodeType.INDIVIDUAL:
            lab_ids = list(n.data.get("labs") or [])
            if not lab_ids:
                with store.connect() as conn:
                    rows = conn.execute(
                        "SELECT target FROM edges WHERE type='LEADS' AND source=?",
                        (node_id,),
                    ).fetchall()
                    lab_ids = [r["target"] for r in rows]
        else:
            raise HTTPException(400, "Publications only for Lab or Individual")

        def _fetch(since_s: Optional[str]) -> list[dict]:
            seen: set[str] = set()
            out: list[dict] = []
            for lid in lab_ids:
                batch = store.get_publications(
                    lab_id=lid,
                    q=q,
                    since=since_s,
                    until=until if since_s else None,
                    # Preview shows undated pubs; year filter must keep them too
                    include_undated=True if since_s else False,
                    limit=limit,
                    offset=0,
                )
                for it in batch:
                    pid = it.get("id") or ""
                    if pid in seen:
                        continue
                    seen.add(pid)
                    out.append(it)
            return out

        items = _fetch(since)
        # If the window is empty but the lab has older pubs, widen to all-time
        # so the modal never contradicts a non-empty preview.
        widened = False
        if since and not items:
            all_items = _fetch(None)
            if all_items:
                items = all_items
                since = None
                years = 0
                widened = True

        dated = [p for p in items if p.get("published")]
        undated = [p for p in items if not p.get("published")]
        dated.sort(key=lambda p: p.get("published") or "", reverse=True)
        items = dated + undated
        page = items[offset : offset + limit]
        return {
            "node_id": node_id,
            "label": n.label,
            "type": n.type.value,
            "years": years,
            "since": since or "",
            "until": until,
            "widened": widened,
            "lab_ids": lab_ids,
            "total": len(items),
            "dated": len(dated),
            "undated": len(undated),
            "offset": offset,
            "limit": limit,
            "items": page,
        }

    @app.get("/api/node/{node_id:path}/neighbors")
    def neighbors(node_id: str, depth: int = 1):
        if not store.get_node(node_id):
            raise HTTPException(404, "Node not found")
        nodes, edges = store.neighbors(node_id, depth=min(depth, 2))
        payload = {
            "nodes": [
                {
                    "id": n.id,
                    "type": n.type.value,
                    "label": n.label,
                    "data": {
                        k: n.data.get(k)
                        for k in (
                            "country",
                            "level",
                            "site_status",
                            "organization",
                            "openalex_id",
                            "possibly_moved",
                            "pub_count_12m",
                        )
                    },
                }
                for n in nodes
            ],
            "edges": [
                {
                    "id": e.id,
                    "source": e.source,
                    "target": e.target,
                    "type": e.type.value,
                    "label": e.label,
                    "data": e.data,
                }
                for e in edges
            ],
        }
        return fold_same_institutions(payload)

    @app.get("/api/node/{node_id:path}")
    def get_node(node_id: str):
        n = store.get_node(node_id)
        if not n:
            raise HTTPException(404, "Node not found")
        findings = store.get_findings(node_id=node_id)
        from datetime import date, timedelta

        until = date.today().isoformat()
        since_5y = (date.today() - timedelta(days=365 * 5)).isoformat()

        def _preview_pubs(lab_id: str, lim: int) -> list[dict]:
            # Prefer recent (+ undated); fall back to any so preview isn't empty
            batch = store.get_publications(
                lab_id=lab_id,
                since=since_5y,
                until=until,
                include_undated=True,
                limit=lim,
            )
            if not batch:
                batch = store.get_publications(lab_id=lab_id, limit=lim)
            return batch

        pubs = []
        if n.type == NodeType.LAB:
            pubs = _preview_pubs(node_id, 12)
        elif n.type == NodeType.INDIVIDUAL:
            for lid in n.data.get("labs") or []:
                pubs.extend(_preview_pubs(lid, 8))
        data = dict(n.data or {})
        if data.get("photo"):
            data["photo"] = published_photo(data["photo"])
        return {
            "id": n.id,
            "type": n.type.value,
            "label": n.label,
            "data": data,
            "findings": findings,
            "publications": pubs[:12],
            "publications_total_hint": len(pubs),
        }

    def _lab_payload(n):
        return {
            "id": n.id,
            "type": n.type.value,
            "label": n.label,
            "data": {
                k: n.data.get(k)
                for k in (
                    "country",
                    "city",
                    "level",
                    "site_status",
                    "organization",
                    "website",
                    "topic",
                    "openalex_id",
                    "possibly_moved",
                    "pub_count_12m",
                )
            },
        }

    @app.get("/api/labs")
    def list_labs(
        country: Optional[str] = None,
        level: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 10000,
    ):
        """Flat list of all labs (no artificial small cap)."""
        limit = max(1, min(int(limit or 10000), 20000))
        if _is_blank_country(country):
            labs = [
                lab
                for lab in store.get_nodes(type=NodeType.LAB, q=q or None, limit=limit)
                if not (lab.data.get("country") or "").strip()
            ]
        else:
            labs = store.get_nodes(type=NodeType.LAB, country=country, q=q or None, limit=limit)
        if level:
            labs = [l for l in labs if l.data.get("level") == level]
        return {
            "total": len(labs),
            "items": [_lab_payload(l) for l in labs],
        }

    @app.get("/api/map")
    def map_labs(
        country: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 10000,
    ):
        """Labs with coordinates for the map tab.

        Multiple labs in the same city are fanned out on a small ring so
        48 Seattle labs don't render as a single pixel.
        """
        import math
        from collections import defaultdict

        from hci_osint.geo import resolve_coords

        limit = max(1, min(int(limit or 10000), 20000))
        if _is_blank_country(country):
            labs = [
                lab
                for lab in store.get_nodes(type=NodeType.LAB, limit=limit)
                if not (lab.data.get("country") or "").strip()
            ]
        else:
            labs = store.get_nodes(type=NodeType.LAB, country=country, limit=limit)
        if level:
            labs = [l for l in labs if l.data.get("level") == level]

        # Group by city key first so we can spiderfy
        buckets: dict[str, list] = defaultdict(list)
        missing = 0
        for l in labs:
            city = l.data.get("city") or ""
            ctry = l.data.get("country") or ""
            coords = resolve_coords(city, ctry, allow_network=False)
            if not coords:
                missing += 1
                continue
            key = f"{city}|{ctry}|{round(coords['lat'], 3)}|{round(coords['lon'], 3)}"
            buckets[key].append((l, coords))

        items = []
        for key, group in buckets.items():
            n = len(group)
            for i, (l, coords) in enumerate(group):
                lat = float(coords["lat"])
                lon = float(coords["lon"])
                if n > 1:
                    # Wider rings so same-city labs stay separable at the default map zoom.
                    angle = (2 * math.pi * i) / n
                    ring = i // 12
                    radius = 0.12 + 0.05 * ring + 0.008 * (i % 12)
                    lat = lat + radius * math.cos(angle)
                    lon = lon + radius * math.sin(angle) / max(0.2, math.cos(math.radians(lat)))
                items.append(
                    {
                        **_lab_payload(l),
                        "lat": lat,
                        "lon": lon,
                        "geo_source": coords.get("source"),
                        "city_count": n,
                        "base_lat": coords["lat"],
                        "base_lon": coords["lon"],
                    }
                )
        return {
            "total": len(labs),
            "mapped": len(items),
            "missing": missing,
            "unique_cities": len(buckets),
            "items": items,
        }

    @app.post("/api/map/geocode")
    async def map_geocode(background: BackgroundTasks, network: bool = True, limit: int = 0):
        """Warm geocode cache for lab cities (Nominatim, ~1 req/s)."""

        def run():
            from hci_osint.geo import warm_cache_for_labs

            labs = store.get_nodes(type=NodeType.LAB, limit=100000)
            stats = warm_cache_for_labs(
                labs, network=network, limit=(limit or None)
            )
            _broadcast({"type": "geocode", "status": "done", **stats})

        background.add_task(run)
        return {"status": "started"}

    @app.get("/api/graph")
    def graph(
        country: Optional[str] = None,
        level: Optional[str] = None,
        limit: int = 10000,
        scope: str = Query(
            "core",
            description="core=community; full=1-hop everything",
        ),
        projection: str = Query(
            "web",
            description="web=org cobweb (default); full=labs+people+orgs",
        ),
    ):
        limit = max(1, min(int(limit or 10000), 20000))
        if scope == "core" and (projection or "web").lower() in ("web", "orgs", "org", "паутина"):
            baked = _baked_graph(country, level)
            if baked is not None:
                return baked
        if _is_blank_country(country):
            labs = [
                lab
                for lab in store.get_nodes(type=NodeType.LAB, limit=limit)
                if not (lab.data.get("country") or "").strip()
            ]
        else:
            labs = store.get_nodes(type=NodeType.LAB, country=country, limit=limit)
        if level:
            labs = [l for l in labs if l.data.get("level") == level]

        if scope == "full" and projection == "full":
            keep = {l.id for l in labs}
            nodes_map = {l.id: l for l in labs}
            edges_out = []
            for lab in labs:
                ns, es = store.neighbors(lab.id, depth=1)
                for n in ns:
                    nodes_map[n.id] = n
                    keep.add(n.id)
                for e in es:
                    edges_out.append(e)
            seen = set()
            edges = []
            for e in edges_out:
                if e.id in seen:
                    continue
                if e.source in keep and e.target in keep:
                    seen.add(e.id)
                    edges.append(e)
            return _graph_payload(labs, scope, nodes_map, edges)

        return _community_graph(store, labs, scope=scope, projection=projection)

    def _with_labs(items: list[dict]) -> list[dict]:
        lab_cache: dict[str, str] = {}
        for it in items:
            labels = []
            for lid in it.get("lab_ids") or []:
                if lid not in lab_cache:
                    n = store.get_node(lid)
                    lab_cache[lid] = n.label if n else lid
                labels.append({"id": lid, "label": lab_cache[lid]})
            it["labs"] = labels
        return items

    def _lab_country_map() -> dict[str, list[str]]:
        cached = getattr(app.state, "lab_country_map", None)
        if cached is None:
            cached = {}
            for lab in store.get_nodes(type=NodeType.LAB, limit=100_000):
                cached[lab.id] = split_country((lab.data or {}).get("country") or "")
            app.state.lab_country_map = cached
        return cached

    def _other_channels(country: str, since: Optional[str], until: str) -> dict[str, int]:
        """How many dated rows each bibliographic source has for this country."""
        lab_map = _lab_country_map()
        rows = store.get_publications(since=since, until=until, limit=100_000)
        counts = {src: 0 for src in OTHER_SOURCES}
        for row in rows:
            if not country_selected(
                countries_of_labs(row.get("lab_ids") or [], lab_map),
                country,
            ):
                continue
            for src in row.get("sources") or []:
                if src in counts:
                    counts[src] += 1
        return {src: n for src, n in counts.items() if n}

    _site_pool_cache: dict[str, Any] = {}

    def _match_query(items, q):
        if not q:
            return items
        from hci_osint.search import text_has_all_tokens

        return [
            it
            for it in items
            if text_has_all_tokens(f"{it.get('title') or ''} {it.get('authors') or ''}", q)
        ]

    def _site_pools(
        q: Optional[str],
        country: Optional[str],
        lab_id: Optional[str],
        only_new: bool,
        since: Optional[str],
        until: str,
        pub_type: Optional[str],
    ) -> tuple[list[dict], list[dict]]:
        """Publications and updates found on lab websites, without RSS aggregators."""
        cache_key = "|".join(
            [
                q or "",
                country or "",
                lab_id or "",
                "1" if only_new else "0",
                since or "",
                until,
                pub_type or "",
            ]
        )
        hit = _site_pool_cache.get(cache_key)
        if hit:
            return hit
        raw = store.get_publications(
            lab_id=lab_id,
            source="site_crawl",
            only_new=only_new,
            limit=100_000,
        )
        raw = _match_query(raw, q)
        if pub_type:
            raw = [it for it in raw if (it.get("pub_type") or "") == pub_type]
        if country:
            lab_map = _lab_country_map()
            kept = []
            for it in raw:
                countries = countries_of_labs(it.get("lab_ids") or [], lab_map)
                it["countries"] = countries
                if country_selected(countries, country):
                    kept.append(it)
            raw = kept
        updates, papers = site_buckets(raw, "", since or "", until)
        if len(_site_pool_cache) > 8:
            _site_pool_cache.clear()
        _site_pool_cache[cache_key] = (updates, papers)
        return updates, papers

    @app.get("/api/feed")
    def feed(
        q: Optional[str] = None,
        country: Optional[str] = None,
        lab_id: Optional[str] = None,
        source: Optional[str] = None,
        pub_type: Optional[str] = None,
        bucket: Optional[str] = None,
        only_new: bool = False,
        since: Optional[str] = None,
        until: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ):
        from datetime import date as _date

        # Hide crawl artifacts with future years (e.g. 2027-01-01 from event titles)
        until = until or _date.today().isoformat()
        # Default feed is the lab's own site: papers and news crawled there.
        # RSS (Habr and campus-wide feeds) stays out unless a bibliographic source is chosen.
        if not source or source == "site":
            updates, papers = _site_pools(
                q, country, lab_id, only_new, since, until, pub_type
            )
            chosen = papers if bucket == "publications" else updates
            if bucket not in ("updates", "publications"):
                chosen = updates
                bucket = "updates"
            page = chosen[offset : offset + limit]
            body = {
                "items": _with_labs(page),
                "offset": offset,
                "limit": limit,
                "total": len(chosen),
                "updates_total": len(updates),
                "publications_total": len(papers),
                "channel": "site",
                "bucket": bucket,
            }
            if country and not updates and not papers:
                body["other_channels"] = _other_channels(country, since, until)
            return body

        if country:
            lab_map = _lab_country_map()
            rows = store.get_publications(
                lab_id=lab_id,
                source=source,
                pub_type=pub_type,
                only_new=only_new,
                since=since,
                until=until,
                limit=100_000,
                offset=0,
            )
            rows = _match_query(rows, q)
            rows = [
                row
                for row in rows
                if country_selected(
                    countries_of_labs(row.get("lab_ids") or [], lab_map),
                    country,
                )
            ]
            page = rows[offset : offset + limit]
            return {
                "items": _with_labs(page),
                "offset": offset,
                "limit": limit,
                "total": len(rows),
                "channel": "source",
            }

        if q:
            rows = store.get_publications(
                lab_id=lab_id,
                source=source,
                pub_type=pub_type,
                only_new=only_new,
                since=since,
                until=until,
                limit=100_000,
                offset=0,
            )
            rows = _match_query(rows, q)
            return {
                "items": _with_labs(rows[offset : offset + limit]),
                "offset": offset,
                "limit": limit,
                "total": len(rows),
                "channel": "source",
            }
        items = store.get_publications(
            lab_id=lab_id,
            source=source,
            pub_type=pub_type,
            only_new=only_new,
            since=since,
            until=until,
            limit=limit,
            offset=offset,
        )
        return {
            "items": _with_labs(items),
            "offset": offset,
            "limit": limit,
            "channel": "source",
        }

    @app.get("/api/checks/sites")
    def checks_sites(status: Optional[str] = None, country: Optional[str] = None, limit: int = 10000):
        labs = store.get_nodes(type=NodeType.LAB, country=country, limit=max(1, min(limit, 20000)))
        rows = []
        for l in labs:
            st = l.data.get("site_status") or "не проверен"
            if status and st != status:
                continue
            if not l.data.get("website"):
                continue
            rows.append(
                {
                    "id": l.id,
                    "label": l.label,
                    "country": l.data.get("country"),
                    "website": l.data.get("website"),
                    "site_status": st,
                    "final_url": l.data.get("final_url"),
                    "status_code": l.data.get("status_code"),
                    "content_match": l.data.get("content_match"),
                    "site_error": l.data.get("site_error"),
                }
            )
        return rows

    @app.get("/api/checks/leaders")
    def checks_leaders(only_moved: bool = False, limit: int = 10000):
        # The limit counts leaders; harvested authors are read too, then dropped.
        people = store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
        cap = max(1, min(limit, 20000))
        rows = []
        for p in people:
            if len(rows) >= cap:
                break
            if p.data.get("source") in ("hci-topic", "arxiv") and p.data.get("role") == "автор":
                continue
            if only_moved and not p.data.get("possibly_moved"):
                continue
            rows.append(
                {
                    "id": p.id,
                    "label": p.label,
                    "openalex_id": p.data.get("openalex_id"),
                    "confidence": p.data.get("openalex_confidence"),
                    "orcid": p.data.get("orcid"),
                    "works_count": p.data.get("works_count"),
                    "cited_by_count": p.data.get("cited_by_count"),
                    "last_affiliation": p.data.get("last_affiliation"),
                    "possibly_moved": p.data.get("possibly_moved"),
                    "photo": published_photo(p.data.get("photo") or ""),
                    "labs": p.data.get("labs") or [],
                    "status": p.data.get("openalex_status"),
                }
            )
        return rows

    @app.get("/api/checks/duplicates")
    def checks_duplicates():
        return store.get_findings(enricher="dupes")

    @app.get("/api/checks/osint")
    def checks_osint(limit: int = 2000):
        enrichers = (
            "osint_contacts",
            "osint_socials",
            "osint_gravatar",
            "osint_whois",
            "osint_hudsonrock",
            "osint_breaches",
        )
        rows = []
        for en in enrichers:
            rows.extend(store.get_findings(enricher=en))
        # prefer hits first
        rows.sort(
            key=lambda r: (
                0 if "hit" in (r.get("kind") or "") else 1,
                r.get("created_at") or "",
            )
        )
        return rows[:limit]

    @app.get("/api/countries")
    def countries():
        rows = []
        for row in store.stats()["countries"]:
            name = (row.get("country") or "").strip()
            rows.append({"country": name or "Без страны", "count": row.get("count")})
        return rows

    @app.get("/api/topics")
    def topics_catalog():
        from hci_osint.topics import HCI_TAGS, TAG_COLORS, TAG_LABELS_RU

        return {
            "tags": list(HCI_TAGS),
            "labels_ru": TAG_LABELS_RU,
            "colors": TAG_COLORS,
        }

    @app.get("/api/topic-library")
    def topic_library():
        from hci_osint.topic_library import load_topic_library

        if getattr(app.state, "topic_library", None) is None:
            app.state.topic_library = load_topic_library(store)
        return app.state.topic_library

    @app.get("/api/books")
    def books():
        from hci_osint.enrichers.books_openalex import load_books

        return load_books()

    @app.get("/api/arxiv")
    def arxiv():
        return _arxiv_ready()

    @app.get("/api/arxiv/abstracts")
    def arxiv_abstracts(page: int = 1):
        if page < 1:
            return {}
        root = Path(__file__).resolve().parents[2] / "docs" / "data"
        rel = None
        manifest_path = root / "manifest.json"
        if manifest_path.is_file():
            try:
                listed = json.loads(manifest_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                listed = {}
            rel = ((listed.get("files") or {}).get("arxiv_abs") or {}).get(str(page))
        path = root / rel if isinstance(rel, str) else root / "arxiv-abs" / f"{page}.json"
        if not path.is_file():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    @app.get("/api/arxiv/coverage")
    def arxiv_coverage():
        from hci_osint.export.snapshot import _read_merged

        cached = getattr(app.state, "arxiv_coverage", None)
        if cached is not None:
            return cached
        root = Path(__file__).resolve().parents[2] / "docs" / "data"
        try:
            listed = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            listed = {}
        blob = _read_merged(root, (listed.get("files") or {}).get("arxiv_coverage"))
        app.state.arxiv_coverage = json.loads(blob) if blob else {}
        return app.state.arxiv_coverage

    @app.get("/api/journals")
    def journals():
        path = Path(__file__).resolve().parents[2] / "docs" / "data" / "journals.json"
        if not path.exists():
            return {"count": 0, "journals": []}
        return json.loads(path.read_text(encoding="utf-8"))

    @app.get("/api/journals/works")
    def journal_works(rank: int):
        path = (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "data"
            / "journal-works"
            / f"{rank}.json"
        )
        if not path.exists():
            raise HTTPException(404, "not harvested")
        return json.loads(path.read_text(encoding="utf-8"))

    @app.post("/api/enrich")
    async def enrich(request: Request, background: BackgroundTasks):
        body = await request.json()
        enricher_name = body.get("enricher")
        enrichers = body.get("enrichers")
        node_id = body.get("node_id")
        if enricher_name == "refresh" or enrichers == "refresh":
            enrichers = ["pubs_feeds", "links"]
        if enricher_name and not enrichers:
            enrichers = [enricher_name]
        if not enrichers:
            raise HTTPException(400, "enricher required")
        job_id = f"{'+'.join(enrichers)}:{node_id or '*'}:{datetime_id()}"
        _jobs[job_id] = {"status": "queued", "enricher": enrichers}

        def progress(msg, done, total):
            _broadcast(
                {
                    "type": "progress",
                    "job_id": job_id,
                    "message": msg,
                    "done": done,
                    "total": total,
                }
            )

        async def run_job():
            from datetime import datetime

            from hci_osint.enrichers import get_enricher

            _jobs[job_id]["status"] = "running"
            _broadcast({"type": "job", "job_id": job_id, "status": "running"})
            try:
                nodes = None
                if node_id:
                    n = store.get_node(node_id)
                    if not n:
                        raise RuntimeError("node not found")
                    nodes = [n]
                total_findings = 0
                for name in enrichers:
                    cls = get_enricher(name)
                    enricher = cls(store, progress=progress)
                    findings = await enricher.run(nodes)
                    total_findings += len(findings or [])
                store.set_meta("last_feed", datetime.utcnow().isoformat())
                store.set_meta("last_run", datetime.utcnow().isoformat())
                _jobs[job_id] = {
                    "status": "done",
                    "findings": total_findings,
                    "enricher": enrichers,
                }
                _broadcast(
                    {
                        "type": "job",
                        "job_id": job_id,
                        "status": "done",
                        "findings": total_findings,
                        "node_id": node_id,
                        "refresh": True,
                    }
                )
            except Exception as e:
                _jobs[job_id] = {"status": "error", "error": str(e)}
                _broadcast(
                    {"type": "job", "job_id": job_id, "status": "error", "error": str(e)}
                )

        background.add_task(run_job)
        return {"job_id": job_id, "enrichers": enrichers}

    @app.get("/api/events")
    async def events():
        q: asyncio.Queue = asyncio.Queue()
        _subscribers.append(q)

        async def gen():
            try:
                yield f"data: {json.dumps({'type': 'hello'})}\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(q.get(), timeout=25)
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    except asyncio.TimeoutError:
                        yield f"data: {json.dumps({'type': 'ping'})}\n\n"
            finally:
                if q in _subscribers:
                    _subscribers.remove(q)

        return StreamingResponse(gen(), media_type="text/event-stream")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def datetime_id() -> str:
    from datetime import datetime

    return datetime.utcnow().strftime("%H%M%S%f")
