"""Crawl Publications/News pages (Flowsint-style website crawl) and extract DOIs/arXiv."""

from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import date
from typing import Optional
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient, USER_AGENT
from hci_osint.types import Node, Publication, PubType
from hci_osint.utils import since_date

DOI_RE = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Z0-9]+\b", re.I)
ARXIV_RE = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf)/|arXiv:)(\d{4}\.\d{4,5})(?:v\d+)?",
    re.I,
)
PUB_LINK_RE = re.compile(
    r"(publication|publications|papers|paper|news|blog|research|outputs|"
    r"публикац|новост|статьи|articles)",
    re.I,
)
YEAR_RE = re.compile(r"\b(20[2-3]\d)\b")


async def allowed_by_robots(http: HttpClient, url: str, cache: dict) -> bool:
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin in cache:
        rp = cache[origin]
    else:
        robots_url = origin + "/robots.txt"
        resp = await http.get(robots_url, use_cache=True)
        rp = RobotFileParser()
        if not resp["error"] and resp["status"] < 400:
            rp.parse(resp["text"].splitlines())
        else:
            rp.parse([])
        cache[origin] = rp
    try:
        return rp.can_fetch(USER_AGENT, url)
    except Exception:
        return True


def extract_pub_links(html: str, base: str) -> list[str]:
    try:
        tree = HTMLParser(html)
    except Exception:
        return []
    links = []
    for a in tree.css("a[href]"):
        href = a.attributes.get("href") or ""
        text = (a.text() or "") + " " + href
        if PUB_LINK_RE.search(text):
            full = urljoin(base, href)
            if urlparse(full).scheme in ("http", "https"):
                links.append(full)
    # dedupe
    seen = set()
    out = []
    for u in links:
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out[:8]


def extract_items(html: str, base: str, lab: Node, since_year: int) -> list[Publication]:
    pubs: list[Publication] = []
    from datetime import date as _date

    from hci_osint.utils import clamp_pub_date, clean_abstract

    # Do NOT allow year+1 — that created fake dates like 2027-01-01 from event titles.
    today = _date.today()
    max_year = today.year
    dois = set(m.group(0).rstrip(".)],") for m in DOI_RE.finditer(html))
    arxivs = set(m.group(1) for m in ARXIV_RE.finditer(html))

    for doi in list(dois)[:30]:
        pubs.append(
            Publication(
                id=f"doi:{doi.lower()}",
                title=f"DOI {doi}",
                venue=lab.label,
                pub_type=PubType.ARTICLE,
                doi=doi,
                url=f"https://doi.org/{doi}",
                sources=["site_crawl"],
                lab_ids=[lab.id],
                country=lab.data.get("country") or "",
                confidence=0.5,
                is_new=True,
            )
        )
    for aid in list(arxivs)[:20]:
        pubs.append(
            Publication(
                id=f"arxiv:{aid}",
                title=f"arXiv {aid}",
                venue="arXiv",
                pub_type=PubType.PREPRINT,
                arxiv_id=aid,
                url=f"https://arxiv.org/abs/{aid}",
                sources=["site_crawl"],
                lab_ids=[lab.id],
                country=lab.data.get("country") or "",
                confidence=0.5,
                is_new=True,
            )
        )

    # Heuristic: list items / headings with a recent year and a link
    try:
        tree = HTMLParser(html)
    except Exception:
        return pubs
    for el in tree.css("li, article, .post, h2, h3"):
        text = (el.text() or "").strip()
        if len(text) < 20 or len(text) > 400:
            continue
        years = [int(y) for y in YEAR_RE.findall(text) if since_year <= int(y) <= max_year]
        if not years:
            continue
        # skip if already covered by DOI in same text
        if DOI_RE.search(text):
            continue
        a = el.css_first("a[href]")
        link = urljoin(base, a.attributes.get("href")) if a else None
        title = text.split("\n")[0][:240]
        pub_id = "crawl:" + hashlib.sha1(title.lower().encode()).hexdigest()[:16]
        pub_d = clamp_pub_date(date(max(years), 1, 1))
        if pub_d is None and max(years) > today.year:
            # Future event / symposium year in title — skip, not a published news item
            continue
        snippet = clean_abstract(text, limit=400)
        if snippet == title or snippet.startswith(title[:40]):
            # rest of block after title line as abstract
            rest = "\n".join(text.split("\n")[1:]).strip()
            snippet = clean_abstract(rest or text, limit=400)
        pubs.append(
            Publication(
                id=pub_id,
                title=title,
                venue=lab.label,
                pub_type=PubType.NEWS,
                published=pub_d,
                url=link,
                sources=["site_crawl"],
                lab_ids=[lab.id],
                country=lab.data.get("country") or "",
                confidence=0.35,
                is_new=True,
                data={"abstract": snippet} if snippet and snippet != title else {},
            )
        )
        if len(pubs) > 60:
            break
    return pubs


