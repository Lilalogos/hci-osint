"""Command-line interface for hci_osint."""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

from hci_osint.store import Store, DEFAULT_DB
from hci_osint.utils import since_date

DEFAULT_XLSX = Path.home() / "Downloads" / "HCI_centers_world.xlsx"


def _progress(msg: str, done: int, total: int) -> None:
    if total:
        print(f"  [{done}/{total}] {msg}", flush=True)
    else:
        print(f"  {msg}", flush=True)


def cmd_load(args: argparse.Namespace) -> int:
    from hci_osint.loader import load_xlsx

    store = Store(args.db)
    stats = load_xlsx(
        args.input,
        store,
        limit=args.limit,
        country=args.country,
        clear=not args.no_clear,
    )
    print("Loaded:", stats)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    from hci_osint.loader import load_xlsx
    from hci_osint.enrichers import get_enricher, list_enrichers
    from hci_osint.feed.merge import merge_duplicates

    store = Store(args.db)
    if args.reload or store.count_nodes() == 0:
        print("Loading xlsx…")
        stats = load_xlsx(
            args.input,
            store,
            limit=args.limit,
            country=args.country,
            clear=True,
        )
        print("Loaded:", stats)
    elif args.limit or args.country:
        # reload subset
        stats = load_xlsx(
            args.input,
            store,
            limit=args.limit,
            country=args.country,
            clear=True,
        )
        print("Loaded subset:", stats)

    names = [n.strip() for n in args.enrichers.split(",") if n.strip()]
    if getattr(args, "osint", False) and "osint" not in names:
        names.append("osint")
    if "pubs" in names:
        names.remove("pubs")
        pub_names = ["pubs_openalex", "pubs_dblp", "pubs_feeds", "pubs_crawl"]
        if args.arxiv:
            pub_names.append("pubs_arxiv")
        names.extend(pub_names)
    if "osint" in names:
        names.remove("osint")
        names.extend(
            [
                "osint_contacts",
                "osint_socials",
                "osint_gravatar",
                "osint_whois",
                "osint_hudsonrock",
                "osint_breaches",
            ]
        )

    # dependency order hint
    order = [
        "links",
        "openalex",
        "coauthors",
        "dupes",
        "pubs_openalex",
        "pubs_dblp",
        "pubs_feeds",
        "pubs_crawl",
        "pubs_arxiv",
        "osint_contacts",
        "osint_socials",
        "osint_gravatar",
        "osint_whois",
        "osint_hudsonrock",
        "osint_breaches",
    ]
    names = sorted(names, key=lambda n: order.index(n) if n in order else 99)

    unknown = [n for n in names if n not in list_enrichers()]
    if unknown:
        print(f"Unknown enrichers: {unknown}. Available: {list_enrichers()}")
        return 1

    kwargs = {
        "progress": _progress,
        "since": args.since or since_date(12),
        "arxiv": args.arxiv,
        "max_affiliation_labs": args.max_aff,
    }

    async def run_all():
        for name in names:
            print(f"\n==> {name}")
            cls = get_enricher(name)
            enricher = cls(store, **kwargs)
            await enricher.run()

    asyncio.run(run_all())

    if any(n.startswith("pubs_") for n in names):
        print("\n==> merge feed")
        print(merge_duplicates(store))
        from hci_osint.feed.merge import recount_lab_pub_counts

        print("\n==> recount lab pub counts")
        print(recount_lab_pub_counts(store))
        store.set_meta("last_feed", datetime.utcnow().isoformat())

    store.set_meta("last_run", datetime.utcnow().isoformat())
    print("\nStats:", store.stats())
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn
    import webbrowser

    from hci_osint.web.server import create_app

    app = create_app(Store(args.db))
    if args.open:
        webbrowser.open(f"http://127.0.0.1:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


def cmd_feed(args: argparse.Namespace) -> int:
    """Refresh publication enrichers and optionally open the web UI on the feed tab."""
    args.enrichers = "pubs"
    args.reload = False
    rc = cmd_run(args)
    if rc != 0:
        return rc
    if args.open:
        args.host = "127.0.0.1"
        # launch serve briefly pointing to feed — user can also use serve
        print(f"Open http://127.0.0.1:{args.port}/#feed after starting serve")
        return cmd_serve(args)
    return 0


def cmd_xlsx(args: argparse.Namespace) -> int:
    from hci_osint.writer import write_enriched

    store = Store(args.db)
    out = write_enriched(args.input, store, args.out)
    print("Wrote", out)
    return 0


def cmd_photos(args: argparse.Namespace) -> int:
    from hci_osint.enrichers.leader_photos import collect_leader_photos

    store = Store(args.db)
    stats = asyncio.run(collect_leader_photos(store, progress=_progress))
    print(stats)
    return 0


def cmd_books(args: argparse.Namespace) -> int:
    from hci_osint.enrichers.books_openalex import collect_books

    store = Store(args.db)
    stats = asyncio.run(collect_books(store, progress=_progress))
    print(stats)
    return 0


def cmd_export_pages(args: argparse.Namespace) -> int:
    from hci_osint.export.pages import export_pages

    store = Store(args.db)
    out = Path(args.out)
    result = export_pages(store, out)
    print("Wrote", result["out"], f"({result['bytes'] / 1e6:.1f} MB JSON)")
    return 0


def cmd_export_flowsint(args: argparse.Namespace) -> int:
    from hci_osint.export.flowsint import export_json

    store = Store(args.db)
    out = export_json(
        store,
        args.out,
        country=args.country,
        with_publications=args.with_publications,
    )
    print("Wrote", out)
    return 0


def cmd_push_flowsint(args: argparse.Namespace) -> int:
    from hci_osint.export.flowsint import push_to_flowsint

    store = Store(args.db)
    result = push_to_flowsint(
        store,
        url=args.url,
        email=args.email,
        password=args.password,
        split_by_country=args.split_by_country,
        with_publications=args.with_publications,
    )
    print(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="hci_osint", description="HCI OSINT pipeline")
    p.add_argument("--db", default=str(DEFAULT_DB), help="SQLite database path")
    sub = p.add_subparsers(dest="cmd", required=True)

    def add_io(sp):
        sp.add_argument("--input", default=str(DEFAULT_XLSX))
        sp.add_argument("--limit", type=int, default=None)
        sp.add_argument("--country", default=None)

    sp = sub.add_parser("load", help="Load xlsx into graph DB")
    add_io(sp)
    sp.add_argument("--no-clear", action="store_true")
    sp.set_defaults(func=cmd_load)

    sp = sub.add_parser("run", help="Load (if needed) and run enrichers")
    add_io(sp)
    sp.add_argument(
        "--enrichers",
        default="links,openalex,coauthors,dupes,pubs",
        help="Comma-separated enricher names; 'pubs' = publication set; 'osint' = contacts/socials/whois/breaches",
    )
    sp.add_argument(
        "--osint",
        action="store_true",
        help="Enable unrestricted OSINT pack (contacts, socials, gravatar, whois, hudsonrock, breaches)",
    )
    sp.add_argument("--reload", action="store_true")
    sp.add_argument("--since", default=None, help="YYYY-MM-DD for publications")
    sp.add_argument("--arxiv", action="store_true")
    sp.add_argument("--max-aff", type=int, default=2000, help="Max labs for OpenAlex affiliation search")
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("serve", help="Start web UI")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8765)
    sp.add_argument("--open", action="store_true")
    sp.set_defaults(func=cmd_serve)

    sp = sub.add_parser("feed", help="Refresh publication feed")
    add_io(sp)
    sp.add_argument("--since", default=None)
    sp.add_argument("--arxiv", action="store_true")
    sp.add_argument("--max-aff", type=int, default=2000, help="Max labs for OpenAlex affiliation search")
    sp.add_argument("--open", action="store_true")
    sp.add_argument("--port", type=int, default=8765)
    sp.set_defaults(func=cmd_feed)

    sp = sub.add_parser("xlsx", help="Write enriched xlsx")
    sp.add_argument("--input", default=str(DEFAULT_XLSX))
    sp.add_argument("--out", default=None)
    sp.set_defaults(func=cmd_xlsx)

    sp = sub.add_parser("photos", help="Fetch public leader portraits (Wikidata, Wikipedia, Gravatar)")
    sp.set_defaults(func=cmd_photos)

    sp = sub.add_parser("books", help="Collect OpenAlex books and chapters onto the shelf")
    sp.set_defaults(func=cmd_books)

    sp = sub.add_parser("export-pages", help="Build a static site for GitHub Pages (docs/)")
    sp.add_argument("--out", default="docs")
    sp.set_defaults(func=cmd_export_pages)

    sp = sub.add_parser("export-flowsint", help="Export graph JSON for Flowsint")
    sp.add_argument("--out", default="data/flowsint_graph.json")
    sp.add_argument("--country", default=None)
    sp.add_argument("--with-publications", action="store_true")
    sp.set_defaults(func=cmd_export_flowsint)

    sp = sub.add_parser("push-flowsint", help="Push graph into running Flowsint")
    sp.add_argument("--url", default="http://localhost:5173")
    sp.add_argument("--email", required=True)
    sp.add_argument("--password", required=True)
    sp.add_argument("--split-by-country", action="store_true")
    sp.add_argument("--with-publications", action="store_true")
    sp.set_defaults(func=cmd_push_flowsint)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
