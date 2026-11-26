"""Find co-authorship links between leaders via OpenAlex works."""

from __future__ import annotations

import asyncio
import urllib.parse
from collections import defaultdict
from typing import Optional

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType
from hci_osint.utils import node_id, since_date

OPENALEX = "https://api.openalex.org"
MAILTO = "hci-osint@local.research"


@register
class CoauthorLinksEnricher(Enricher):
    name = "coauthors"
    description = "Link leaders who co-authored recent papers"
    input_types = ["Individual"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        people = self.select_nodes(nodes, "Individual")
        people = [p for p in people if p.data.get("openalex_id")]
        if not people:
            self.report("No OpenAlex-matched people; run openalex first", 0, 0)
            return []

        oa_to_person = {
            (p.data["openalex_id"] or "").rstrip("/").split("/")[-1]: p for p in people
        }
        # also keep full URL form
        for p in people:
            full = p.data.get("openalex_id") or ""
            oa_to_person[full] = p

        since = self.kwargs.get("since") or since_date(12)
        findings: list[Finding] = []
        # pair -> count + sample titles
        pairs: dict[tuple[str, str], dict] = defaultdict(
            lambda: {"count": 0, "titles": []}
        )

        total = len(people)
        self.report(f"Fetching recent works for {total} authors since {since}", 0, total)

        async with HttpClient(self.store, concurrency=6, per_host=3) as http:
            async def fetch_works(i: int, person: Node) -> None:
                oa = person.data["openalex_id"]
                short = oa.rstrip("/").split("/")[-1]
                url = (
                    f"{OPENALEX}/works?filter=author.id:{short},"
                    f"from_publication_date:{since}"
                    f"&per_page=50&select=id,title,authorships,publication_date,doi"
                    f"&mailto={MAILTO}"
                )
                data = await http.get_json(url)
                for work in data.get("results") or []:
                    author_ids = []
                    for a in work.get("authorships") or []:
                        aid = (a.get("author") or {}).get("id") or ""
                        short_a = aid.rstrip("/").split("/")[-1]
                        if short_a in oa_to_person or aid in oa_to_person:
                            author_ids.append(short_a)
                    # unique pairs among matched authors
                    uniq = sorted(set(author_ids))
                    for a in range(len(uniq)):
                        for b in range(a + 1, len(uniq)):
                            key = (uniq[a], uniq[b])
                            pairs[key]["count"] += 1
                            title = work.get("title") or ""
                            if title and len(pairs[key]["titles"]) < 5:
                                pairs[key]["titles"].append(title)
                self.report(f"{person.label}: works fetched", i + 1, total)

            batch = 15
            for start in range(0, total, batch):
                chunk = people[start : start + batch]
                await asyncio.gather(
                    *[fetch_works(start + j, p) for j, p in enumerate(chunk)]
                )

        edges: list[Edge] = []
        lab_pairs: dict[tuple[str, str], int] = defaultdict(int)

        for (a_short, b_short), info in pairs.items():
            pa = oa_to_person.get(a_short)
            pb = oa_to_person.get(b_short)
            if not pa or not pb or pa.id == pb.id:
                continue
            eid = node_id("edge", pa.id, "COAUTHOR", pb.id)
            edges.append(
                Edge(
                    id=eid,
                    source=pa.id,
                    target=pb.id,
                    type=EdgeType.COAUTHOR,
                    label="COAUTHOR",
                    data={
                        "count": info["count"],
                        "titles": info["titles"],
                        "since": since,
                    },
                )
            )
            findings.append(
                Finding(
                    node_id=pa.id,
                    enricher=self.name,
                    kind="coauthor",
                    value=pb.label,
                    confidence=1.0,
                    source="openalex",
                    data={"peer_id": pb.id, "count": info["count"], "titles": info["titles"]},
                )
            )
            # lab-lab links
            for la in pa.data.get("labs") or []:
                for lb in pb.data.get("labs") or []:
                    if la != lb:
                        key = tuple(sorted([la, lb]))
                        lab_pairs[key] += info["count"]

        for (la, lb), count in lab_pairs.items():
            eid = node_id("edge", la, "COAUTHOR", lb)
            edges.append(
                Edge(
                    id=eid,
                    source=la,
                    target=lb,
                    type=EdgeType.COAUTHOR,
                    label="COAUTHOR",
                    data={"count": count, "via": "leaders", "since": since},
                )
            )

        if edges:
            self.store.upsert_edges(edges)
        self.store.add_findings(findings)
        self.report(f"Created {len(edges)} coauthor edges", len(edges), len(edges))
        return findings
