"""Optional breach lookups via HaveIBeenPwned and/or Dehashed (API keys required).

Env:
  HIBP_API_KEY   — https://haveibeenpwned.com/API/Key
  DEHASHED_API_KEY — https://dehashed.com/api
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Optional

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType


@register
class OsintBreachesEnricher(Enricher):
    name = "osint_breaches"
    description = "HIBP / Dehashed breach lookup for emails and usernames"
    input_types = ["Email", "Username", "Individual"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        hibp_key = self.kwargs.get("hibp_api_key") or os.getenv("HIBP_API_KEY")
        dehashed_key = self.kwargs.get("dehashed_api_key") or os.getenv("DEHASHED_API_KEY")
        if not hibp_key and not dehashed_key:
            self.report(
                "osint_breaches skipped: set HIBP_API_KEY and/or DEHASHED_API_KEY",
                0,
                0,
            )
            return []

        targets: list[tuple[str, str, str]] = []  # kind, value, owner

        def collect(n: Node) -> None:
            if n.type == NodeType.EMAIL:
                targets.append(("email", n.data.get("email") or n.label, n.id))
            elif n.type == NodeType.USERNAME:
                targets.append(("username", n.data.get("username") or n.label, n.id))
            else:
                for em in n.data.get("emails") or []:
                    targets.append(("email", em, n.id))
                for u in n.data.get("usernames") or []:
                    targets.append(("username", u, n.id))

        if nodes:
            for n in nodes:
                collect(n)
        else:
            for t in (NodeType.EMAIL, NodeType.USERNAME, NodeType.INDIVIDUAL):
                for n in self.store.get_nodes(type=t, limit=100_000):
                    collect(n)

        seen = set()
        uniq = []
        for kind, value, oid in targets:
            key = (kind, value.lower())
            if value and key not in seen:
                seen.add(key)
                uniq.append((kind, value, oid))

        total = len(uniq)
        self.report(f"Breach lookup for {total} targets", 0, total)
        findings: list[Finding] = []

        async with HttpClient(self.store, concurrency=2, per_host=1, timeout=30) as http:
            for i, (kind, value, owner_id) in enumerate(uniq):
                breach_data: dict = {}

                if hibp_key and kind == "email":
                    # HIBP rate limit: ~1.5s between calls on paid keys; be polite
                    headers = {
                        "hibp-api-key": hibp_key,
                        "user-agent": "HCI-OSINT",
                    }
                    # httpx client uses default headers; pass via request kwargs
                    url = f"https://haveibeenpwned.com/api/v3/breachedaccount/{value}?truncateResponse=false"
                    # bypass shared get_json to set custom headers
                    key = http.cache_key("GET", url + "|hibp")
                    cached = self.store.cache_get(key)
                    if cached:
                        import json as _json

                        body = (cached.get("body") or b"").decode("utf-8", errors="replace")
                        try:
                            data = _json.loads(body) if body else []
                            status = cached["status"]
                        except Exception:
                            data, status = [], 0
                    else:
                        assert http._client is not None
                        try:
                            resp = await http._client.get(url, headers=headers)
                            status = resp.status_code
                            text = resp.text
                            self.store.cache_set(key, status, dict(resp.headers), text)
                            data = resp.json() if status == 200 else []
                        except Exception as e:
                            status = 0
                            data = []
                            self.report(f"{value}: HIBP error {e}", i + 1, total)
                    await asyncio.sleep(1.6)
                    if status == 200 and data:
                        breach_data["hibp"] = [
                            {
                                "Name": b.get("Name"),
                                "Domain": b.get("Domain"),
                                "BreachDate": b.get("BreachDate"),
                                "DataClasses": b.get("DataClasses"),
                            }
                            for b in data
                        ]
                    elif status == 404:
                        breach_data.setdefault("hibp", [])

                if dehashed_key:
                    query = f"email:{value}" if kind == "email" else f"username:{value}"
                    try:
                        assert http._client is not None
                        resp = await http._client.post(
                            "https://api.dehashed.com/v2/search",
                            headers={
                                "Dehashed-Api-Key": dehashed_key,
                                "Content-Type": "application/json",
                            },
                            content=json.dumps({"query": query}),
                        )
                        if resp.status_code == 200:
                            entries = resp.json().get("entries") or []
                            breach_data["dehashed"] = [
                                {
                                    "email": e.get("email"),
                                    "username": e.get("username"),
                                    "name": e.get("name"),
                                    "phone": e.get("phone"),
                                    "database": e.get("database"),
                                    # never store password hashes/plaintext in findings by default
                                    "has_password": bool(e.get("password") or e.get("hashed_password")),
                                }
                                for e in entries[:50]
                            ]
                    except Exception as e:
                        breach_data["dehashed_error"] = str(e)
                    await asyncio.sleep(0.5)

                hits = bool(breach_data.get("hibp")) or bool(breach_data.get("dehashed"))
                if hits:
                    self.store.update_node_data(
                        owner_id, {"breaches": breach_data, "breached": True}
                    )
                    findings.append(
                        Finding(
                            node_id=owner_id,
                            enricher=self.name,
                            kind="breach_hit",
                            value=value,
                            confidence=0.95,
                            source="hibp/dehashed",
                            data=breach_data,
                        )
                    )
                    self.report(f"{value}: BREACHED", i + 1, total)
                else:
                    findings.append(
                        Finding(
                            node_id=owner_id,
                            enricher=self.name,
                            kind="breach_clean",
                            value=value,
                            confidence=0.7,
                            source="hibp/dehashed",
                            data=breach_data,
                        )
                    )
                    self.report(f"{value}: clean", i + 1, total)

        self.store.add_findings(findings)
        return findings
