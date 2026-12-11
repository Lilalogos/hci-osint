#!/usr/bin/env python3
"""Build Phase-B lite indexes for GitHub Pages (suggest shards, labs-lite, node shards, webp)."""

from __future__ import annotations

import argparse
import gzip
import json
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "docs" / "data"
STATIC = ROOT / "hci_osint" / "web" / "static"
DOCS_STATIC = ROOT / "docs" / "static"

STOP = {
    "university",
    "institute",
    "department",
    "center",
    "centre",
    "laboratory",
    "lab",
    "school",
    "college",
    "faculty",
    "research",
    "the",
    "and",
    "for",
    "of",
    "in",
    "at",
    "to",
    "de",
    "di",
    "und",
    "der",
    "des",
    "la",
    "le",
    "и",
    "для",
    "по",
    "из",
    "на",
    "лаборатория",
    "институт",
    "университет",
    "центр",
    "кафедра",
    "группа",
    "dept",
    "group",
    "team",
    "studio",
    "company",
    "inc",
    "ltd",
    "llc",
    "gmbh",
    "technology",
    "science",
    "computer",
    "engineering",
}


def fold(value: str) -> str:
    text = unicodedata.normalize("NFD", value or "")
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return text.lower().replace("ё", "е")


def dump(path: Path, obj) -> tuple[int, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.write_bytes(raw)
    return len(raw), len(gzip.compress(raw, 9))


def shard_key_for_token(tok: str) -> str | None:
    if tok in STOP:
        return tok[:4] if len(tok) >= 4 else None
    if len(tok) < 2:
        return None
    return tok[:2]


def build_suggest(nodes: list[dict]) -> None:
    slim = []
    for n in nodes:
        if n.get("type") not in ("Individual", "Lab", "Organization"):
            continue
        d = n.get("data") or {}
        row = {"id": n["id"], "type": n["type"], "label": n.get("label") or ""}
        if d.get("name_ru"):
            row["name_ru"] = d["name_ru"]
        org = d.get("organization") or d.get("full_name") or ""
        if org:
            row["organization"] = org
        if d.get("country"):
            row["country"] = d["country"]
        if d.get("sighci") or d.get("source_sighci"):
            row["sighci"] = True
        slim.append(row)

    shards: dict[str, list] = defaultdict(list)
    seen: dict[str, set] = defaultdict(set)
    for row in slim:
        hay = fold(
            " ".join(
                str(row.get(k) or "")
                for k in ("label", "name_ru", "organization")  # country omitted from index tokens
            )
        )
        tokens = set(re.findall(r"[a-z0-9\u0400-\u04ff]{2,}", hay))
        keys = {shard_key_for_token(tok) for tok in tokens}
        keys.discard(None)
        if not keys:
            key = (fold(row["label"])[:2] or "##")
            keys = {key}
        for key in keys:
            if row["id"] in seen[key]:
                continue
            seen[key].add(row["id"])
            shards[key].append(row)

    out = DATA / "suggest"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    sizes = []
    for key, rows in sorted(shards.items()):
        raw, gz = dump(out / f"{key}.json", rows)
        sizes.append((gz, key, len(rows)))
    dump(
        out / "manifest.json",
        {"prefix_len": 2, "stop_prefix_len": 4, "shards": sorted(shards.keys()), "rows": len(slim)},
    )
    # slim monolithic fallback (no hay) for older clients / debugging
    dump(DATA / "suggest-nodes.json", slim)
    sizes.sort(reverse=True)
    print(
        f"suggest shards {len(shards)} rows {len(slim)} "
        f"max_gz={sizes[0][0]} ({sizes[0][1]}) median_gz={sizes[len(sizes)//2][0]}"
    )


def build_labs_and_leaders(nodes: list[dict]) -> None:
    lab_keys = [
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
        "tags",
        "primary_tag",
        "final_url",
        "status_code",
        "content_match",
        "site_error",
    ]
    labs = []
    labels = {}
    for n in nodes:
        if n.get("type") != "Lab":
            continue
        d = n.get("data") or {}
        data = {k: d[k] for k in lab_keys if k in d}
        labs.append({"id": n["id"], "type": "Lab", "label": n.get("label") or "", "data": data})
        labels[n["id"]] = n.get("label") or ""
    raw, gz = dump(DATA / "labs-lite.json", labs)
    print(f"labs-lite {len(labs)} raw={raw} gz={gz}")
    raw, gz = dump(DATA / "lab-labels.json", labels)
    print(f"lab-labels {len(labels)} raw={raw} gz={gz}")

    leaders = []
    for n in nodes:
        if n.get("type") != "Individual":
            continue
        d = n.get("data") or {}
        if d.get("source") == "hci-topic" and d.get("role") == "автор":
            continue
        leaders.append(
            {
                "id": n["id"],
                "label": n.get("label") or "",
                "openalex_id": d.get("openalex_id"),
                "confidence": d.get("openalex_confidence"),
                "orcid": d.get("orcid"),
                "works_count": d.get("works_count"),
                "cited_by_count": d.get("cited_by_count"),
                "last_affiliation": d.get("last_affiliation"),
                "possibly_moved": d.get("possibly_moved"),
                "labs": d.get("labs") or [],
                "status": d.get("openalex_status"),
            }
        )
    raw, gz = dump(DATA / "leaders-lite.json", leaders)
    print(f"leaders-lite {len(leaders)} raw={raw} gz={gz}")


def build_node_shards(nodes: list[dict]) -> None:
    shards: dict[str, dict] = defaultdict(dict)
    for n in nodes:
        nid = n["id"]
        part = nid.split(":", 1)[1] if ":" in nid else nid
        key = (part[:2] or "##").lower()
        shards[key][nid] = {"id": nid, "type": n.get("type"), "label": n.get("label") or "", "data": n.get("data") or {}}
    out = DATA / "nodes"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    sizes = []
    for key, bag in shards.items():
        raw, gz = dump(out / f"{key}.json", bag)
        sizes.append(gz)
    dump(out / "manifest.json", {"shards": sorted(shards.keys()), "nodes": len(nodes)})
    print(f"node shards {len(shards)} avg_gz={int(sum(sizes)/max(len(sizes),1))} max_gz={max(sizes)}")


def build_webp(size: int = 96, quality: int = 72) -> None:
    if Image is None:
        print("PIL missing — skip webp")
        return
    photos_path = DATA / "photos.json"
    photos = json.loads(photos_path.read_text(encoding="utf-8"))
    src_dir = STATIC / "photos"
    out_dirs = [src_dir]
    if DOCS_STATIC.exists():
        out_dirs.append(DOCS_STATIC / "photos")
    converted = 0
    skipped = 0
    bytes_in = 0
    bytes_out = 0
    new_map = {}
    for nid, rel in photos.items():
        rel = str(rel).lstrip("/")
        if rel.startswith("docs/"):
            rel = rel[len("docs/") :]
        name = Path(rel).name
        src = src_dir / name
        if not src.exists() and (DOCS_STATIC / "photos" / name).exists():
            src = DOCS_STATIC / "photos" / name
        if not src.exists():
            skipped += 1
            new_map[nid] = rel
            continue
        stem = src.stem
        try:
            bytes_in += src.stat().st_size
            im = None
            for out_dir in out_dirs:
                out_dir.mkdir(parents=True, exist_ok=True)
                dest = out_dir / f"{stem}.webp"
                if not dest.exists() or dest.stat().st_mtime < src.stat().st_mtime:
                    if im is None:
                        im = Image.open(src).convert("RGB")
                        im.thumbnail((size, size), Image.Resampling.LANCZOS)
                    im.save(dest, "WEBP", quality=quality, method=6)
                if out_dir == src_dir:
                    bytes_out += dest.stat().st_size
            new_map[nid] = f"static/photos/{stem}.webp"
            converted += 1
        except Exception as exc:  # noqa: BLE001
            skipped += 1
            new_map[nid] = rel
            print("webp fail", src.name, exc)
    dump(photos_path, new_map)
    print(
        f"webp converted≈{converted} skipped={skipped} "
        f"in_mb={bytes_in/1e6:.1f} out_mb={bytes_out/1e6:.1f}"
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-webp", action="store_true")
    ap.add_argument("--webp-size", type=int, default=96)
    args = ap.parse_args()
    nodes = json.loads((DATA / "nodes.json").read_text(encoding="utf-8"))
    print("nodes", len(nodes))
    build_suggest(nodes)
    build_labs_and_leaders(nodes)
    build_node_shards(nodes)
    if not args.skip_webp:
        build_webp(size=args.webp_size)
    print("done")


if __name__ == "__main__":
    main()
