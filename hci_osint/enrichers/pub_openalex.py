"""Collect recent publications from OpenAlex for matched leaders and labs."""

from __future__ import annotations

import asyncio
import hashlib
import re
from datetime import date
from typing import Optional

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType, Publication, PubType
from hci_osint.utils import clamp_pub_date, invert_openalex_abstract, since_date

OPENALEX = "https://api.openalex.org"
MAILTO = "hci-osint@local.research"


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        parts = s.split("-")
        return date(int(parts[0]), int(parts[1]) if len(parts) > 1 else 1, int(parts[2]) if len(parts) > 2 else 1)
    except Exception:
        return None


def _pub_id(doi: Optional[str], oa_id: Optional[str], title: str) -> str:
    if doi:
        return "doi:" + doi.lower().removeprefix("https://doi.org/")
    if oa_id:
        return "oa:" + oa_id.rstrip("/").split("/")[-1]
    return "title:" + hashlib.sha1(title.lower().encode()).hexdigest()[:16]


def work_to_pub(work: dict, lab_ids: list[str], country: str, source: str, confidence: float) -> Publication:
    title = work.get("title") or work.get("display_name") or "(untitled)"
    doi = work.get("doi")
    if doi:
        doi = doi.removeprefix("https://doi.org/")
    authors = ", ".join(
        (a.get("author") or {}).get("display_name") or ""
        for a in (work.get("authorships") or [])[:12]
    )
    venue = ""
    loc = work.get("primary_location") or {}
    source_obj = loc.get("source") or {}
    venue = source_obj.get("display_name") or ""
    pub_date = clamp_pub_date(
        _parse_date(work.get("publication_date") or str(work.get("publication_year") or ""))
    )
    is_preprint = False
    for loc2 in work.get("locations") or []:
        src = (loc2.get("source") or {}).get("display_name") or ""
        if "arxiv" in src.lower():
            is_preprint = True
    oa_id = work.get("id")
    abstract = invert_openalex_abstract(work.get("abstract_inverted_index"))
    data: dict = {"openalex_id": oa_id}
    if abstract:
        data["abstract"] = abstract
    return Publication(
        id=_pub_id(doi, oa_id, title),
        title=title,
        authors=authors,
        venue=venue,
        pub_type=PubType.PREPRINT if is_preprint else PubType.ARTICLE,
        published=pub_date,
        doi=doi,
        url=(loc.get("landing_page_url") or (f"https://doi.org/{doi}" if doi else oa_id)),
        sources=[source],
        lab_ids=lab_ids,
        country=country,
        confidence=confidence,
        is_new=True,
        data=data,
    )


