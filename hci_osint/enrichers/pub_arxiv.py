"""Optional arXiv cs.HC preprint fetch for lab leaders."""

from __future__ import annotations

import asyncio
import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Node, Publication, PubType
from hci_osint.utils import since_date

ARXIV = "http://export.arxiv.org/api/query"
ATOM = "{http://www.w3.org/2005/Atom}"


@register
class PubArxivEnricher(Enricher):
    name = "pubs_arxiv"
    description = "Fetch cs.HC preprints from arXiv for leaders"
    input_types = ["Individual"]

    async def run(self, nodes: Optional[list[Node]] = None):
        if not self.kwargs.get("arxiv", False):
            self.report("arXiv skipped (pass --arxiv to enable)", 0, 0)
            return []

        people = self.select_nodes(nodes, "Individual")
        since = self.kwargs.get("since") or since_date(12)
        since_d = date.fromisoformat(since)
        total = len(people)
        self.report(f"arXiv cs.HC for {total} people", 0, total)
        pubs: list[Publication] = []

        async with HttpClient(self.store, concurrency=1, per_host=1, timeout=40) as http:
            for i, person in enumerate(people):
                last = person.data.get("last_name") or person.label.split()[-1]
                if len(last) < 2:
                    continue
                q = f'cat:cs.HC AND au:"{last}"'
                url = f"{ARXIV}?search_query={quote(q)}&start=0&max_results=20&sortBy=submittedDate&sortOrder=descending"
                resp = await http.get(url)
                await asyncio.sleep(3.1)
                if resp["error"] or resp["status"] >= 400:
                    self.report(f"{person.label}: fail", i + 1, total)
                    continue
                try:
                    root = ET.fromstring(resp["text"])
                except ET.ParseError:
                    continue
                for entry in root.findall(f"{ATOM}entry"):
                    title = (entry.findtext(f"{ATOM}title") or "").strip()
                    title = re.sub(r"\s+", " ", title)
                    published = entry.findtext(f"{ATOM}published") or ""
                    try:
                        pub_d = datetime.fromisoformat(published.replace("Z", "+00:00")).date()
                    except Exception:
                        continue
                    if pub_d < since_d:
                        continue
                    authors = ", ".join(
                        a.findtext(f"{ATOM}name") or ""
                        for a in entry.findall(f"{ATOM}author")
                    )
                    # only keep if our person last name appears
                    if last.lower() not in authors.lower():
                        continue
                    arxiv_id = (entry.findtext(f"{ATOM}id") or "").rsplit("/", 1)[-1]
                    abs_url = entry.findtext(f"{ATOM}id")
                    from hci_osint.utils import clean_abstract

                    summary = clean_abstract(entry.findtext(f"{ATOM}summary") or "")
                    pubs.append(
                        Publication(
                            id=f"arxiv:{arxiv_id}",
                            title=title,
                            authors=authors,
                            venue="arXiv cs.HC",
                            pub_type=PubType.PREPRINT,
                            published=pub_d,
                            arxiv_id=arxiv_id,
                            url=abs_url,
                            sources=["arxiv"],
                            lab_ids=list(person.data.get("labs") or []),
                            country="",
                            confidence=0.7,
                            is_new=True,
                            data={"abstract": summary} if summary else {},
                        )
                    )
                self.report(f"{person.label}", i + 1, total)

        # fill countries
        for p in pubs:
            if p.lab_ids:
                lab = self.store.get_node(p.lab_ids[0])
                if lab:
                    p.country = lab.data.get("country") or ""

        self.store.upsert_publications(pubs)
        self.report(f"arXiv publications: {len(pubs)}", len(pubs), len(pubs))
        return []
