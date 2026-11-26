"""Find duplicate labs: shared URLs, fuzzy names, shared leaders."""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from rapidfuzz import fuzz

from hci_osint.enrichers.base import Enricher, register
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType
from hci_osint.utils import node_id, normalize_url


@register
class DuplicatesEnricher(Enricher):
    name = "dupes"
    description = "Detect duplicate labs and shared leaders"
    input_types = ["Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        labs = self.select_nodes(nodes, "Lab")
        findings: list[Finding] = []
        edges: list[Edge] = []

        # --- shared URLs ---
        by_url: dict[str, list[Node]] = defaultdict(list)
        for lab in labs:
            url = normalize_url(lab.data.get("website"))
            if url:
                by_url[url].append(lab)

        for url, group in by_url.items():
            if len(group) < 2:
                continue
            expected = all(g.data.get("is_catalog_page") for g in group)
            kind = "shared_url_expected" if expected else "shared_url_suspect"
            for i, a in enumerate(group):
                peers = [g.label for g in group if g.id != a.id]
                findings.append(
                    Finding(
                        node_id=a.id,
                        enricher=self.name,
                        kind=kind,
                        value=url,
                        confidence=0.9 if not expected else 1.0,
                        source=url,
                        data={"peers": peers, "peer_ids": [g.id for g in group if g.id != a.id]},
                    )
                )
                self.store.update_node_data(
                    a.id,
                    {
                        "possible_duplicate": not expected,
                        "shared_url_group": url,
                        "duplicate_reason": kind,
                    },
                )
                if not expected:
                    for b in group[i + 1 :]:
                        edges.append(
                            Edge(
                                id=node_id("edge", a.id, "DUP", b.id),
                                source=a.id,
                                target=b.id,
                                type=EdgeType.POSSIBLE_DUPLICATE,
                                label="POSSIBLE_DUPLICATE",
                                data={"reason": "shared_url", "url": url},
                            )
                        )

        # --- fuzzy names within same organization ---
        by_org: dict[str, list[Node]] = defaultdict(list)
        for lab in labs:
            org = (lab.data.get("organization") or "").split(",")[0].strip().lower()
            by_org[org].append(lab)

        for org, group in by_org.items():
            if len(group) < 2:
                continue
            for i, a in enumerate(group):
                for b in group[i + 1 :]:
                    score = fuzz.token_sort_ratio(a.label.lower(), b.label.lower())
                    # also compare without parenthetical abbreviations
                    a_clean = a.label.split("(")[0].strip()
                    b_clean = b.label.split("(")[0].strip()
                    score = max(score, fuzz.token_sort_ratio(a_clean.lower(), b_clean.lower()))
                    if score >= 90 and a.id != b.id:
                        findings.append(
                            Finding(
                                node_id=a.id,
                                enricher=self.name,
                                kind="fuzzy_name",
                                value=b.label,
                                confidence=score / 100.0,
                                source="rapidfuzz",
                                data={"peer_id": b.id, "score": score, "org": org},
                            )
                        )
                        self.store.update_node_data(
                            a.id,
                            {
                                "possible_duplicate": True,
                                "duplicate_reason": "fuzzy_name",
                            },
                        )
                        edges.append(
                            Edge(
                                id=node_id("edge", a.id, "DUP", b.id),
                                source=a.id,
                                target=b.id,
                                type=EdgeType.POSSIBLE_DUPLICATE,
                                label="POSSIBLE_DUPLICATE",
                                data={"reason": "fuzzy_name", "score": score},
                            )
                        )

        # --- shared leaders across labs ---
        people = self.store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
        for person in people:
            labs_led = person.data.get("labs") or []
            if len(labs_led) < 2:
                # also check graph edges
                neigh, edges_n = self.store.neighbors(person.id, depth=1)
                labs_led = [n.id for n in neigh if n.type == NodeType.LAB]
            if len(labs_led) < 2:
                continue
            findings.append(
                Finding(
                    node_id=person.id,
                    enricher=self.name,
                    kind="shared_leader",
                    value=", ".join(labs_led),
                    confidence=1.0,
                    source="graph",
                    data={"lab_ids": labs_led},
                )
            )
            for lab_id in labs_led:
                findings.append(
                    Finding(
                        node_id=lab_id,
                        enricher=self.name,
                        kind="shared_leader",
                        value=person.label,
                        confidence=1.0,
                        source=person.id,
                        data={"person_id": person.id, "lab_ids": labs_led},
                    )
                )

        if edges:
            self.store.upsert_edges(edges)
        self.store.add_findings(findings)
        self.report(f"Duplicate findings: {len(findings)}", len(findings), len(findings))
        return findings
