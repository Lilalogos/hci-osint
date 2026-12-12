#!/usr/bin/env python3
"""Fail the Pages build when a screen loads more than its budget.

Uncompressed sizes, measured from the files on disk:

- start: index, css, pages-api, app.js, cytoscape, manifest, meta, USA graph ≤ 1.5 MB
- node card: the largest node shard, plus the shard map when it lives outside the manifest ≤ 200 KB
- first search: the heaviest token's node shards + the heaviest token's publication shards + topic clusters ≤ 3 MB
- first feed page: the first 5-year updates page ≤ 500 KB
- no file under docs/data larger than 2 MB
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
DATA = DOCS / "data"

START_LIMIT = int(1.5 * 1024 * 1024)
CARD_LIMIT = 200 * 1024
SEARCH_LIMIT = 3 * 1024 * 1024
FEED_LIMIT = 500 * 1024
FILE_LIMIT = 2 * 1024 * 1024

# Step 0, cold, cache off, 2026-12-11. Transfer on localhost, photos included in start.
BEFORE = {
    "start": 2.54,
    "search": 11.56,
    "card": 26.87,
    "feed": 17.16,
    "sites": 1.89,
    "leaders": 0.516,
    "osint": 10.05,
    "map": 1.92,
    "data_mb": 133.4,
}


def mb(n: int) -> str:
    return f"{n / 1024 / 1024:.2f} MB"


def kb(n: int) -> str:
    return f"{n / 1024:.0f} KB"


def size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def refs(value) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        out = []
        for item in value:
            out.extend(refs(item))
        return out
    return []


def bytes_of(rel_list: list[str]) -> int:
    return sum(size(DATA / rel) for rel in rel_list)


def heaviest(spec: dict) -> int:
    if not spec:
        return 0
    if spec.get("file"):
        return bytes_of(refs(spec["file"]))
    shards = spec.get("shards") or {}
    if not shards:
        return 0
    return max(bytes_of(refs(rel)) for rel in shards.values())


def main() -> int:
    failures = []
    if not (DATA / "manifest.json").is_file():
        print("docs/data/manifest.json is missing. Run export-pages first.")
        return 1
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    files = manifest.get("files") or {}

    oversized = []
    data_total = 0
    for path in DATA.rglob("*"):
        if not path.is_file():
            continue
        data_total += path.stat().st_size
        if path.stat().st_size > FILE_LIMIT:
            oversized.append((path.stat().st_size, path.relative_to(DATA)))
    if oversized:
        failures.append("file > 2 MB: " + ", ".join(f"{rel} {mb(n)}" for n, rel in sorted(oversized, reverse=True)))

    usa = (manifest.get("graphs") or {}).get("США") or ""
    start_paths = [
        DOCS / "index.html",
        DOCS / "static" / "styles.css",
        DOCS / "static" / "pages-api.js",
        DOCS / "static" / "app.js",
        DOCS / "static" / "vendor" / "cytoscape-3.30.2.min.js",
        DATA / "manifest.json",
    ]
    start = sum(size(path) for path in start_paths)
    start += bytes_of(refs(files.get("meta")))
    start += bytes_of(refs(usa))
    if start > START_LIMIT:
        failures.append(f"start {mb(start)} > 1.5 MB")

    node_files = [path.stat().st_size for path in (DATA / "nodes").glob("*.json")] if (DATA / "nodes").is_dir() else []
    card = max(node_files) if node_files else 0
    index = manifest.get("nodes_index")
    if isinstance(index, str):
        card += bytes_of([index])
    elif isinstance(index, dict):
        card += max((bytes_of([rel]) for rel in index.values()), default=0)
    if card > CARD_LIMIT:
        failures.append(f"node card {kb(card)} > 200 KB")

    search = manifest.get("search") or {}
    topics = bytes_of(refs(files.get("topics")))
    node_spec = search.get("nodes") or {}
    pub_spec = search.get("pubs") or {}
    if node_spec.get("file") or pub_spec.get("file") or not (node_spec.get("shards") or pub_spec.get("shards")):
        search_bytes = heaviest(node_spec) + heaviest(pub_spec) + topics
    else:
        def shard_table(spec: dict) -> dict:
            shards = spec.get("shards") or {}
            if isinstance(shards, str):
                return json.loads((DATA / shards).read_text(encoding="utf-8"))
            return shards

        node_table = shard_table(node_spec)
        pub_table = shard_table(pub_spec)
        keys = set(node_table) | set(pub_table)

        def key_bytes(table: dict, key: str) -> int:
            return bytes_of(refs(table.get(key)))

        search_bytes = max((key_bytes(node_table, key) + key_bytes(pub_table, key) for key in keys), default=0) + topics
    if search_bytes > SEARCH_LIMIT:
        failures.append(f"first search {mb(search_bytes)} > 3 MB")

    window = ((manifest.get("feed") or {}).get("windows") or {}).get("5") or {}
    updates = refs(window.get("updates"))
    feed = bytes_of([updates[0]]) if updates else 0
    if not updates:
        failures.append("feed window of 5 years has no updates page")
    elif feed > FEED_LIMIT:
        failures.append(f"first feed page {kb(feed)} > 500 KB")

    print(f"{'экран':<16} {'было':>10} {'стало':>10}")
    print(f"{'старт':<16} {BEFORE['start']:>9.2f}M {start/1024/1024:>9.2f}M")
    print(f"{'поиск':<16} {BEFORE['search']:>9.2f}M {search_bytes/1024/1024:>9.2f}M")
    print(f"{'карточка':<16} {BEFORE['card']:>9.2f}M {card/1024/1024:>9.2f}M")
    print(f"{'лента, 1 стр.':<16} {BEFORE['feed']:>9.2f}M {feed/1024/1024:>9.2f}M")
    print(f"{'docs/data':<16} {BEFORE['data_mb']:>9.1f}M {data_total/1024/1024:>9.1f}M")
    print(f"start parts: html+css+js+cytoscape+manifest+meta+USA = {mb(start)}")
    print(f"card max shard = {kb(card)}   search worst token = {mb(search_bytes)}   feed page = {kb(feed)}")
    if failures:
        print("BUDGET FAILED")
        for line in failures:
            print(" -", line)
        return 1
    print("budget ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
