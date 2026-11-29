"""Collect recent publications from OpenAlex for matched leaders and labs."""

from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import date
from typing import Optional
from urllib.parse import quote

from hci_osint.enrichers.base import Enricher, register
from hci_osint.enrichers.openalex_leaders import _oa_params
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType, Publication, PubType
from hci_osint.utils import clamp_pub_date, invert_openalex_abstract, since_date

OPENALEX = "https://api.openalex.org"


def _parse_date(s: Optional[str]) -> Optional[date]:
    if not s:
        return None
    try:
        parts = s.split("-")
        return date(
            int(parts[0]),
            int(parts[1]) if len(parts) > 1 else 1,
            int(parts[2]) if len(parts) > 2 else 1,
        )
    except Exception:
        return None


def _pub_id(doi: Optional[str], oa_id: Optional[str], title: str) -> str:
    if doi:
        return "doi:" + doi.lower().removeprefix("https://doi.org/")
    if oa_id:
        return "oa:" + oa_id.rstrip("/").split("/")[-1]
    return "title:" + hashlib.sha1(title.lower().encode()).hexdigest()[:16]


def work_to_pub(
    work: dict, lab_ids: list[str], country: str, source: str, confidence: float
) -> Publication:
    title = work.get("title") or work.get("display_name") or "(untitled)"
    doi = work.get("doi")
    if doi:
        doi = doi.removeprefix("https://doi.org/")
    authors = ", ".join(
        (a.get("author") or {}).get("display_name") or ""
        for a in (work.get("authorships") or [])[:12]
    )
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


def _labs_needing_affiliation(
    store,
    labs_all: list[Node],
    people: list[Node],
) -> list[Node]:
    """Labs with no coverage path via matched leaders, or zero pubs in DB."""
    # labs that already have a matched OpenAlex leader
    covered_by_author: set[str] = set()
    for p in people:
        if p.data.get("openalex_id") and p.data.get("openalex_status") == "matched":
            for lid in p.data.get("labs") or []:
                covered_by_author.add(lid)
    # also LEADS edges → matched people
    matched_ids = {
        p.id
        for p in people
        if p.data.get("openalex_id") and p.data.get("openalex_status") == "matched"
    }
    with store.connect() as conn:
        if matched_ids:
            ph = ",".join("?" * len(matched_ids))
            for r in conn.execute(
                f"SELECT target FROM edges WHERE type='LEADS' AND source IN ({ph})",
                list(matched_ids),
            ):
                covered_by_author.add(r["target"])
        # labs that already appear in publications
        labs_with_pubs: set[str] = set()
        for r in conn.execute("SELECT lab_ids FROM publications").fetchall():
            try:
                for lid in json.loads(r["lab_ids"] or "[]"):
                    labs_with_pubs.add(lid)
            except Exception:
                pass

    out: list[Node] = []
    for lab in labs_all:
        leaders = lab.data.get("leaders") or []
        has_author_path = lab.id in covered_by_author
        has_pubs = lab.id in labs_with_pubs
        # Need affiliation if: no matched leader path, OR still zero pubs
        if not has_author_path or not has_pubs:
            # skip empty names
            q = lab.label.split("(")[0].strip()
            if len(q) >= 5:
                out.append(lab)
        elif not leaders and not has_pubs:
            out.append(lab)
    # stable unique by id
    seen: set[str] = set()
    unique: list[Node] = []
    for lab in out:
        if lab.id in seen:
            continue
        seen.add(lab.id)
        unique.append(lab)
    return unique


@register
class PubOpenAlexEnricher(Enricher):
    name = "pubs_openalex"
    description = "Fetch recent publications via OpenAlex"
    input_types = ["Individual", "Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        since = self.kwargs.get("since") or since_date(12)
        pubs: list[Publication] = []

        people = self.select_nodes(nodes, "Individual")
        people = [p for p in people if p.data.get("openalex_id")]
        labs_all = (
            self.select_nodes(nodes, "Lab")
            if nodes
            else self.store.get_nodes(type=NodeType.LAB, limit=100_000)
        )

        oa_q = _oa_params()
        select = (
            "id,title,display_name,authorships,publication_date,publication_year,"
            "doi,primary_location,locations,abstract_inverted_index"
        )

        async with HttpClient(self.store, concurrency=6, per_host=3) as http:
            # --- by author, batch up to 50 ids ---
            short_ids = []
            person_by_short = {}
            for p in people:
                short = p.data["openalex_id"].rstrip("/").split("/")[-1]
                short_ids.append(short)
                person_by_short[short] = p

            total_batches = (len(short_ids) + 49) // 50
            self.report(
                f"OpenAlex works for {len(short_ids)} authors since {since}",
                0,
                max(total_batches, 1),
            )

            for bi in range(0, len(short_ids), 50):
                chunk = short_ids[bi : bi + 50]
                filt = "|".join(chunk)
                url = (
                    f"{OPENALEX}/works?filter=author.id:{filt},"
                    f"from_publication_date:{since}"
                    f"&per_page=200&{oa_q}"
                    f"&select={select}"
                )
                cursor = "*"
                pages = 0
                while cursor and pages < 8:
                    page_url = url + f"&cursor={cursor}"
                    data = await http.get_json(page_url)
                    if data.get("_error"):
                        await asyncio.sleep(2)
                        break
                    results = data.get("results") or []
                    for work in results:
                        matched_people = []
                        for a in work.get("authorships") or []:
                            aid = (
                                ((a.get("author") or {}).get("id") or "")
                                .rstrip("/")
                                .split("/")[-1]
                            )
                            if aid in person_by_short:
                                matched_people.append(person_by_short[aid])
                        if not matched_people:
                            continue
                        lab_ids: list[str] = []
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
                self.report(
                    f"author batch {bi // 50 + 1}/{total_batches}",
                    bi // 50 + 1,
                    total_batches,
                )

            # --- affiliation search for labs without coverage ---
            # Prefer all people (not only those with openalex_id) for coverage check
            all_people = self.store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
            aff_labs = _labs_needing_affiliation(self.store, labs_all, all_people)
            max_aff = int(self.kwargs.get("max_affiliation_labs") or 2000)
            if max_aff > 0:
                aff_labs = aff_labs[:max_aff]
            self.report(
                f"Affiliation search for {len(aff_labs)} labs",
                0,
                max(len(aff_labs), 1),
            )

            async def aff_search(i: int, lab: Node) -> list[Publication]:
                q = lab.label.split("(")[0].strip()
                if len(q) < 5:
                    return []
                url = (
                    f"{OPENALEX}/works?filter=raw_affiliation_strings.search:{quote(q)},"
                    f"from_publication_date:{since}"
                    f"&per_page=25&{oa_q}"
                    f"&select={select}"
                )
                data = await http.get_json(url)
                if data.get("_error"):
                    await asyncio.sleep(1.5)
                    return []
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
                self.report(f"aff {lab.label[:40]}", i + 1, len(aff_labs))
                return out

            if aff_labs:
                for start in range(0, len(aff_labs), 10):
                    chunk = aff_labs[start : start + 10]
                    results = await asyncio.gather(
                        *[aff_search(start + j, lab) for j, lab in enumerate(chunk)]
                    )
                    for r in results:
                        pubs.extend(r)
                    await asyncio.sleep(0.3)

        self.store.upsert_publications(pubs)
        self.report(f"OpenAlex publications: {len(pubs)}", len(pubs), len(pubs))
        return []
