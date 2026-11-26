"""Email → Gravatar profile (Flowsint email_to_gravatar)."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Optional

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType


@register
class OsintGravatarEnricher(Enricher):
    name = "osint_gravatar"
    description = "Resolve Gravatar profiles for emails"
    input_types = ["Email", "Individual", "Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        emails: list[tuple[str, str]] = []  # (email, owner_node_id)

        if nodes:
            for n in nodes:
                if n.type == NodeType.EMAIL:
                    emails.append((n.data.get("email") or n.label, n.id))
                for em in n.data.get("emails") or []:
                    emails.append((em, n.id))
        else:
            for n in self.store.get_nodes(type=NodeType.EMAIL, limit=100_000):
                emails.append((n.data.get("email") or n.label, n.id))
            for n in self.store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000):
                for em in n.data.get("emails") or []:
                    emails.append((em, n.id))
            for n in self.store.get_nodes(type=NodeType.LAB, limit=100_000):
                for em in n.data.get("emails") or []:
                    emails.append((em, n.id))

        # dedupe by email
        seen = set()
        uniq = []
        for em, oid in emails:
            em = (em or "").lower().strip()
            if not em or em in seen:
                continue
            seen.add(em)
            uniq.append((em, oid))

        total = len(uniq)
        self.report(f"Gravatar for {total} emails", 0, total)
        findings: list[Finding] = []

        async with HttpClient(self.store, concurrency=8, per_host=4) as http:
            async def one(i: int, email: str, owner_id: str) -> list[Finding]:
                out = []
                h = hashlib.md5(email.encode()).hexdigest()
                avatar = f"https://www.gravatar.com/avatar/{h}?d=404"
                resp = await http.request("HEAD", avatar)
                if resp.get("status") != 200:
                    self.report(f"{email}: no", i + 1, total)
                    return out
                profile_url = f"https://www.gravatar.com/{h}.json"
                prof = await http.get_json(profile_url)
                data = {"hash": h, "avatar": avatar, "exists": True}
                if not prof.get("_error") and prof.get("entry"):
                    entry = prof["entry"][0]
                    data.update(
                        {
                            "display_name": entry.get("displayName"),
                            "about_me": entry.get("aboutMe"),
                            "location": entry.get("currentLocation"),
                            "profile_url": entry.get("profileUrl"),
                            "accounts": [
                                {"shortname": a.get("shortname"), "url": a.get("url")}
                                for a in (entry.get("accounts") or [])
                            ],
                        }
                    )
                self.store.update_node_data(owner_id, {"gravatar": data})
                # also update email node if distinct
                email_nodes = self.store.get_nodes(type=NodeType.EMAIL, q=email, limit=5)
                for en in email_nodes:
                    if (en.data.get("email") or en.label).lower() == email:
                        self.store.update_node_data(en.id, {"gravatar": data})
                out.append(
                    Finding(
                        node_id=owner_id,
                        enricher=self.name,
                        kind="gravatar",
                        value=data.get("profile_url") or avatar,
                        confidence=0.95,
                        source=avatar,
                        data=data,
                    )
                )
                self.report(f"{email}: found", i + 1, total)
                return out

            for start in range(0, total, 15):
                chunk = uniq[start : start + 15]
                results = await asyncio.gather(
                    *[one(start + j, em, oid) for j, (em, oid) in enumerate(chunk)]
                )
                for fs in results:
                    findings.extend(fs)

        self.store.add_findings(findings)
        return findings
