"""Domain → WHOIS (Flowsint domain_to_whois)."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from hci_osint.enrichers.base import Enricher, register
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType
from hci_osint.utils import node_id


def _as_list(v: Any) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    return [v]


@register
class OsintWhoisEnricher(Enricher):
    name = "osint_whois"
    description = "WHOIS lookup for domains"
    input_types = ["Domain"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        domains = self.select_nodes(nodes, "Domain")
        total = len(domains)
        self.report(f"WHOIS for {total} domains", 0, total)
        findings: list[Finding] = []
        new_nodes: list[Node] = []
        new_edges: list[Edge] = []

        def lookup(domain: str) -> dict:
            try:
                import whois
            except ImportError:
                return {"error": "python-whois not installed"}
            try:
                w = whois.whois(domain)
            except Exception as e:
                return {"error": str(e)}
            if not w:
                return {"error": "empty"}
            emails = []
            for e in _as_list(w.emails):
                if e and isinstance(e, str):
                    emails.append(e.lower())
            creation = _as_list(w.creation_date)
            expiration = _as_list(w.expiration_date)
            return {
                "registrar": str(w.registrar) if w.registrar else None,
                "org": str(w.org) if w.org else None,
                "name": str(w.name) if getattr(w, "name", None) else None,
                "city": str(w.city) if w.city else None,
                "country": str(w.country) if w.country else None,
                "emails": emails,
                "name_servers": [str(ns) for ns in _as_list(w.name_servers)],
                "creation_date": creation[0].isoformat() if creation and hasattr(creation[0], "isoformat") else str(creation[0]) if creation else None,
                "expiration_date": expiration[0].isoformat() if expiration and hasattr(expiration[0], "isoformat") else str(expiration[0]) if expiration else None,
            }

        for i, dom in enumerate(domains):
            domain = dom.data.get("domain") or dom.label
            info = await asyncio.to_thread(lookup, domain)
            if info.get("error"):
                findings.append(
                    Finding(
                        node_id=dom.id,
                        enricher=self.name,
                        kind="whois_error",
                        value=info["error"],
                        confidence=0.0,
                        source="whois",
                    )
                )
                self.report(f"{domain}: {info['error']}", i + 1, total)
                continue

            self.store.update_node_data(dom.id, {"whois": info})
            findings.append(
                Finding(
                    node_id=dom.id,
                    enricher=self.name,
                    kind="whois",
                    value=info.get("registrar") or info.get("org") or "ok",
                    confidence=0.9,
                    source="whois",
                    data=info,
                )
            )
            for em in info.get("emails") or []:
                eid = node_id("email", em)
                new_nodes.append(
                    Node(
                        id=eid,
                        type=NodeType.EMAIL,
                        label=em,
                        data={"email": em, "from": "whois", "flowsint_type": "Email"},
                    )
                )
                new_edges.append(
                    Edge(
                        id=node_id("edge", dom.id, "HAS_EMAIL", eid),
                        source=dom.id,
                        target=eid,
                        type=EdgeType.HAS_EMAIL,
                        label="HAS_EMAIL",
                    )
                )
            self.report(f"{domain}: ok", i + 1, total)

        if new_nodes:
            self.store.upsert_nodes(new_nodes)
        if new_edges:
            self.store.upsert_edges(new_edges)
        self.store.add_findings(findings)
        return findings