@register
class PubSiteCrawlerEnricher(Enricher):
    name = "pubs_crawl"
    description = "Crawl Publications/News pages for DOIs and titles"
    input_types = ["Lab"]

    async def run(self, nodes: Optional[list[Node]] = None):
        labs = self.select_nodes(nodes, "Lab")
        labs = [l for l in labs if l.data.get("website") and l.data.get("site_status") in (None, "жив", "редирект", "смена домена", "не проверен")]
        # Prefer labs marked alive; still try unchecked
        since = self.kwargs.get("since") or since_date(12)
        since_year = int(since[:4])
        total = len(labs)
        self.report(f"Crawling publication pages for {total} labs", 0, total)
        pubs: list[Publication] = []
        robots_cache: dict = {}

        async with HttpClient(self.store, concurrency=8, per_host=2) as http:
            async def one(i: int, lab: Node) -> list[Publication]:
                out: list[Publication] = []
                base = lab.data.get("final_url") or lab.data.get("website")
                cached = self.store.cache_get(f"html:{lab.id}")
                html = ""
                if cached and cached.get("body"):
                    html = cached["body"].decode("utf-8", errors="replace")
                    base = cached["headers"].get("x-final-url") or base
                else:
                    if not await allowed_by_robots(http, base, robots_cache):
                        self.report(f"{lab.label}: robots deny", i + 1, total)
                        return out
                    resp = await http.get(base)
                    if resp["error"] or resp["status"] >= 400:
                        self.report(f"{lab.label}: fail", i + 1, total)
                        return out
                    html = resp["text"]
                    base = resp["final_url"]

                pages = [(base, html)]
                for link in extract_pub_links(html, base)[:3]:
                    if not await allowed_by_robots(http, link, robots_cache):
                        continue
                    resp = await http.get(link)
                    if not resp["error"] and resp["status"] < 400:
                        pages.append((resp["final_url"], resp["text"]))

                for page_url, page_html in pages:
                    out.extend(extract_items(page_html, page_url, lab, since_year))

                # Resolve DOI metadata via OpenAlex for a few
                resolved = []
                for p in out:
                    if p.doi and p.title.startswith("DOI "):
                        from hci_osint.http_client import HttpClient as _

                        meta = await http.get_json(
                            f"https://api.openalex.org/works/doi:{p.doi}?mailto=hci-osint@local.research"
                        )
                        if not meta.get("_error") and meta.get("title"):
                            p.title = meta["title"]
                            p.confidence = 0.85
                            p.sources = list(set(p.sources + ["openalex"]))
                            authors = ", ".join(
                                (a.get("author") or {}).get("display_name") or ""
                                for a in (meta.get("authorships") or [])[:10]
                            )
                            p.authors = authors
                            venue = ((meta.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
                            p.venue = venue or p.venue
                    resolved.append(p)

                self.report(f"{lab.label}: {len(resolved)} items", i + 1, total)
                return resolved

            for start in range(0, total, 10):
                chunk = labs[start : start + 10]
                results = await asyncio.gather(
                    *[one(start + j, lab) for j, lab in enumerate(chunk)]
                )
                for r in results:
                    pubs.extend(r)

        self.store.upsert_publications(pubs)
        self.report(f"Crawl publications: {len(pubs)}", len(pubs), len(pubs))
        return []