@register
class PubOpenAlexEnricher(Enricher):
    name = "pubs_openalex"
    description = "Fetch recent publications via OpenAlex"
    input_types = ["Individual", "Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        since = self.kwargs.get("since") or since_date(12)
        findings: list[Finding] = []
        pubs: list[Publication] = []

        people = self.select_nodes(nodes, "Individual")
        people = [p for p in people if p.data.get("openalex_id")]
        labs_all = self.select_nodes(nodes, "Lab") if nodes else self.store.get_nodes(type=NodeType.LAB, limit=100_000)

        async with HttpClient(self.store, concurrency=6, per_host=3) as http:
            # --- by author, batch up to 50 ids ---
            short_ids = []
            person_by_short = {}
            for p in people:
                short = p.data["openalex_id"].rstrip("/").split("/")[-1]
                short_ids.append(short)
                person_by_short[short] = p

            total_batches = (len(short_ids) + 49) // 50
            self.report(f"OpenAlex works for {len(short_ids)} authors since {since}", 0, max(total_batches, 1))

            for bi in range(0, len(short_ids), 50):
                chunk = short_ids[bi : bi + 50]
                filt = "|".join(chunk)
                url = (
                    f"{OPENALEX}/works?filter=author.id:{filt},"
                    f"from_publication_date:{since}"
                    f"&per_page=200&mailto={MAILTO}"
                    f"&select=id,title,display_name,authorships,publication_date,publication_year,doi,primary_location,locations,abstract_inverted_index"
                )
                # paginate a bit
                cursor = "*"
                pages = 0
                while cursor and pages < 5:
                    page_url = url + f"&cursor={cursor}"
                    data = await http.get_json(page_url)
                    results = data.get("results") or []
                    for work in results:
                        # which of our authors?
                        matched_people = []
                        for a in work.get("authorships") or []:
                            aid = ((a.get("author") or {}).get("id") or "").rstrip("/").split("/")[-1]
                            if aid in person_by_short:
                                matched_people.append(person_by_short[aid])
                        if not matched_people:
                            continue
                        lab_ids = []
                        country = ""
                        for mp in matched_people:
                            for lid in mp.data.get("labs") or []:
                                if lid not in lab_ids:
                                    lab_ids.append(lid)
                            if not country:
                                for lid in mp.data.get("labs") or []:
                                    lab = self.store.get_node(lid)
                                    if lab:
                                        country = lab.data.get("country") or ""
                                        break
                        pubs.append(
                            work_to_pub(work, lab_ids, country, "openalex", 0.95)
                        )
                    meta = data.get("meta") or {}
                    cursor = meta.get("next_cursor")
                    if not results:
                        break
                    pages += 1
                self.report(f"author batch {bi // 50 + 1}/{total_batches}", bi // 50 + 1, total_batches)

            # --- labs without leaders: affiliation search (capped) ---
            labs_no_leaders = [
                l for l in labs_all
                if not (l.data.get("leaders") or [])
            ]
            # limit affiliation searches to keep API polite
            max_aff = int(self.kwargs.get("max_affiliation_labs", 80))
            labs_no_leaders = labs_no_leaders[:max_aff]
            self.report(f"Affiliation search for {len(labs_no_leaders)} labs", 0, max(len(labs_no_leaders), 1))

            async def aff_search(i: int, lab: Node) -> list[Publication]:
                q = lab.label.split("(")[0].strip()
                if len(q) < 5:
                    return []
                from urllib.parse import quote

                url = (
                    f"{OPENALEX}/works?filter=raw_affiliation_strings.search:{quote(q)},"
                    f"from_publication_date:{since}"
                    f"&per_page=25&mailto={MAILTO}"
                )
                data = await http.get_json(url)
                out = []
                for work in data.get("results") or []:
                    out.append(
                        work_to_pub(
                            work,
                            [lab.id],
                            lab.data.get("country") or "",
                            "openalex_affiliation",
                            0.55,
                        )
                    )
                self.report(f"aff {lab.label[:40]}", i + 1, len(labs_no_leaders))
                return out

            if labs_no_leaders:
                for start in range(0, len(labs_no_leaders), 10):
                    chunk = labs_no_leaders[start : start + 10]
                    results = await asyncio.gather(
                        *[aff_search(start + j, lab) for j, lab in enumerate(chunk)]
                    )
                    for r in results:
                        pubs.extend(r)

        # update lab publication counts
        counts: dict[str, int] = {}
        for p in pubs:
            for lid in p.lab_ids:
                counts[lid] = counts.get(lid, 0) + 1
        for lid, c in counts.items():
            lab = self.store.get_node(lid)
            if lab:
                prev = lab.data.get("pub_count_12m") or 0
                self.store.update_node_data(lid, {"pub_count_12m": prev + c})

        self.store.upsert_publications(pubs)
        findings.append(
            Finding(
                node_id="meta",
                enricher=self.name,
                kind="pubs_fetched",
                value=str(len(pubs)),
                confidence=1.0,
                source="openalex",
                data={"since": since, "count": len(pubs)},
            )
        )
        # don't store meta finding on missing node — skip if no node
        self.report(f"OpenAlex publications: {len(pubs)}", len(pubs), len(pubs))
        return []
