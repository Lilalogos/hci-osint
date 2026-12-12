"""Build a static GitHub Pages snapshot of the browser UI."""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from hci_osint.store import Store
from hci_osint.types import NodeType

STATIC = Path(__file__).resolve().parents[1] / "web" / "static"
PUB_PART_BYTES = 18_000_000


def _dump(path: Path, obj) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def _slim_pub(row: dict) -> dict:
    data = row.get("data") or {}
    abstract = data.get("abstract") or data.get("summary") or data.get("description") or ""
    authors = row.get("authors") or ""
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "authors": authors[:400],
        "venue": (row.get("venue") or "")[:180],
        "pub_type": row.get("pub_type") or "",
        "published": row.get("published") or "",
        "doi": row.get("doi") or "",
        "url": row.get("url") or "",
        "sources": row.get("sources") or [],
        "lab_ids": row.get("lab_ids") or [],
        "country": row.get("country") or "",
        "is_new": bool(row.get("is_new")),
        "abstract": str(abstract)[:500],
    }


def _copy_ui(out: Path) -> None:
    static_out = out / "static"
    if static_out.exists():
        shutil.rmtree(static_out)
    shutil.copytree(
        STATIC,
        static_out,
        ignore=shutil.ignore_patterns("__pycache__", "*.py", "shell.html"),
    )
    (static_out / "index.html").unlink(missing_ok=True)
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/', 'href="static/')
    html = html.replace('src="/static/', 'src="static/')
    html = html.replace('href="/network"', 'href="static/network/index.html"')
    version = "1"
    token = "app.js?v="
    at = html.find(token)
    if at != -1:
        version = html[at + len(token):].split('"', 1)[0]
    needle = '<script defer src="static/app.js'
    if needle not in html:
        needle = '<script src="static/app.js'
    html = html.replace(
        needle,
        f'<script defer src="static/pages-api.js?v={version}"></script>\n  <script defer src="static/app.js',
        1,
    )
    (out / "index.html").write_text(html, encoding="utf-8")

    shell_src = STATIC / "shell.html"
    if shell_src.exists():
        (out / "shell.html").write_text(shell_src.read_text(encoding="utf-8"), encoding="utf-8")

    net = static_out / "network" / "index.html"
    net_html = net.read_text(encoding="utf-8")
    net_html = net_html.replace('href="/static/network/', 'href="')
    net_html = net_html.replace('src="/static/network/', 'src="')
    net_html = net_html.replace('src="/static/vendor/', 'src="../vendor/')
    net_html = net_html.replace('href="/"', 'href="../../index.html"')
    net.write_text(net_html, encoding="utf-8")

    net_js = static_out / "network" / "network.js"
    js = net_js.read_text(encoding="utf-8")
    js = js.replace(
        'const DATA_URL = "/static/network/data/sample.json";',
        'const DATA_URL = "data/sample.json";',
    )
    net_js.write_text(js, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")


def export_pages(store: Store, out: Path) -> dict:
    """Write a GitHub Pages site (docs/) that serves the UI from JSON snapshots."""
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    data = out / "data"
    data.mkdir()

    from hci_osint.topics import HCI_TAGS, TAG_COLORS, TAG_LABELS_RU
    from hci_osint.web.server import _community_graph

    print("UI…", flush=True)
    _copy_ui(out)

    print("nodes, edges, findings…", flush=True)
    nodes = []
    for n in store.get_nodes(limit=100_000):
        nodes.append(
            {
                "id": n.id,
                "type": n.type.value,
                "label": n.label,
                "data": n.data,
            }
        )
    nodes.sort(key=lambda n: (n["label"] or "").lower())
    sizes = {"nodes.json": _dump(data / "nodes.json", nodes)}

    edges = []
    with store.connect() as conn:
        for r in conn.execute("SELECT * FROM edges"):
            try:
                edata = json.loads(r["data"] or "{}")
            except Exception:
                edata = {}
            edges.append(
                {
                    "id": r["id"],
                    "source": r["source"],
                    "target": r["target"],
                    "type": r["type"],
                    "label": r["label"] or "",
                    "data": edata,
                }
            )
    sizes["edges.json"] = _dump(data / "edges.json", edges)

    grouped: dict[str, list] = {}
    for f in store.get_findings():
        grouped.setdefault(f["node_id"], []).append(
            {
                "node_id": f["node_id"],
                "enricher": f["enricher"],
                "kind": f["kind"],
                "value": f["value"],
                "confidence": f["confidence"],
                "source": f.get("source") or "",
                "data": f.get("data") or {},
                "created_at": f.get("created_at") or "",
            }
        )
    sizes["findings.json"] = _dump(data / "findings.json", grouped)

    print("publications…", flush=True)
    pubs = [_slim_pub(p) for p in store.get_publications(limit=100_000)]
    pubs.sort(key=lambda p: p.get("published") or "", reverse=True)
    parts: list[str] = []
    chunk: list[dict] = []
    chunk_bytes = 2
    part_i = 0

    def flush_part() -> None:
        nonlocal chunk, chunk_bytes, part_i
        if not chunk:
            return
        name = f"pubs-{part_i}.json"
        sizes[name] = _dump(data / name, chunk)
        parts.append(name)
        part_i += 1
        chunk = []
        chunk_bytes = 2

    for pub in pubs:
        raw = json.dumps(pub, ensure_ascii=False, separators=(",", ":"))
        if chunk and chunk_bytes + len(raw) > PUB_PART_BYTES:
            flush_part()
        chunk.append(pub)
        chunk_bytes += len(raw) + 1
    flush_part()

    print("map…", flush=True)
    from hci_osint.geo import resolve_coords

    map_items = []
    missing = 0
    labs = [n for n in nodes if n["type"] == "Lab"]
    for lab in labs:
        city = (lab["data"].get("city") or "")
        country = (lab["data"].get("country") or "")
        coords = resolve_coords(city, country, allow_network=False)
        if not coords:
            missing += 1
            continue
        d = lab["data"]
        map_items.append(
            {
                "id": lab["id"],
                "type": "Lab",
                "label": lab["label"],
                "lat": coords["lat"],
                "lon": coords["lon"],
                "geo_source": coords.get("source"),
                "data": {
                    "country": d.get("country"),
                    "city": d.get("city"),
                    "level": d.get("level"),
                    "site_status": d.get("site_status"),
                    "organization": d.get("organization"),
                    "website": d.get("website"),
                    "topic": d.get("topic"),
                    "openalex_id": d.get("openalex_id"),
                    "possibly_moved": d.get("possibly_moved"),
                    "pub_count_12m": d.get("pub_count_12m"),
                },
            }
        )
    sizes["map.json"] = _dump(
        data / "map.json",
        {"items": map_items, "missing": missing, "total": len(labs)},
    )

    print("graphs…", flush=True)
    graphs: dict[str, str] = {}
    countries = []
    seen_c = set()
    for lab in labs:
        c = (lab["data"].get("country") or "").strip()
        if c and c not in seen_c:
            seen_c.add(c)
            countries.append(c)

    def write_graph(key: str, filename: str, lab_nodes) -> None:
        # Rebuild Node objects the community graph expects
        from hci_osint.types import Node

        typed = [
            Node(id=n["id"], type=NodeType.LAB, label=n["label"], data=dict(n["data"]))
            for n in lab_nodes
        ]
        payload = _community_graph(store, typed, scope="core", projection="web")
        rel = f"graphs/{filename}"
        sizes[rel] = _dump(data / rel, payload)
        graphs[key] = rel
        print(f"  {key}: labs={len(typed)} nodes={len(payload['nodes'])} edges={len(payload['edges'])}", flush=True)

    write_graph("all", "all.json", labs)
    for i, country in enumerate(sorted(countries)):
        subset = [n for n in labs if (n["data"].get("country") or "") == country]
        write_graph(country, f"{i:03d}.json", subset)

    stats = store.stats()
    topics = {
        "tags": list(HCI_TAGS),
        "labels_ru": TAG_LABELS_RU,
        "colors": TAG_COLORS,
    }
    sizes["meta.json"] = _dump(data / "meta.json", {"stats": stats, "topics": topics})
    manifest = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "graphs": graphs,
        "pubs": parts,
        "map_missing": missing,
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "publications": len(pubs),
            "labs_mapped": len(map_items),
        },
    }
    sizes["manifest.json"] = _dump(data / "manifest.json", manifest)
    total = sum(sizes.values())
    print(f"wrote {out}  json={total/1e6:.1f} MB  files={len(sizes)}", flush=True)
    return {"out": str(out), "bytes": total, "files": sizes, "manifest": manifest}


