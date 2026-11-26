"""Collect publications from DBLP for lab leaders."""

from __future__ import annotations

import asyncio
import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Optional
from urllib.parse import quote

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType, Publication, PubType
from hci_osint.utils import since_date

DBLP = "https://dblp.org"


def _year_ok(year: Optional[str], since_year: int) -> bool:
    try:
        return int(year) >= since_year
    except Exception:
        return False


@register
class PubDblpEnricher(Enricher):
    name = "pubs_dblp"
    description = "Fetch recent publications via DBLP"
    input_types = ["Individual"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        people = self.select_nodes(nodes, "Individual")
        force = bool(self.kwargs.get("force"))
        if not force:
            before = len(people)
            people = [p for p in people if not p.data.get("dblp_pid") and not p.data.get("dblp_status")]
            skipped = before - len(people)
            if skipped:
                self.report(f"Resume: skip {skipped} already queried", 0, len(people))
        since = self.kwargs.get("since") or since_date(12)
        since_year = int(since[:4])
        total = len(people)
        self.report(f"DBLP for {total} people since {since_year}", 0, total)
        if total == 0:
            return []
        pubs: list[Publication] = []

        async with HttpClient(self.store, concurrency=2, per_host=1, timeout=30) as http:
            async def one(i: int, person: Node) -> list[Publication]:
                name = person.label
                # polite pause between calls is enforced by per_host=1 + small concurrency
                search = await http.get(
                    f"{DBLP}/search/author/api?q={quote(name)}&format=json&h=5"
                )
                await asyncio.sleep(1.0)
                out: list[Publication] = []
                if search["error"] or search["status"] >= 400:
                    self.report(f"{name}: search fail", i + 1, total)
                    return out
                import json

                try:
                    data = json.loads(search["text"])
                except Exception:
                    return out
                hits = (((data.get("result") or {}).get("hits") or {}).get("hit")) or []
                if isinstance(hits, dict):
                    hits = [hits]
                if not hits:
                    self.report(f"{name}: no hit", i + 1, total)
                    return out
                info = hits[0].get("info") or {}
                author_url = info.get("url") or ""
                # pid url like https://dblp.org/pid/00/1234
                m = re.search(r"/pid/[\w/.-]+", author_url)
                if not m:
                    self.report(f"{name}: no pid", i + 1, total)
                    return out
                pid_path = m.group(0)
                xml_url = f"{DBLP}{pid_path}.xml"
                xml_resp = await http.get(xml_url)
                await asyncio.sleep(1.0)
                if xml_resp["error"] or xml_resp["status"] >= 400:
                    return out
                try:
                    root = ET.fromstring(xml_resp["text"])
                except ET.ParseError:
                    return out
                for r in root.findall(".//*[@key]"):
                    # publications have year child
                    year_el = r.find("year")
                    title_el = r.find("title")
                    if year_el is None or title_el is None:
                        continue
                    year = year_el.text
                    if not _year_ok(year, since_year):
                        continue
                    title = (title_el.text or "").rstrip(".")
                    authors = ", ".join(
                        a.text for a in r.findall("author") if a.text
                    )[:500]
                    ee = r.find("ee")
                    url = ee.text if ee is not None else None
                    doi = None
                    if url and "doi.org/" in url:
                        doi = url.split("doi.org/", 1)[1]
                    venue_el = r.find("booktitle") if r.find("booktitle") is not None else r.find("journal")
                    venue = venue_el.text if venue_el is not None else ""
                    pub_id = f"doi:{doi.lower()}" if doi else "dblp:" + hashlib.sha1(
                        (title + year).lower().encode()
                    ).hexdigest()[:16]
                    out.append(
                        Publication(
                            id=pub_id,
                            title=title,
                            authors=authors,
                            venue=venue or "",
                            pub_type=PubType.ARTICLE,
                            published=date(int(year), 1, 1),
                            doi=doi,
                            url=url,
                            sources=["dblp"],
                            lab_ids=list(person.data.get("labs") or []),
                            country="",
                            confidence=0.9,
                            is_new=True,
                        )
                    )
                # fill country from first lab
                if out and person.data.get("labs"):
                    lab = self.store.get_node(person.data["labs"][0])
                    if lab:
                        for p in out:
                            p.country = lab.data.get("country") or ""
                self.report(f"{name}: {len(out)} pubs", i + 1, total)
                # cache dblp pid on person
                self.store.update_node_data(
                    person.id, {"dblp_pid": pid_path, "dblp_status": "ok"}
                )
                return out

            # sequential-ish batches of 3; persist after each batch
            for start in range(0, total, 3):
                chunk = people[start : start + 3]
                results = await asyncio.gather(
                    *[one(start + j, p) for j, p in enumerate(chunk)]
                )
                batch: list[Publication] = []
                for r in results:
                    batch.extend(r)
                if batch:
                    self.store.upsert_publications(batch)
                    pubs.extend(batch)
                # mark empty results too so resume skips them
                for p in chunk:
                    if not p.data.get("dblp_status") and not self.store.get_node(p.id).data.get("dblp_pid"):
                        self.store.update_node_data(p.id, {"dblp_status": "empty"})

        self.report(f"DBLP publications: {len(pubs)}", len(pubs), len(pubs))
        return []
