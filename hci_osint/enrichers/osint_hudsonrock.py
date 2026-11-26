"""Hudson Rock Infostealer OSINT API (as in Flowsint).

Public endpoint: https://cavalier.hudsonrock.com/api/json/v2/osint-tools/
Looks up emails / usernames / domains in stealer-log intelligence.
"""

from __future__ import annotations

import asyncio
from typing import Optional
from urllib.parse import quote

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType

HR = "https://cavalier.hudsonrock.com/api/json/v2/osint-tools"


@register
class OsintHudsonRockEnricher(Enricher):
    name = "osint_hudsonrock"
    description = "Hudson Rock stealer-log OSINT for emails, usernames, domains"
    input_types = ["Email", "Username", "Domain", "Individual", "Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        queries: list[tuple[str, str, str]] = []  # (kind, value, owner_id)

        def add_from_node(n: Node) -> None:
            if n.type == NodeType.EMAIL:
                queries.append(("email", n.data.get("email") or n.label, n.id))
            elif n.type == NodeType.USERNAME:
                queries.append(("username", n.data.get("username") or n.label, n.id))
            elif n.type == NodeType.DOMAIN:
                queries.append(("domain", n.data.get("domain") or n.label, n.id))
            else:
                for em in n.data.get("emails") or []:
                    queries.append(("email", em, n.id))
                for u in n.data.get("usernames") or []:
                    queries.append(("username", u, n.id))

        if nodes:
            for n in nodes:
                add_from_node(n)
        else:
            for t in (NodeType.EMAIL, NodeType.USERNAME, NodeType.DOMAIN):
                for n in self.store.get_nodes(type=t, limit=100_000):
                    add_from_node(n)
            for n in self.store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000):
                add_from_node(n)

        # dedupe
        seen = set()
        uniq = []
        for kind, value, oid in queries:
            key = (kind, value.lower())
            if not value or key in seen:
                continue
            seen.add(key)
            uniq.append((kind, value, oid))

        total = len(uniq)
        self.report(f"Hudson Rock for {total} queries", 0, total)
        findings: list[Finding] = []

        async with HttpClient(self.store, concurrency=4, per_host=2, timeout=30) as http:
            async def one(i: int, kind: str, value: str, owner_id: str) -> list[Finding]:
                out = []
                if kind == "email":
                    url = f"{HR}/search-by-email?email={quote(value)}"
                elif kind == "username":
                    url = f"{HR}/search-by-username?username={quote(value)}"
                else:
                    url = f"{HR}/search-by-domain?domain={quote(value)}"
                data = await http.get_json(url)
                await asyncio.sleep(0.4)
                if data.get("_error"):
                    self.report(f"{value}: error", i + 1, total)
                    return out
                total_svc = data.get("total") or data.get("total_user_services") or 0
                stealers = data.get("stealers") or []
                if not total_svc and not stealers:
                    self.report(f"{value}: clean", i + 1, total)
                    out.append(
                        Finding(
                            node_id=owner_id,
                            enricher=self.name,
                            kind="hudsonrock_clean",
                            value=value,
                            confidence=0.8,
                            source=url,
                        )
                    )
                    return out

                summary = {
                    "total": total_svc,
                    "stealers": [
                        {
                            "computer_name": s.get("computer_name"),
                            "os": s.get("operating_system"),
                            "date_compromised": s.get("date_compromised"),
                            "ip": s.get("ip"),
                            "stealer_family": s.get("stealer_family"),
                            "malware_path": s.get("malware_path"),
                        }
                        for s in stealers[:20]
                    ],
                }
                self.store.update_node_data(
                    owner_id,
                    {
                        "hudsonrock": summary,
                        "breached": True,
                    },
                )
                out.append(
                    Finding(
                        node_id=owner_id,
                        enricher=self.name,
                        kind="hudsonrock_hit",
                        value=f"{total_svc} services / {len(stealers)} stealers",
                        confidence=0.9,
                        source=url,
                        data=summary,
                    )
                )
                # mark related email node
                if kind == "email":
                    for en in self.store.get_nodes(type=NodeType.EMAIL, q=value, limit=3):
                        if (en.data.get("email") or en.label).lower() == value.lower():
                            self.store.update_node_data(
                                en.id, {"hudsonrock": summary, "breached": True}
                            )
                self.report(f"{value}: HIT {total_svc}", i + 1, total)
                return out

            for start in range(0, total, 6):
                chunk = uniq[start : start + 6]
                results = await asyncio.gather(
                    *[one(start + j, k, v, o) for j, (k, v, o) in enumerate(chunk)]
                )
                for fs in results:
                    findings.extend(fs)

        self.store.add_findings(findings)
        return findings