def refresh_pages_data(store: Store, out: Path) -> dict:
    """Rewrite the Pages data files from the database without deleting books or the UI."""
    out = Path(out)
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    from hci_osint.topics import HCI_TAGS, TAG_COLORS, TAG_LABELS_RU
    from hci_osint.topic_library import build_topic_library
    from hci_osint.types import Node
    from hci_osint.web.server import _community_graph

    print("nodes, edges…", flush=True)
    nodes = [
        {"id": n.id, "type": n.type.value, "label": n.label, "data": n.data}
        for n in store.get_nodes(limit=100_000)
    ]
    nodes.sort(key=lambda n: (n["label"] or "").lower())
    _dump(data / "nodes.json", nodes)
    edges = []
    with store.connect() as conn:
        for row in conn.execute("SELECT * FROM edges"):
            try:
                edata = json.loads(row["data"] or "{}")
            except json.JSONDecodeError:
                edata = {}
            edges.append(
                {
                    "id": row["id"],
                    "source": row["source"],
                    "target": row["target"],
                    "type": row["type"],
                    "label": row["label"] or "",
                    "data": edata,
                }
            )
    _dump(data / "edges.json", edges)

    print("publications…", flush=True)
    pubs = [_slim_pub(p) for p in store.get_publications(limit=200_000)]
    pubs.sort(key=lambda p: p.get("published") or "", reverse=True)
    parts: list[str] = []
    chunk: list[dict] = []
    chunk_bytes = 2
    part_i = 0

    def flush_part() -> None:
        nonlocal chunk, chunk_bytes, part_i
        if not chunk:
            return
        name = f"pubs-{part_i}.json"
        _dump(data / name, chunk)
        parts.append(name)
        part_i += 1
        chunk = []
        chunk_bytes = 2

    for pub in pubs:
        raw = json.dumps(pub, ensure_ascii=False, separators=(",", ":"))
        if chunk and chunk_bytes + len(raw) > PUB_PART_BYTES:
            flush_part()
        chunk.append(pub)
        chunk_bytes += len(raw) + 1
    flush_part()
    for stale in data.glob("pubs-*.json"):
        if stale.name not in parts:
            stale.unlink()

    print("map…", flush=True)
    from hci_osint.geo import resolve_coords

    map_items = []
    missing = 0
    labs = [n for n in nodes if n["type"] == "Lab"]
    for lab in labs:
        coords = resolve_coords(lab["data"].get("city") or "", lab["data"].get("country") or "", allow_network=False)
        if not coords:
            missing += 1
            continue
        d = lab["data"]
        map_items.append(
            {
                "id": lab["id"],
                "type": "Lab",
                "label": lab["label"],
                "lat": coords["lat"],
                "lon": coords["lon"],
                "geo_source": coords.get("source"),
                "data": {
                    "country": d.get("country"),
                    "city": d.get("city"),
                    "level": d.get("level"),
                    "site_status": d.get("site_status"),
                    "organization": d.get("organization"),
                    "website": d.get("website"),
                    "topic": d.get("topic"),
                    "openalex_id": d.get("openalex_id"),
                    "possibly_moved": d.get("possibly_moved"),
                    "pub_count_12m": d.get("pub_count_12m"),
                },
            }
        )
    _dump(data / "map.json", {"items": map_items, "missing": missing, "total": len(labs)})

    print("graphs…", flush=True)
    manifest_path = data / "manifest.json"
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    graphs: dict[str, str] = dict(previous.get("graphs") or {})
    used = set(graphs.values())

    def write_graph(key: str, filename: str, lab_nodes) -> None:
        typed = [
            Node(id=n["id"], type=NodeType.LAB, label=n["label"], data=dict(n["data"]))
            for n in lab_nodes
        ]
        payload = _community_graph(store, typed, scope="core", projection="web")
        _dump(data / "graphs" / filename, payload)
        graphs[key] = f"graphs/{filename}"
        print(f"  {key}: labs={len(typed)} nodes={len(payload['nodes'])}", flush=True)

    write_graph("all", "all.json", labs)
    countries = sorted({(lab["data"].get("country") or "").strip() for lab in labs if (lab["data"].get("country") or "").strip()})
    next_i = 0
    for country in countries:
        rel = graphs.get(country)
        if not rel:
            while f"graphs/{next_i:03d}.json" in used:
                next_i += 1
            rel = f"graphs/{next_i:03d}.json"
            used.add(rel)
            next_i += 1
        filename = rel.split("/")[-1]
        subset = [n for n in labs if (n["data"].get("country") or "") == country]
        write_graph(country, filename, subset)

    print("topics, photos…", flush=True)
    _dump(data / "topic-library.json", build_topic_library(store))
    photos = {
        n["id"]: n["data"]["photo"]
        for n in nodes
        if n["type"] in ("Individual", "Organization", "Lab") and n["data"].get("photo")
    }
    _dump(data / "photos.json", photos)
    stats = store.stats()
    _dump(
        data / "meta.json",
        {"stats": stats, "topics": {"tags": list(HCI_TAGS), "labels_ru": TAG_LABELS_RU, "colors": TAG_COLORS}},
    )
    manifest = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "graphs": graphs,
        "pubs": parts,
        "map_missing": missing,
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "publications": len(pubs),
            "labs_mapped": len(map_items),
        },
    }
    _dump(data / "manifest.json", manifest)
    print(
        f"refreshed {out}  nodes={len(nodes)} pubs={len(pubs)} labs={len(labs)} photos={len(photos)}",
        flush=True,
    )
    return manifest
