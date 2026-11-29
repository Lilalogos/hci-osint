"""Deduplicate publications already in the store (post-pass cleanup)."""

from __future__ import annotations

import json
from collections import defaultdict

from rapidfuzz import fuzz

from hci_osint.store import Store
from hci_osint.types import NodeType
from hci_osint.utils import normalize_title


def merge_duplicates(store: Store, title_threshold: int = 95) -> dict:
    """
    Collapse near-duplicate publications that slipped past id-based upsert.
    Strategy: group by DOI / arxiv, then fuzzy title within same year.
    """
    pubs = store.get_publications(limit=1_000_000)
    by_doi: dict[str, list[dict]] = defaultdict(list)
    by_arxiv: dict[str, list[dict]] = defaultdict(list)
    no_id: list[dict] = []
    for p in pubs:
        if p.get("doi"):
            by_doi[p["doi"].lower()].append(p)
        elif p.get("arxiv_id"):
            by_arxiv[p["arxiv_id"].lower()].append(p)
        else:
            no_id.append(p)

    merged = 0
    # For DOI/arxiv groups with >1 entry under different ids — keep first, merge sources into it
    # (upsert_publication already merges same id; this handles rare id mismatches)
    with store.connect() as conn:
        for group in list(by_doi.values()) + list(by_arxiv.values()):
            if len(group) < 2:
                continue
            primary = group[0]
            for other in group[1:]:
                if other["id"] == primary["id"]:
                    continue
                sources = sorted(set(primary["sources"]) | set(other["sources"]))
                labs = sorted(set(primary["lab_ids"]) | set(other["lab_ids"]))
                conn.execute(
                    "UPDATE publications SET sources=?, lab_ids=? WHERE id=?",
                    (json.dumps(sources), json.dumps(labs), primary["id"]),
                )
                conn.execute("DELETE FROM publications WHERE id=?", (other["id"],))
                merged += 1

        # fuzzy titles among no-id items
        buckets: dict[str, list[dict]] = defaultdict(list)
        for p in no_id:
            key = (p.get("published") or "")[:4]
            buckets[key].append(p)
        for year, group in buckets.items():
            used = set()
            for i, a in enumerate(group):
                if a["id"] in used:
                    continue
                for b in group[i + 1 :]:
                    if b["id"] in used:
                        continue
                    if fuzz.ratio(normalize_title(a["title"]), normalize_title(b["title"])) >= title_threshold:
                        sources = sorted(set(a["sources"]) | set(b["sources"]))
                        labs = sorted(set(a["lab_ids"]) | set(b["lab_ids"]))
                        conn.execute(
                            "UPDATE publications SET sources=?, lab_ids=? WHERE id=?",
                            (json.dumps(sources), json.dumps(labs), a["id"]),
                        )
                        conn.execute("DELETE FROM publications WHERE id=?", (b["id"],))
                        used.add(b["id"])
                        merged += 1

    return {"merged": merged, "total": len(pubs)}


def recount_lab_pub_counts(store: Store) -> dict:
    """Recompute pub_count_12m / 24m / 60m / total on every Lab."""
    from datetime import date, timedelta

    today = date.today()
    since_12 = (today - timedelta(days=365)).isoformat()
    since_24 = (today - timedelta(days=730)).isoformat()
    since_60 = (today - timedelta(days=365 * 5)).isoformat()

    counts_total: dict[str, int] = defaultdict(int)
    counts_12: dict[str, int] = defaultdict(int)
    counts_24: dict[str, int] = defaultdict(int)
    counts_60: dict[str, int] = defaultdict(int)

    with store.connect() as conn:
        rows = conn.execute("SELECT lab_ids, published FROM publications").fetchall()
    for r in rows:
        try:
            lids = json.loads(r["lab_ids"] or "[]")
        except Exception:
            lids = []
        pub = r["published"] or ""
        for lid in lids:
            counts_total[lid] += 1
            if pub >= since_60:
                counts_60[lid] += 1
            if pub >= since_24:
                counts_24[lid] += 1
            if pub >= since_12:
                counts_12[lid] += 1

    labs = store.get_nodes(type=NodeType.LAB, limit=100_000)
    updated = 0
    with_any = 0
    for lab in labs:
        total = counts_total.get(lab.id, 0)
        c12 = counts_12.get(lab.id, 0)
        c24 = counts_24.get(lab.id, 0)
        c60 = counts_60.get(lab.id, 0)
        if total:
            with_any += 1
        store.update_node_data(
            lab.id,
            {
                "pub_count_12m": c12,
                "pub_count_24m": c24,
                "pub_count_60m": c60,
                "pub_count_total": total,
            },
        )
        updated += 1
    return {
        "labs_updated": updated,
        "labs_with_publications": with_any,
        "since_12": since_12,
        "since_24": since_24,
        "since_60": since_60,
    }
