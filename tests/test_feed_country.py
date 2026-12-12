"""Feed country counts must follow the labs, and must not come back empty.

Run from the repo root:

    .venv/bin/python tests/test_feed_country.py
    .venv/bin/python tests/test_feed_country.py --pages
"""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hci_osint.feed_countries import (  # noqa: E402
    BLANK,
    countries_of_labs,
    country_selected,
    is_aggregator,
    site_buckets,
    split_country,
)
from hci_osint.store import Store  # noqa: E402
from hci_osint.types import NodeType  # noqa: E402

WATCH = (
    "Греция",
    "США",
    "Германия",
    "Россия",
    "Аргентина",
    "Австрия / США",
    "Без страны",
)


def check_rules() -> None:
    assert country_selected(["Дания", "США"], "Дания")
    assert country_selected(["Дания", "США"], "США")
    assert country_selected(["Дания", "США"], "Дания / США")
    assert not country_selected(["Дания"], "Дания / США")
    assert not country_selected(["США"], "Дания / США")
    assert country_selected([], BLANK)
    assert country_selected([], "__none__")
    assert not country_selected(["Греция"], BLANK)
    assert country_selected(["Греция"], "Греция")
    assert not country_selected(["Греция"], "США")
    assert split_country("Дания / США") == ["Дания", "США"]
    assert split_country("  ") == []
    assert split_country(BLANK) == []


def _kept(pub: dict, wanted: str, since: str, until: str, countries: list[str]) -> str | None:
    """Same window as the feed, written out here so it is not the export function."""
    if not country_selected(countries, wanted):
        return None
    if "site_crawl" not in (pub.get("sources") or []):
        return None
    if is_aggregator(pub.get("url") or ""):
        return None
    title = (pub.get("title") or "").strip()
    if title.startswith("DOI ") or title.startswith("arXiv "):
        return None
    published = pub.get("published") or ""
    if published and until and published > until:
        return None
    kind = pub.get("pub_type") or ""
    if kind in ("статья", "препринт"):
        if published and since and published < since:
            return None
        return "paper"
    if not published or (since and published < since):
        return None
    return "update"


def _old_match(pub: dict, wanted: str) -> bool:
    have = (pub.get("country") or "").strip()
    if wanted in (BLANK, "__none__"):
        return not have
    return have == wanted


def main() -> int:
    check_rules()
    store = Store(ROOT / "data" / "hci.db")
    labs = store.get_nodes(type=NodeType.LAB, limit=100_000)
    lab_map = {lab.id: split_country((lab.data or {}).get("country") or "") for lab in labs}
    names = set()
    for lab in labs:
        raw = ((lab.data or {}).get("country") or "").strip()
        names.add(raw or BLANK)
    pubs = store.get_publications(limit=200_000)
    for pub in pubs:
        pub["countries"] = countries_of_labs(pub.get("lab_ids") or [], lab_map)

    today = date.today()
    until = today.isoformat()
    since = (today - timedelta(days=365 * 5)).isoformat()
    failed = 0
    rows = []
    for name in sorted(names):
        updates, papers = site_buckets(pubs, name, since, until)
        direct_u = direct_p = old_u = old_p = 0
        for pub in pubs:
            kind = _kept(pub, name, since, until, pub["countries"])
            if kind == "update":
                direct_u += 1
            elif kind == "paper":
                direct_p += 1
            if _old_match(pub, name):
                old_kind = _kept(pub, "", since, until, [])
                if old_kind == "update":
                    old_u += 1
                elif old_kind == "paper":
                    old_p += 1
        got = (len(updates), len(papers))
        if got != (direct_u, direct_p):
            print(f"FAIL {name}: feed {got} != database {(direct_u, direct_p)}")
            failed += 1
        if (direct_u or direct_p) and got == (0, 0):
            print(f"FAIL {name}: publications exist but the feed is empty")
            failed += 1
        if name in WATCH or name.startswith("Австрия"):
            rows.append((name, old_u, old_p, len(updates), len(papers)))

    print(f"window {since} … {until}  countries {len(names)}")
    print(f"{'страна':<22} {'было обн.':>10} {'было публ.':>10} {'стало обн.':>10} {'стало публ.':>11}")
    for name, old_u, old_p, new_u, new_p in rows:
        print(f"{name:<22} {old_u:>10} {old_p:>10} {new_u:>10} {new_p:>11}")

    greece = site_buckets(pubs, "Греция", since, until)
    if not greece[0] or not greece[1]:
        print(f"FAIL Greece feed is empty: updates {len(greece[0])} papers {len(greece[1])}")
        failed += 1
    usa = site_buckets(pubs, "США", since, until)
    compound = site_buckets(pubs, "Австрия / США", since, until)
    if len(compound[0]) + len(compound[1]) >= len(usa[0]) + len(usa[1]):
        print("FAIL compound country matched as many rows as the USA")
        failed += 1
    blank = site_buckets(pubs, BLANK, since, until)
    # A publication tied only to country-less labs may still be outside the site channel.
    # The filter itself must accept a row with no countries and reject one that has a country.
    if country_selected(["Греция"], BLANK) or not country_selected([], BLANK):
        print("FAIL blank-country rule")
        failed += 1
    print(f"blank site channel updates {len(blank[0])} papers {len(blank[1])}")

    if "--pages" in sys.argv:
        failed += check_pages(since, names, pubs)

    if failed:
        print(f"{failed} checks failed")
        return 1
    print("ok")
    return 0


def check_pages(since: str, names: set[str], pubs: list[dict]) -> int:
    manifest_path = ROOT / "docs" / "data" / "manifest.json"
    if not manifest_path.exists():
        print("FAIL docs/data/manifest.json is missing")
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    ref = (manifest.get("feed") or {}).get("by_country")
    if not isinstance(ref, str):
        print("FAIL manifest.feed.by_country is not a snapshot file")
        return 1
    table = json.loads((ROOT / "docs" / "data" / ref).read_text(encoding="utf-8"))
    until = (manifest.get("feed") or {}).get("until") or date.today().isoformat()
    missed = 0
    for name in sorted(names):
        win = (table.get(name) or {}).get("5")
        if not win:
            print(f"FAIL no 5-year page for {name}")
            missed += 1
            continue
        updates, papers = site_buckets(pubs, name, since, until)
        if win.get("updates_total") != len(updates) or win.get("publications_total") != len(papers):
            print(
                f"FAIL pages {name}: "
                f"{win.get('updates_total')}/{win.get('publications_total')} "
                f"!= {len(updates)}/{len(papers)}"
            )
            missed += 1
        if (len(updates) or len(papers)) and win.get("updates_total") == 0 and win.get("publications_total") == 0:
            print(f"FAIL pages feed empty for {name}")
            missed += 1
    return missed


if __name__ == "__main__":
    raise SystemExit(main())
