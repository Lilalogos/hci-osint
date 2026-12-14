"""One writer for the GitHub Pages data files.

export_pages and refresh_pages_data both call write_pages_data so the two
paths cannot drift apart.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from hci_osint.feed_countries import BLANK, country_code, country_feed, countries_of_labs, split_country

MAX_FILE = 1_800_000
NODE_TARGET = 180_000
CARD_BUDGET = 200_000
FEED_PAGE = 40
CARD_PUBS = 12
OSINT_CAP = 2000
SEARCH_NODE_BUDGET = 1_600_000
SEARCH_PUB_BUDGET = 1_200_000

_AGGREGATORS = {
    "habr.com",
    "medium.com",
    "vc.ru",
    "dzen.ru",
    "news.ycombinator.com",
    "reddit.com",
    "telegraph.ph",
}
_OSINT = (
    "osint_contacts",
    "osint_socials",
    "osint_gravatar",
    "osint_whois",
    "osint_hudsonrock",
    "osint_breaches",
)
_NEIGHBOR_KEYS = (
    "country",
    "level",
    "site_status",
    "organization",
    "openalex_id",
    "possibly_moved",
    "pub_count_12m",
)
_OWNED_DIRS = (
    "graphs",
    "nodes",
    "neighbors",
    "feed",
    "lab-pubs",
    "search",
    "search-index",
    "pub-index",
    "pubs",
    "suggest",
    "arxiv",
    "arxiv-search",
    "topic-library",
    "journal-works",
    "arxiv-abs",
    "graph-photos",
)
_OWNED_ROOT = (
    "nodes.json",
    "edges.json",
    "findings.json",
    "pub-index.json",
    "suggest-nodes.json",
    "labs-lite.json",
    "leaders-lite.json",
    "lab-labels.json",
    "arxiv-index.json",
    "books.json",
    "journals.json",
    "sighci-topics.json",
    "topic-library.json",
    "map.json",
    "meta.json",
    "photos.json",
    "manifest.json",
    "search-index.json",
    "nodes-index.json",
    "lab-pubs-index.json",
    "neighbors-index.json",
    "labs.json",
    "sites.json",
    "leaders.json",
)


def _dumps(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _loads(blob: bytes):
    return json.loads(blob.decode("utf-8"))


def _rewrite_paths(obj, mapping: dict):
    if not mapping:
        return obj
    if isinstance(obj, str):
        return mapping.get(obj, obj)
    if isinstance(obj, list):
        return [_rewrite_paths(value, mapping) for value in obj]
    if isinstance(obj, dict):
        return {key: _rewrite_paths(value, mapping) for key, value in obj.items()}
    return obj


def fold(value) -> str:
    raw = unicodedata.normalize("NFKD", value or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return raw.lower().replace("ё", "е")


def _hashed(logical: str, body: bytes) -> str:
    digest = hashlib.sha256(body).hexdigest()[:8]
    path = Path(logical)
    return str(path.with_name(f"{path.stem}.{digest}{path.suffix}"))


def _host(url: str) -> str:
    host = (urlparse(url or "").netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _aggregator(url: str) -> bool:
    host = _host(url)
    if not host:
        return False
    return any(host == name or host.endswith("." + name) for name in _AGGREGATORS)


def _shard_key(node_id: str, width: int) -> str:
    part = node_id.split(":", 1)[1] if ":" in node_id else node_id
    return (part[:width] or "##").lower()


def _walk_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for value in obj.values():
            yield from _walk_strings(value)
    elif isinstance(obj, list):
        for value in obj:
            yield from _walk_strings(value)


class Writer:
    def __init__(self, data: Path):
        self.data = data
        self.files: dict[str, str] = {}

    def write(self, logical: str, obj, limit: int = 2_000_000) -> str:
        body = _dumps(obj)
        return self.write_bytes(logical, body, limit=limit)

    def write_bytes(self, logical: str, body: bytes, limit: int = 2_000_000) -> str:
        if len(body) > limit:
            raise RuntimeError(f"{logical} is {len(body)} bytes")
        rel = _hashed(logical, body)
        path = self.data / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        self.files[logical] = rel
        return rel


def _write_capped(writer: Writer, stem: str, obj) -> str | list:
    """Write obj, splitting list fields when the JSON would pass 1.8 MB."""
    if len(_dumps(obj)) <= MAX_FILE:
        return writer.write(f"{stem}.json", obj)
    if isinstance(obj, list):
        obj = {"items": obj}
        list_keys = ["items"]
        scalars: dict = {}
    elif isinstance(obj, dict):
        scalars = {k: v for k, v in obj.items() if not isinstance(v, list)}
        list_keys = [k for k, v in obj.items() if isinstance(v, list)]
    else:
        return writer.write(f"{stem}.json", obj)
    parts: list[dict] = []
    current_lists = {k: [] for k in list_keys}
    current_scalars = dict(scalars)
    size = len(_dumps(current_scalars)) + 20

    def flush() -> None:
        part = dict(current_scalars)
        part.update({k: list(v) for k, v in current_lists.items()})
        parts.append(part)
        for key in current_lists:
            current_lists[key] = []

    for key in list_keys:
        for item in obj[key]:
            piece = len(_dumps(item)) + len(key) + 8
            if size + piece > MAX_FILE and any(current_lists.values()):
                flush()
                current_scalars = {}
                size = 20
            current_lists[key].append(item)
            size += piece
    if any(current_lists.values()) or not parts:
        flush()
    refs = []
    for i, part in enumerate(parts):
        refs.append(writer.write(f"{stem}-{i}.json", part))
    return refs[0] if len(refs) == 1 else refs


# Stop words mirrored from pages-api.js suggestShardKeys.
_STOP = {
    "university", "institute", "department", "center", "centre", "laboratory", "lab",
    "school", "college", "faculty", "research", "the", "and", "for", "of", "in", "at",
    "to", "de", "di", "und", "der", "des", "la", "le", "и", "для", "по", "из", "на",
    "лаборатория", "институт", "университет", "центр", "кафедра", "группа", "dept",
    "group", "team", "studio", "company", "inc", "ltd", "llc", "gmbh", "technology",
    "science", "computer", "engineering",
}


def _index_keys(text: str, prefix: int) -> set[str]:
    tokens = re.findall(r"[a-z0-9\u0400-\u04ff]{2,}", fold(text))
    keys = set()
    for tok in tokens:
        if tok in _STOP:
            if len(tok) >= 4:
                keys.add(tok[:4])
        elif len(tok) >= 2:
            keys.add(tok[:prefix])
    if not keys and text:
        keys.add((fold(text)[:prefix] or "##"))
    return keys


def _index_ref(writer: Writer, stem: str, mapping: dict) -> str | dict:
    """One file when the map is small, otherwise a file per first character."""
    if len(_dumps(mapping)) <= 60_000:
        return writer.write(f"{stem}.json", mapping)
    slices: dict[str, dict] = defaultdict(dict)
    for key, rel in mapping.items():
        slices[(key[:1] or "#")][key] = rel
    return {part: writer.write(f"{stem}/{part}.json", body) for part, body in sorted(slices.items())}


def _search_row(row: dict) -> dict:
    """Keep hay and titleFold. The worker scores those fields and does not rebuild them."""
    item = {k: v for k, v in row.items() if v not in ("", None, False)}
    if row.get("sighci"):
        item["sighci"] = True
    return item


SHARD_BUNDLE = 150_000


def _write_bundled(writer: Writer, stem: str, buckets: dict) -> dict:
    """Write each prefix shard, packing small neighbours into one shared file.

    Cloudflare Pages caps a free deployment at 20,000 files, and most prefix
    shards are a few rows. The worker drops repeated ids and checks every
    word, so rows from a neighbouring prefix never show up as false hits.
    """
    shards: dict[str, str | list] = {}
    group: list[str] = []
    rows: list = []
    seen: set = set()
    size = 0
    index = 0

    def flush() -> None:
        nonlocal group, rows, seen, size, index
        if not group:
            return
        rel = writer.write(f"{stem}/b{index:04d}.json", rows)
        for key in group:
            shards[key] = rel
        index += 1
        group, rows, seen, size = [], [], set(), 0

    for key, part in sorted(buckets.items()):
        body = len(_dumps(part))
        if body > SHARD_BUNDLE:
            shards[key] = _write_capped(writer, f"{stem}/{key}", part)
            continue
        if size and size + body > SHARD_BUNDLE:
            flush()
        group.append(key)
        for item in part:
            item_id = item.get("id")
            if item_id in seen:
                continue
            seen.add(item_id)
            rows.append(item)
        size += body
    flush()
    return shards


def _write_index(writer: Writer, rows: list, stem: str, budget: int) -> dict:
    slim = [_search_row(row) for row in rows]
    raw = len(_dumps(slim))
    print(f"  {stem} rows={len(slim)} slim={raw/1024:.0f} KB", flush=True)
    if raw <= budget:
        return {"file": writer.write(f"{stem}.json", slim)}
    prefix = 2
    shards: dict[str, str | list] = {}
    while prefix <= 3:
        buckets: dict[str, list] = defaultdict(list)
        seen: dict[str, set] = defaultdict(set)
        for row, item in zip(rows, slim):
            hay = row.get("hay") or row.get("label") or row.get("title") or ""
            for key in _index_keys(hay, prefix):
                if row.get("id") in seen[key]:
                    continue
                seen[key].add(row.get("id"))
                buckets[key].append(item)
        heaviest = max((len(_dumps(part)) for part in buckets.values()), default=0)
        print(f"  {stem} prefix={prefix} shards={len(buckets)} heaviest={heaviest/1024:.0f} KB", flush=True)
        # Leave room for the matching name shard and the topic list inside 3 MB.
        if heaviest <= 1_400_000 or prefix == 3:
            shards = _write_bundled(writer, stem, buckets)
            break
        prefix += 1
    return {"shards": writer.write(f"{stem}-map.json", shards), "prefix": prefix}


def _merge_json(parts: list) -> dict | list:
    if parts and all(isinstance(part, list) for part in parts):
        rows: list = []
        for part in parts:
            rows.extend(part)
        return rows
    out: dict = {}
    rows: list = []
    for part in parts:
        if isinstance(part, list):
            rows.extend(part)
            continue
        if not isinstance(part, dict):
            continue
        for key, value in part.items():
            if isinstance(value, list):
                out.setdefault(key, []).extend(value)
            elif key not in out:
                out[key] = value
    if rows:
        out.setdefault("items", []).extend(rows)
    return out


def _read_merged(data: Path, rel) -> bytes | None:
    refs = rel if isinstance(rel, list) else [rel] if isinstance(rel, str) else []
    blobs = []
    for item in refs:
        path = data / item if isinstance(item, str) else None
        if path is not None and path.is_file():
            blobs.append(path.read_bytes())
    if not blobs:
        return None
    if len(blobs) == 1:
        return blobs[0]
    return _dumps(_merge_json([json.loads(blob.decode("utf-8")) for blob in blobs]))


def capture_state(data: Path) -> dict:
    """Read positions and auxiliary JSON before generated files are replaced."""
    state: dict = {"positions": {}, "graph_names": {}, "blobs": {}, "dirs": {}}
    if not data.exists():
        return state
    old = {}
    man_path = data / "manifest.json"
    if man_path.exists():
        try:
            old = json.loads(man_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            old = {}
    state["old"] = old
    files = old.get("files") or {}
    for country, rel in (old.get("graphs") or {}).items():
        if country == "all":
            continue
        stem = Path(str(rel)).name.split(".")[0]
        if stem:
            state["graph_names"][country] = stem
    graph_dir = data / "graphs"
    paths = list(graph_dir.glob("*.json")) if graph_dir.exists() else []
    for rel in _walk_strings(old.get("graphs") or {}):
        candidate = data / rel
        if candidate.is_file():
            paths.append(candidate)
    seen = set()
    for path in paths:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        from hci_osint.export.graph_pack import expand_graph

        payload = expand_graph(payload)
        for node in payload.get("nodes") or []:
            xy = node.get("data") or {}
            if isinstance(xy.get("x"), (int, float)) and isinstance(xy.get("y"), (int, float)):
                state["positions"][node["id"]] = (float(xy["x"]), float(xy["y"]))

    def take(key: str, *names: str) -> None:
        rel = files.get(key)
        merged = _read_merged(data, rel)
        if merged is not None:
            state["blobs"][key] = merged
            return
        for name in names:
            plain = data / name
            if plain.is_file():
                state["blobs"][key] = plain.read_bytes()
                return

    take("books", "books.json")
    take("journals", "journals.json")
    take("topics", "sighci-topics.json")
    take("topic_library", "topic-library.json")
    take("arxiv", "arxiv-index.json")
    take("arxiv_coverage")

    def take_dir(key: str, folder: str) -> None:
        found = {}
        mapped = files.get(key)
        if isinstance(mapped, dict):
            for name, rel in mapped.items():
                merged = _read_merged(data, rel)
                if merged is not None:
                    found[str(name)] = merged
        folder_path = data / folder
        if folder_path.is_dir():
            for path in folder_path.glob("*.json"):
                stem = path.name.split(".")[0]
                found.setdefault(stem, path.read_bytes())
        if found:
            state["dirs"][key] = found

    take_dir("journal_works", "journal-works")
    take_dir("arxiv_abs", "arxiv-abs")
    return state


def _wipe(data: Path, old: dict) -> None:
    for rel in _walk_strings(old):
        if not rel.endswith(".json"):
            continue
        path = data / rel
        if path.is_file():
            path.unlink()
    for name in _OWNED_ROOT:
        path = data / name
        if path.is_file():
            path.unlink()
    for path in data.glob("pubs-*.json"):
        path.unlink()
    for name in _OWNED_DIRS:
        folder = data / name
        if folder.is_dir():
            shutil.rmtree(folder)


def _slim_pub(row: dict) -> dict:
    data = row.get("data") or {}
    abstract = data.get("abstract") or row.get("abstract") or data.get("summary") or ""
    return {
        "id": row.get("id"),
        "title": row.get("title") or "",
        "authors": (row.get("authors") or "")[:400],
        "venue": (row.get("venue") or "")[:180],
        "pub_type": row.get("pub_type") or "",
        "published": (row.get("published") or "")[:10],
        "doi": row.get("doi") or "",
        "url": row.get("url") or "",
        "sources": row.get("sources") or [],
        "lab_ids": row.get("lab_ids") or [],
        "country": row.get("country") or "",
        "is_new": bool(row.get("is_new")),
        "abstract": str(abstract)[:500],
    }


def _finding(row: dict) -> dict:
    return {
        "node_id": row.get("node_id"),
        "enricher": row.get("enricher"),
        "kind": row.get("kind"),
        "value": row.get("value"),
        "confidence": row.get("confidence") or 0,
        "source": row.get("source") or "",
        "data": row.get("data") or {},
        "created_at": row.get("created_at") or "",
    }


def _site_pools(pubs: list[dict], until: str) -> tuple[list[dict], list[dict]]:
    updates = []
    papers = []
    for pub in pubs:
        if "site_crawl" not in (pub.get("sources") or []):
            continue
        if _aggregator(pub.get("url") or ""):
            continue
        title = (pub.get("title") or "").strip()
        if title.startswith("DOI ") or title.startswith("arXiv "):
            continue
        published = pub.get("published") or ""
        if published and until and published > until:
            continue
        kind = pub.get("pub_type") or ""
        if kind in ("статья", "препринт"):
            papers.append(pub)
        elif published:
            updates.append(pub)
    updates.sort(key=lambda p: p.get("published") or "", reverse=True)
    dated = [p for p in papers if p.get("published")]
    undated = [p for p in papers if not p.get("published")]
    dated.sort(key=lambda p: p.get("published") or "", reverse=True)
    return updates, dated + undated


def _in_years(pub: dict, since: str, papers: bool) -> bool:
    published = pub.get("published") or ""
    if not published:
        return papers
    return published >= since


def _feed_item(pub: dict, labels: dict[str, str]) -> dict:
    return {
        "id": pub.get("id"),
        "title": pub.get("title") or "",
        "authors": pub.get("authors") or "",
        "venue": pub.get("venue") or "",
        "pub_type": pub.get("pub_type") or "",
        "published": pub.get("published") or "",
        "doi": pub.get("doi") or "",
        "url": pub.get("url") or "",
        "country": pub.get("country") or "",
        "countries": list(pub.get("countries") or []),
        "is_new": bool(pub.get("is_new")),
        "abstract": pub.get("abstract") or "",
        "labs": [{"id": lid, "label": labels.get(lid) or lid} for lid in pub.get("lab_ids") or []],
    }


def _card_pub(pub: dict) -> dict:
    return {
        "id": pub.get("id"),
        "title": pub.get("title") or "",
        "authors": (pub.get("authors") or "")[:180],
        "venue": pub.get("venue") or "",
        "pub_type": pub.get("pub_type") or "",
        "published": pub.get("published") or "",
        "doi": pub.get("doi") or "",
        "url": pub.get("url") or "",
    }


def _preview(lists: list[list[dict]], since: str, until: str) -> list[dict]:
    def scan(window: str) -> list[dict]:
        # lists are date-descending; merge the heads
        pointers = [0] * len(lists)
        seen = set()
        out = []
        while len(out) < CARD_PUBS:
            best_i = -1
            best_key = None
            for i, seq in enumerate(lists):
                while pointers[i] < len(seq) and seq[pointers[i]].get("id") in seen:
                    pointers[i] += 1
                if pointers[i] >= len(seq):
                    continue
                published = seq[pointers[i]].get("published") or ""
                key = (0 if published else 1, "" if not published else published)
                # descending date, undated last: invert the date string by sorting later
                if best_i < 0 or (published or "0000") > (best_key or ""):
                    best_i = i
                    best_key = published
            if best_i < 0:
                break
            pub = lists[best_i][pointers[best_i]]
            pointers[best_i] += 1
            seen.add(pub.get("id"))
            published = pub.get("published") or ""
            if window:
                if published and (published < window or (until and published > until)):
                    continue
            out.append(_card_pub(pub))
        return out

    found = scan(since)
    if since and not found:
        found = scan("")
    return found


_GOLDEN = math.pi * (3 - math.sqrt(5))


def _spiral_around(nid: str, anchor: str, placed: dict, children: Counter) -> None:
    k = children[anchor]
    children[anchor] += 1
    radius = 46 + 20 * math.sqrt(k + 1)
    ax, ay = placed[anchor]
    placed[nid] = (ax + radius * math.cos(k * _GOLDEN), ay + radius * math.sin(k * _GOLDEN))


def _layout_component(ids: set[str], adj: dict) -> dict:
    """Lay one detached cluster as a small disk, in breadth-first order."""
    hub = max(ids, key=lambda nid: (sum(1 for other in adj[nid] if other in ids), nid))
    order: list[str] = []
    seen: set[str] = set()
    queue = [hub]
    while queue:
        cur = queue.pop(0)
        if cur in seen or cur not in ids:
            continue
        seen.add(cur)
        order.append(cur)
        queue.extend(sorted(other for other in adj[cur] if other in ids and other not in seen))
    order.extend(sorted(ids - seen))
    local = {}
    for i, nid in enumerate(order):
        dist = 34 * math.sqrt(i)
        local[nid] = (dist * math.cos(i * _GOLDEN), dist * math.sin(i * _GOLDEN))
    return local


def _sprinkle(layouts: list[dict], placed_pts: list[tuple[float, float]]) -> dict:
    """Drop detached clusters into the dense part of the graph, with no shared shape.

    A ring, a grid and a spiral all read as a figure drawn around the core.
    Scattered through the core, the same nodes just make it a little denser.
    """
    if placed_pts:
        xs = sorted(x for x, _ in placed_pts)
        ys = sorted(y for _, y in placed_pts)
        cx, cy = xs[len(xs) // 2], ys[len(ys) // 2]
        reach = sorted(math.hypot(x - cx, y - cy) for x, y in placed_pts)
        reach = reach[int(len(reach) * 0.72)] or 200.0
    else:
        cx = cy = 0.0
        reach = 400.0
    hubs: list[tuple[float, float]] = []
    out: dict[str, tuple[float, float]] = {}
    for i, local in enumerate(sorted(layouts, key=lambda item: -len(item))):
        spot = None
        for attempt in range(16):
            seed = i * 16 + attempt
            u = ((seed * 2246822519) + 3266489917) & 0xFFFFFFFF
            w = ((seed * 3266489917) + 2246822519) & 0xFFFFFFFF
            ang = (u / 0xFFFFFFFF) * 2 * math.pi
            dist = reach * 0.9 * math.sqrt(w / 0xFFFFFFFF)
            cand = (cx + dist * math.cos(ang), cy + dist * math.sin(ang))
            if all(math.hypot(cand[0] - hx, cand[1] - hy) >= 42 for hx, hy in hubs):
                spot = cand
                break
        hx, hy = spot or (cx, cy)
        hubs.append((hx, hy))
        lxs = [px for px, _ in local.values()]
        lys = [py for _, py in local.values()]
        ox = hx - (min(lxs) + max(lxs)) / 2
        oy = hy - (min(lys) + max(lys)) / 2
        for nid, (px, py) in local.items():
            out[nid] = (px + ox, py + oy)
    return out


def _place_new(payload: dict, placed: dict, missing: list[str]) -> None:
    """New nodes sit next to the neighbour they belong to.

    A cluster with no neighbour is scattered through the dense part of the
    graph, so the new nodes do not draw a figure of their own.
    """
    adj: dict[str, list[str]] = defaultdict(list)
    for edge in payload.get("edges") or []:
        adj[edge["source"]].append(edge["target"])
        adj[edge["target"]].append(edge["source"])
    children: Counter = Counter()
    waiting = set(missing)
    while True:
        frontier = sorted(nid for nid in waiting if any(other in placed for other in adj[nid]))
        if not frontier:
            break
        for nid in frontier:
            anchor = max((other for other in adj[nid] if other in placed), key=lambda other: (len(adj[other]), other))
            _spiral_around(nid, anchor, placed, children)
            waiting.discard(nid)
    if not waiting:
        return
    disks = []
    seen: set[str] = set()
    for nid in sorted(waiting):
        if nid in seen:
            continue
        comp: set[str] = set()
        stack = [nid]
        while stack:
            cur = stack.pop()
            if cur in comp or cur not in waiting:
                continue
            comp.add(cur)
            stack.extend(adj[cur])
        seen.update(comp)
        disks.append(_layout_component(comp, adj))
    for nid, (x, y) in _sprinkle(disks, list(placed.values())).items():
        placed[nid] = (x, y)


def _apply_positions(payload: dict, positions: dict, redo: set[str] | None = None) -> None:
    """Keep saved coordinates. Nodes in `redo` are laid out afresh for this graph."""
    nodes = payload.get("nodes") or []
    redo = redo or set()
    placed = {
        node["id"]: positions[node["id"]]
        for node in nodes
        if node["id"] in positions and node["id"] not in redo
    }
    missing = [node["id"] for node in nodes if node["id"] not in placed]
    if missing:
        _place_new(payload, placed, missing)
    for node in nodes:
        data = node.setdefault("data", {})
        x, y = placed[node["id"]]
        data["x"] = int(round(x))
        data["y"] = int(round(y))


def _neighbor(node_id: str, incident: list[dict], by_id: dict) -> dict:
    from hci_osint.utils import fold_same_institutions

    ids = {node_id}
    edges = []
    for edge in incident:
        ids.add(edge["source"])
        ids.add(edge["target"])
        weight = (edge.get("data") or {}).get("weight") or 1
        edges.append(
            {
                "id": edge.get("id") or "",
                "source": edge["source"],
                "target": edge["target"],
                "type": edge.get("type") or "",
                "label": edge.get("label") or "",
                "data": {"weight": weight},
            }
        )
    nodes = []
    for nid in ids:
        node = by_id.get(nid)
        if not node:
            nodes.append({"id": nid, "type": "", "label": nid, "data": {}})
            continue
        data = node.get("data") or {}
        nodes.append(
            {
                "id": nid,
                "type": node.get("type") or "",
                "label": node.get("label") or "",
                "data": {k: data.get(k) for k in _NEIGHBOR_KEYS},
            }
        )
    return fold_same_institutions({"nodes": nodes, "edges": edges})


def write_pages_data(store, data: Path, state: dict | None = None) -> dict:
    from hci_osint.export.graph_pack import pack_graph
    from hci_osint.topics import HCI_TAGS, TAG_COLORS, TAG_LABELS_RU
    from hci_osint.types import Node, NodeType
    from hci_osint.web.server import _community_graph

    state = state or {}
    data = Path(data)
    data.mkdir(parents=True, exist_ok=True)
    old = state.get("old") or {}
    _wipe(data, old)
    writer = Writer(data)
    positions = state.get("positions") or {}
    graph_names = dict(state.get("graph_names") or {})

    print("nodes, edges, findings…", flush=True)
    nodes = [
        {"id": n.id, "type": n.type.value, "label": n.label, "data": dict(n.data or {})}
        for n in store.get_nodes(limit=100_000)
    ]
    nodes.sort(key=lambda n: (n["label"] or "").lower())
    from hci_osint.enrichers.leader_photos import published_photo

    retargeted = 0
    for node in nodes:
        data_n = node.get("data") or {}
        photo = data_n.get("photo")
        if not photo:
            continue
        fixed = published_photo(photo)
        if fixed != photo:
            data_n["photo"] = fixed
            retargeted += 1
    if retargeted:
        print(f"  portraits retargeted to webp: {retargeted}", flush=True)
    by_id = {n["id"]: n for n in nodes}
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
    incident: dict[str, list] = defaultdict(list)
    for edge in edges:
        incident[edge["source"]].append(edge)
        incident[edge["target"]].append(edge)

    grouped: dict[str, list] = defaultdict(list)
    osint = []
    dupes = []
    for row in store.get_findings():
        item = _finding(row)
        grouped[item["node_id"]].append(item)
        if item["enricher"] == "dupes":
            dupes.append(item)
        elif item["enricher"] in _OSINT:
            osint.append(item)
    osint.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    osint.sort(key=lambda r: 0 if "hit" in (r.get("kind") or "") else 1)
    osint = osint[:OSINT_CAP]

    print("publications…", flush=True)
    pubs = [_slim_pub(p) for p in store.get_publications(limit=200_000)]
    lab_countries = {
        node["id"]: split_country((node.get("data") or {}).get("country") or "")
        for node in nodes
        if node["type"] == "Lab"
    }
    for pub in pubs:
        pub["countries"] = countries_of_labs(pub.get("lab_ids") or [], lab_countries)
    pubs.sort(key=lambda p: p.get("published") or "", reverse=True)
    by_lab: dict[str, list] = defaultdict(list)
    for pub in pubs:
        for lid in pub.get("lab_ids") or []:
            by_lab[lid].append(pub)

    today = date.today()
    until = today.isoformat()
    since_5 = (today - timedelta(days=365 * 5)).isoformat()

    print("node shards…", flush=True)
    records = []
    for node in nodes:
        lab_ids = []
        if node["type"] == "Lab":
            lab_ids = [node["id"]]
        elif node["type"] == "Individual":
            lab_ids = list((node.get("data") or {}).get("labs") or [])
            if not lab_ids:
                lab_ids = [
                    edge["target"]
                    for edge in incident.get(node["id"]) or []
                    if edge.get("type") == "LEADS" and edge.get("source") == node["id"]
                ]
        preview = _preview([by_lab.get(lid) or [] for lid in lab_ids], since_5, until) if lab_ids else []
        records.append(
            {
                "id": node["id"],
                "type": node["type"],
                "label": node["label"],
                "data": node.get("data") or {},
                "findings": grouped.get(node["id"]) or [],
                "publications": preview,
            }
        )
    neighbor_of = {
        node["id"]: _neighbor(node["id"], incident.get(node["id"]) or [], by_id) for node in nodes
    }

    def bucket_nodes(width: int) -> dict[str, dict]:
        bags: dict[str, dict] = defaultdict(dict)
        for rec in records:
            bags[_shard_key(rec["id"], width)][rec["id"]] = rec
        return bags

    width = 2
    bags = bucket_nodes(2)
    largest = max((len(_dumps(bag)) for bag in bags.values()), default=0)
    # Wider prefixes shrink a shard. The name map is sliced later, so it must not push the width up.
    while width < 4 and largest > NODE_TARGET:
        width += 1
        bags = bucket_nodes(width)
        largest = max((len(_dumps(bag)) for bag in bags.values()), default=0)
    print(f"  node shards width={width} max={largest/1024:.0f} KB", flush=True)
    node_map = {}
    for key, bag in bags.items():
        node_map[key] = writer.write(f"nodes/{key}.json", bag)

    print("neighbor shards…", flush=True)
    neighbor_width = 2
    neighbor_bags: dict[str, dict] = {}
    while neighbor_width <= 4:
        neighbor_bags = defaultdict(dict)
        for nid, payload in neighbor_of.items():
            neighbor_bags[_shard_key(nid, neighbor_width)][nid] = payload
        biggest = max((len(_dumps(bag)) for bag in neighbor_bags.values()), default=0)
        if biggest <= MAX_FILE or neighbor_width == 4:
            break
        neighbor_width += 1
    neighbor_map = {key: writer.write(f"neighbors/{key}.json", bag) for key, bag in neighbor_bags.items()}
    print(f"  neighbor shards width={neighbor_width} files={len(neighbor_map)}", flush=True)

    print("lab publication shards…", flush=True)
    lab_width = 2
    lab_bags: dict[str, list] = defaultdict(list)
    for pub in pubs:
        item = {
            "id": pub["id"],
            "title": pub["title"],
            "authors": (pub["authors"] or "")[:180],
            "venue": pub["venue"],
            "pub_type": pub["pub_type"],
            "published": pub["published"],
            "doi": pub["doi"],
            "url": pub["url"],
            "lab_ids": pub["lab_ids"],
            "country": pub["country"],
            "is_new": pub["is_new"],
        }
        keys = {_shard_key(lid, lab_width) for lid in pub.get("lab_ids") or []}
        for key in keys:
            lab_bags[key].append(item)
    lab_map = {key: _write_capped(writer, f"lab-pubs/{key}", rows) for key, rows in lab_bags.items()}

    print("search…", flush=True)
    search_rows = []
    for node in nodes:
        if node["type"] not in ("Individual", "Lab", "Organization"):
            continue
        data_n = node.get("data") or {}
        org = data_n.get("organization") or data_n.get("full_name") or ""
        row = {
            "id": node["id"],
            "type": node["type"],
            "label": node.get("label") or "",
            "hay": fold(" ".join(bit for bit in (node.get("label"), data_n.get("name_ru"), org, data_n.get("country")) if bit)),
            "titleFold": fold(node.get("label") or ""),
        }
        if data_n.get("name_ru"):
            row["name_ru"] = data_n["name_ru"]
        if org:
            row["organization"] = org
        if data_n.get("country"):
            row["country"] = data_n["country"]
        if data_n.get("sighci") or data_n.get("source_sighci"):
            row["sighci"] = True
        search_rows.append(row)
    pub_rows = []
    for pub in pubs:
        kind = pub.get("pub_type") or ""
        if kind not in ("статья", "препринт"):
            continue
        title = (pub.get("title") or "").strip()
        if not title or title.startswith("DOI ") or title.startswith("arXiv "):
            continue
        authors_full = pub.get("authors") or ""
        pub_rows.append(
            {
                "id": pub["id"],
                "title": title,
                "title_ru": "",
                "authors": authors_full[:180],
                "published": pub.get("published") or "",
                "url": pub.get("url") or "",
                "pub_type": kind,
                "hay": fold(f"{title} {authors_full}"),
                "_authors": authors_full,
            }
        )
    # title_ru lives on the publication data blob, which _slim_pub dropped.
    # Recover it from the store row's abstract path: get_publications puts it in data.
    # Re-scan once so Russian titles stay searchable.
    with store.connect() as conn:
        ru = {}
        for row in conn.execute("SELECT id, data FROM publications"):
            try:
                blob = json.loads(row["data"] or "{}")
            except json.JSONDecodeError:
                continue
            title_ru = (blob.get("title_ru") or "").strip()
            if title_ru:
                ru[row["id"]] = title_ru
    for row in pub_rows:
        authors_full = row.pop("_authors", "")
        title_ru = ru.get(row["id"]) or ""
        if title_ru:
            row["title_ru"] = title_ru
            row["hay"] = fold(f"{row['title']} {title_ru} {authors_full}")
        row["titleFold"] = fold(f"{row['title']} {title_ru}")
    arxiv_rows = []
    arxiv_blob = (state.get("blobs") or {}).get("arxiv")
    if arxiv_blob:
        try:
            arxiv_catalog = json.loads(arxiv_blob)
        except json.JSONDecodeError:
            arxiv_catalog = {}
        for paper in arxiv_catalog.get("papers") or []:
            title = (paper.get("title") or "").strip()
            if not title:
                continue
            title_ru = (paper.get("title_ru") or "").strip()
            authors = paper.get("authors") or ""
            if isinstance(authors, list):
                authors = ", ".join(str(name) for name in authors if name)
            authors = str(authors)
            paper_id = str(paper.get("id") or "")
            arxiv_rows.append(
                {
                    "id": paper_id,
                    "title": title,
                    "title_ru": title_ru,
                    "authors": authors[:180],
                    "published": (paper.get("published") or "")[:10],
                    "url": paper.get("url") or (f"https://arxiv.org/abs/{paper_id}" if paper_id else ""),
                    "pub_type": "arxiv",
                    "hay": fold(f"{title} {title_ru} {authors} {paper_id}"),
                    "titleFold": fold(f"{title} {title_ru}"),
                }
            )
    search = {
        "nodes": _write_index(writer, search_rows, "search-index", SEARCH_NODE_BUDGET),
        "pubs": _write_index(writer, pub_rows, "pub-index", SEARCH_PUB_BUDGET),
    }
    if arxiv_rows:
        search["arxiv"] = _write_index(writer, arxiv_rows, "arxiv-search", SEARCH_PUB_BUDGET)
        print(f"  arxiv search rows={len(arxiv_rows)}", flush=True)

    print("tables…", flush=True)
    labels = {n["id"]: n["label"] for n in nodes if n["type"] == "Lab"}
    labs = []
    sites = []
    for node in nodes:
        if node["type"] != "Lab":
            continue
        data_n = node.get("data") or {}
        labs.append(
            {
                "id": node["id"],
                "type": "Lab",
                "label": node["label"],
                "data": {
                    k: data_n[k]
                    for k in ("country", "city", "level", "organization", "website", "site_status")
                    if k in data_n
                },
            }
        )
        if not data_n.get("website"):
            continue
        sites.append(
            {
                "id": node["id"],
                "label": node["label"],
                "country": data_n.get("country"),
                "website": data_n.get("website"),
                "site_status": data_n.get("site_status") or "не проверен",
                "final_url": data_n.get("final_url"),
                "status_code": data_n.get("status_code"),
                "content_match": data_n.get("content_match"),
                "site_error": data_n.get("site_error"),
            }
        )
    leaders = []
    for node in nodes:
        if node["type"] != "Individual":
            continue
        data_n = node.get("data") or {}
        if data_n.get("source") in ("hci-topic", "arxiv") and data_n.get("role") == "автор":
            continue
        leaders.append(
            {
                "id": node["id"],
                "label": node["label"],
                "openalex_id": data_n.get("openalex_id"),
                "confidence": data_n.get("openalex_confidence"),
                "orcid": data_n.get("orcid"),
                "works_count": data_n.get("works_count"),
                "cited_by_count": data_n.get("cited_by_count"),
                "last_affiliation": data_n.get("last_affiliation"),
                "possibly_moved": data_n.get("possibly_moved"),
                "labs": data_n.get("labs") or [],
                "status": data_n.get("openalex_status"),
                "photo": data_n.get("photo") or "",
            }
        )
    files = {
        "labs": writer.write("labs.json", labs),
        "lab_labels": writer.write("lab-labels.json", labels),
        "sites": writer.write("sites.json", sites),
        "leaders": writer.write("leaders.json", leaders),
        "dupes": _write_capped(writer, "dupes", dupes),
        "osint": _write_capped(writer, "osint", osint),
    }

    print("feed…", flush=True)
    updates, papers = _site_pools(pubs, until)
    windows = {}
    for years in (1, 2, 3, 5):
        since = (today - timedelta(days=365 * years)).isoformat()
        picked_u = [_feed_item(p, labels) for p in updates if _in_years(p, since, False)]
        picked_p = [_feed_item(p, labels) for p in papers if _in_years(p, since, True)]
        def pages(items: list, kind: str) -> list[str]:
            refs = []
            for i in range(0, len(items), FEED_PAGE):
                refs.append(writer.write(f"feed/{kind}-{years}-{i // FEED_PAGE}.json", items[i : i + FEED_PAGE]))
            return refs
        windows[str(years)] = {
            "since": since,
            "updates": pages(picked_u, "updates"),
            "publications": pages(picked_p, "publications"),
            "updates_total": len(picked_u),
            "publications_total": len(picked_p),
        }
    option_names = set()
    for node in nodes:
        if node["type"] != "Lab":
            continue
        raw = ((node.get("data") or {}).get("country") or "").strip()
        option_names.add(raw or BLANK)
    print(f"country feed… {len(option_names)}", flush=True)
    by_country: dict[str, dict] = {}
    for name in sorted(option_names):
        packed = country_feed(pubs, name, today, until)
        code = country_code(name)
        years_map: dict[str, dict] = {}
        for years, bucket in packed.items():
            def write_pages(items: list, kind: str, years: int = years, code: str = code) -> list[str]:
                refs = []
                for i in range(0, len(items), FEED_PAGE):
                    refs.append(
                        writer.write(
                            f"feed/country/{code}/{kind}-{years}-{i // FEED_PAGE}.json",
                            [_feed_item(p, labels) for p in items[i : i + FEED_PAGE]],
                        )
                    )
                return refs

            years_map[str(years)] = {
                "since": bucket["since"],
                "updates": write_pages(bucket["updates"], "updates") if bucket["updates"] else [],
                "publications": write_pages(bucket["papers"], "publications") if bucket["papers"] else [],
                "updates_total": len(bucket["updates"]),
                "publications_total": len(bucket["papers"]),
                "other": bucket["other"],
            }
        by_country[name] = years_map
    country_feed_ref = writer.write("feed/by-country.json", by_country)
    year_bags: dict[str, list] = defaultdict(list)
    for pub in pubs:
        published = pub.get("published") or ""
        year_bags[published[:4] if len(published) >= 4 else "undated"].append(pub)
    pubs_years = {}
    for year, rows in sorted(year_bags.items()):
        pubs_years[year] = _write_capped(writer, f"pubs/{year}", rows)
        if isinstance(pubs_years[year], str):
            pubs_years[year] = [pubs_years[year]]

    print("map…", flush=True)
    from hci_osint.geo import resolve_coords

    map_items = []
    missing = 0
    labs_only = [n for n in nodes if n["type"] == "Lab"]
    for lab in labs_only:
        city = lab["data"].get("city") or ""
        country = lab["data"].get("country") or ""
        coords = resolve_coords(city, country, allow_network=False)
        if not coords:
            missing += 1
            continue
        data_n = lab["data"]
        map_items.append(
            {
                "id": lab["id"],
                "type": "Lab",
                "label": lab["label"],
                "lat": coords["lat"],
                "lon": coords["lon"],
                "geo_source": coords.get("source"),
                "data": {
                    "country": data_n.get("country"),
                    "city": data_n.get("city"),
                    "level": data_n.get("level"),
                    "site_status": data_n.get("site_status"),
                    "organization": data_n.get("organization"),
                    "website": data_n.get("website"),
                    "topic": data_n.get("topic"),
                    "openalex_id": data_n.get("openalex_id"),
                    "possibly_moved": data_n.get("possibly_moved"),
                    "pub_count_12m": data_n.get("pub_count_12m"),
                },
            }
        )
    files["map"] = _write_capped(writer, "map", {"items": map_items, "missing": missing, "total": len(labs_only)})

    print("photos…", flush=True)
    from hci_osint.export.photo_pack import compress_display_images, localize_remote_photos, write_photo_pack

    site_root = data.parent
    photos = {
        n["id"]: n["data"]["photo"]
        for n in nodes
        if n["type"] in ("Individual", "Organization", "Lab") and (n.get("data") or {}).get("photo")
    }
    photos = localize_remote_photos(photos, site_root)
    display_paths = compress_display_images(site_root)
    if display_paths:
        photos = {node_id: display_paths.get(rel, rel) for node_id, rel in photos.items()}
        print(f"  display webp={len(display_paths)}", flush=True)

    print("graphs…", flush=True)
    # Nodes added from arXiv have no hand-tuned place, and a coordinate saved for
    # the whole-world graph would draw a ring around a single country.
    fresh = {n["id"] for n in nodes if (n.get("data") or {}).get("source") == "arxiv"}
    used = set(graph_names.values())
    graphs = {}
    graph_photos: dict[str, str] = {}

    def write_graph(key: str, filename: str, lab_nodes: list) -> None:
        typed = [
            Node(id=n["id"], type=NodeType.LAB, label=n["label"], data=dict(n["data"]))
            for n in lab_nodes
        ]
        payload = _community_graph(store, typed, scope="core", projection="web")
        _apply_positions(payload, positions, fresh)
        packed = pack_graph(payload)
        # The client draws a graph from one file, so the whole graph cannot be split like the lists.
        rel = writer.write(f"graphs/{filename}", packed, limit=8_000_000)
        graphs[key] = rel
        node_ids = [item["id"] for item in payload.get("nodes") or [] if item.get("id")]
        tmp = data / "graph-photos" / "_build.json"
        packed_n = write_photo_pack(node_ids, photos, site_root, tmp)
        body = tmp.read_bytes()
        tmp.unlink(missing_ok=True)
        stem = "all" if key == "all" else hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
        # One pack per graph. Small faces only, but a country can still pass 2 MB.
        photo_rel = writer.write_bytes(f"graph-photos/{stem}.json", body, limit=12_000_000)
        graph_photos[key] = photo_rel
        print(
            f"  {key}: labs={len(typed)} nodes={len(payload['nodes'])} edges={len(payload['edges'])} photos={packed_n} pack={len(body)/1024:.0f}KB",
            flush=True,
        )

    write_graph("all", "all.json", labs_only)
    countries = sorted({(lab["data"].get("country") or "").strip() for lab in labs_only if (lab["data"].get("country") or "").strip()})
    next_i = 0
    for country in countries:
        stem = graph_names.get(country)
        if not stem:
            while f"{next_i:03d}" in used:
                next_i += 1
            stem = f"{next_i:03d}"
            used.add(stem)
            next_i += 1
        subset = [n for n in labs_only if (n["data"].get("country") or "") == country]
        write_graph(country, f"{stem}.json", subset)
    blank = [n for n in labs_only if not (n["data"].get("country") or "").strip()]
    if blank:
        stem = graph_names.get("Без страны")
        if not stem:
            while f"{next_i:03d}" in used:
                next_i += 1
            stem = f"{next_i:03d}"
            used.add(stem)
        write_graph("Без страны", f"{stem}.json", blank)

    print(
        "preserved",
        sorted((state.get("blobs") or {})),
        sorted((state.get("dirs") or {})),
        flush=True,
    )
    print("catalogs…", flush=True)
    files["photos"] = writer.write("photos.json", photos)
    files["meta"] = writer.write(
        "meta.json",
        {"stats": store.stats(), "topics": {"tags": list(HCI_TAGS), "labels_ru": TAG_LABELS_RU, "colors": TAG_COLORS}},
    )
    blobs = state.get("blobs") or {}
    if blobs.get("topics"):
        files["topics"] = _write_capped(writer, "sighci-topics", _loads(blobs["topics"]))
    try:
        from hci_osint.topic_library import build_topic_library

        library = build_topic_library(store)
    except Exception as exc:
        print("topic library fallback", exc, flush=True)
        library = _loads(blobs["topic_library"]) if blobs.get("topic_library") else {"sections": [], "popular": []}
    files["topic_library"] = _write_capped(writer, "topic-library", library)
    if blobs.get("books"):
        files["books"] = _write_capped(writer, "books", _rewrite_paths(_loads(blobs["books"]), display_paths))
    if blobs.get("journals"):
        files["journals"] = _write_capped(writer, "journals", _loads(blobs["journals"]))
    if blobs.get("arxiv"):
        files["arxiv"] = _write_capped(writer, "arxiv", _loads(blobs["arxiv"]))
    coverage = None
    from hci_osint.arxiv_people import build_coverage, load_cache

    affiliations = load_cache()
    if blobs.get("arxiv") and affiliations:
        # Authors stay off the drawn web but open around their lab, so the whole store counts.
        on_graph = [n for n in nodes if n["type"] in ("Individual", "Organization", "Lab")]
        coverage = build_coverage(_loads(blobs["arxiv"]).get("papers") or [], affiliations, on_graph)
        stats = coverage["stats"]
        print(
            "  arxiv coverage "
            + " ".join(f"{name}={row['in_graph']}/{row['total']}" for name, row in stats.items()),
            flush=True,
        )
    elif blobs.get("arxiv_coverage"):
        coverage = _loads(blobs["arxiv_coverage"])
    if coverage:
        files["arxiv_coverage"] = _write_capped(writer, "arxiv-coverage", coverage)
    journal_works = {}
    for rank, blob in (state.get("dirs") or {}).get("journal_works", {}).items():
        journal_works[rank] = _write_capped(writer, f"journal-works/{rank}", _loads(blob))
    if journal_works:
        files["journal_works"] = journal_works
    arxiv_abs = {}
    for page, blob in (state.get("dirs") or {}).get("arxiv_abs", {}).items():
        arxiv_abs[page] = _write_capped(writer, f"arxiv-abs/{page}", _loads(blob))
    if arxiv_abs:
        files["arxiv_abs"] = arxiv_abs

    manifest = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "graphs": graphs,
        "graph_photos": graph_photos,
        "files": files,
        "search": search,
        "feed": {
            "page_size": FEED_PAGE,
            "until": until,
            "windows": windows,
            "by_country": country_feed_ref,
        },
        "pubs_years": pubs_years,
        "nodes": node_map,
        "lab_pubs": lab_map,
        "neighbors_index": _index_ref(writer, "neighbors-index", neighbor_map),
        "map_missing": missing,
        "counts": {
            "nodes": len(nodes),
            "edges": len(edges),
            "publications": len(pubs),
            "labs_mapped": len(map_items),
        },
    }
    # Keep the boot manifest small: shard maps move aside when they get heavy.
    boot = _dumps({k: v for k, v in manifest.items() if k not in ("nodes", "lab_pubs")})
    extra = _dumps({"nodes": node_map, "lab_pubs": lab_map})
    if len(boot) + len(extra) > 80_000 or len(_dumps(node_map)) > 60_000:
        manifest.pop("nodes", None)
        manifest["nodes_index"] = _index_ref(writer, "nodes-index", node_map)
    if len(_dumps(manifest)) > 80_000 or len(_dumps(lab_map)) > 60_000:
        manifest.pop("lab_pubs", None)
        manifest["lab_pubs_index"] = _index_ref(writer, "lab-pubs-index", lab_map)
    man_path = data / "manifest.json"
    man_path.write_bytes(_dumps(manifest))
    print(
        f"snapshot {data}  manifest={man_path.stat().st_size/1024:.0f} KB  files={len(writer.files)}",
        flush=True,
    )
    return manifest


def inject_runtime_hints(out: Path, manifest: dict) -> None:
    """Point preload at the hashed default graph. Safe to run twice."""
    html_path = out / "index.html"
    if not html_path.exists():
        return
    html = html_path.read_text(encoding="utf-8")
    html = re.sub(r'\n?  <link rel="preload" href="data/[^"]+" as="fetch" crossorigin>', "", html)
    html = re.sub(r'\n?  <meta name="hci-build" content="[^"]*">', "", html)
    stamp = manifest.get("generated_at") or ""
    usa = (manifest.get("graphs") or {}).get("США") or (manifest.get("graphs") or {}).get("all") or ""
    block = f'  <link rel="preload" href="data/manifest.json?t={stamp}" as="fetch" crossorigin>\n'
    if usa:
        block += f'  <link rel="preload" href="data/{usa}" as="fetch" crossorigin>\n'
    block += f'  <meta name="hci-build" content="{stamp}">\n'
    html = html.replace("</head>", block + "</head>")
    html_path.write_text(html, encoding="utf-8")
