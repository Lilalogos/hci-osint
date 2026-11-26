"""Discover and parse RSS/Atom feeds from lab websites."""

from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import urljoin, urlparse

import feedparser
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Node, NodeType, Publication, PubType
from hci_osint.utils import since_date

FEED_HINTS = (
    "/feed",
    "/rss.xml",
    "/atom.xml",
    "/index.xml",
    "/feed.xml",
    "/rss",
    "/news/feed",
    "/blog/feed",
    "/feed/rss",
)


def discover_feed_urls(html: str, base_url: str) -> list[str]:
    urls: list[str] = []
    try:
        tree = HTMLParser(html)
    except Exception:
        return urls
    for node in tree.css('link[rel="alternate"]'):
        typ = (node.attributes.get("type") or "").lower()
        href = node.attributes.get("href")
        if href and ("rss" in typ or "atom" in typ or "xml" in typ):
            urls.append(urljoin(base_url, href))
    # also absolute guesses
    parsed = urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    for hint in FEED_HINTS:
        urls.append(origin + hint)
    # dedupe preserve order
    seen = set()
    out = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out[:12]


def parse_feed_date(entry) -> Optional[date]:
    from hci_osint.utils import clamp_pub_date

    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            try:
                return clamp_pub_date(date(t.tm_year, t.tm_mon, t.tm_mday))
            except Exception:
                pass
    return None


def entry_abstract(entry) -> str:
    from hci_osint.utils import clean_abstract

    for key in ("summary", "description"):
        val = entry.get(key)
        if val:
            return clean_abstract(val)
    content = entry.get("content")
    if isinstance(content, list) and content:
        return clean_abstract(content[0].get("value") or "")
    return ""


@register
class PubSiteFeedsEnricher(Enricher):
    name = "pubs_feeds"
    description = "Discover RSS/Atom feeds on lab sites"
    input_types = ["Lab"]

    async def run(self, nodes: Optional[list[Node]] = None):
        labs = self.select_nodes(nodes, "Lab")
        labs = [l for l in labs if l.data.get("website")]
        since = date.fromisoformat(self.kwargs.get("since") or since_date(12))
        total = len(labs)
        self.report(f"Feed discovery for {total} labs", 0, total)
        pubs: list[Publication] = []

        async with HttpClient(self.store, concurrency=10, per_host=2) as http:
            async def one(i: int, lab: Node) -> list[Publication]:
                out: list[Publication] = []
                base = lab.data.get("final_url") or lab.data.get("website")
                # reuse cached HTML if present
                cached = self.store.cache_get(f"html:{lab.id}")
                html = ""
                if cached and cached.get("body"):
                    html = cached["body"].decode("utf-8", errors="replace")
                    base = cached["headers"].get("x-final-url") or base
                else:
                    resp = await http.get(base)
                    if not resp["error"] and resp["status"] < 400:
                        html = resp["text"]
                        base = resp["final_url"]
                if not html:
                    self.report(f"{lab.label}: no html", i + 1, total)
                    return out

                candidates = discover_feed_urls(html, base)
                found_feed = None
                feed_body = None
                for fu in candidates:
                    resp = await http.get(fu, max_body=300_000)
                    if resp["error"] or resp["status"] >= 400:
                        continue
                    text = resp["text"]
                    if "<rss" in text[:2000].lower() or "<feed" in text[:2000].lower() or "xmlns" in text[:500]:
                        parsed = feedparser.parse(text)
                        if parsed.entries:
                            found_feed = fu
                            feed_body = parsed
                            break
                if not feed_body:
                    self.report(f"{lab.label}: no feed", i + 1, total)
                    return out

                self.store.update_node_data(lab.id, {"feed_url": found_feed})
                for entry in feed_body.entries[:40]:
                    pub_d = parse_feed_date(entry)
                    if pub_d and pub_d < since:
                        continue
                    title = (entry.get("title") or "").strip()
                    if not title:
                        continue
                    link = entry.get("link")
                    authors = ""
                    if entry.get("author"):
                        authors = entry.get("author")
                    pub_id = "feed:" + hashlib.sha1(
                        (title + (link or "")).lower().encode()
                    ).hexdigest()[:16]
                    abstract = entry_abstract(entry)
                    out.append(
                        Publication(
                            id=pub_id,
                            title=title,
                            authors=authors,
                            venue=lab.label,
                            pub_type=PubType.NEWS,
                            published=pub_d,
                            url=link,
                            sources=["rss"],
                            lab_ids=[lab.id],
                            country=lab.data.get("country") or "",
                            confidence=0.6,
                            is_new=True,
                            data={"abstract": abstract} if abstract else {},
                        )
                    )
                self.report(f"{lab.label}: {len(out)} feed items", i + 1, total)
                return out

            for start in range(0, total, 15):
                chunk = labs[start : start + 15]
                results = await asyncio.gather(
                    *[one(start + j, lab) for j, lab in enumerate(chunk)]
                )
                for r in results:
                    pubs.extend(r)

        self.store.upsert_publications(pubs)
        self.report(f"Feed items: {len(pubs)}", len(pubs), len(pubs))
        return []
