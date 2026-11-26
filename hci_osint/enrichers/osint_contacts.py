"""Harvest emails, phones and social links from lab website HTML (public pages)."""

from __future__ import annotations

import asyncio
import re
from typing import Optional
from urllib.parse import urlparse

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType
from hci_osint.utils import node_id

EMAIL_RE = re.compile(
    r"(?:mailto:)?([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})",
    re.I,
)
PHONE_RE = re.compile(
    r"(?:tel:\+?\d[\d\-().\s]{6,}\d)|(?:\+\d{1,3}[\s\-()]*\d(?:[\d\s\-().]{6,}\d))",
    re.I,
)
SOCIAL_HOSTS = {
    "twitter.com": "twitter",
    "x.com": "twitter",
    "linkedin.com": "linkedin",
    "github.com": "github",
    "gitlab.com": "gitlab",
    "facebook.com": "facebook",
    "instagram.com": "instagram",
    "youtube.com": "youtube",
    "scholar.google.com": "google_scholar",
    "orcid.org": "orcid",
    "researchgate.net": "researchgate",
    "academia.edu": "academia",
    "medium.com": "medium",
    "mastodon.social": "mastodon",
    "bsky.app": "bluesky",
}

SKIP_EMAIL_SUFFIXES = (
    "example.com",
    "email.com",
    "domain.com",
    "sentry.io",
    "wixpress.com",
    "schema.org",
    "googleapis.com",
    "gstatic.com",
    "w3.org",
)


def _clean_phone(raw: str) -> Optional[str]:
    raw = raw.replace("tel:", "").strip()
    digits = re.sub(r"[^\d+]", "", raw)
    if len(re.sub(r"\D", "", digits)) < 8:
        return None
    return digits


def _extract(html: str, base_url: str) -> dict:
    emails = set()
    for m in EMAIL_RE.finditer(html):
        em = m.group(1).lower().strip(".")
        if any(em.endswith(s) for s in SKIP_EMAIL_SUFFIXES):
            continue
        if em.endswith((".png", ".jpg", ".gif", ".svg", ".webp", ".css", ".js")):
            continue
        emails.add(em)

    phones = set()
    for m in PHONE_RE.finditer(html):
        ph = _clean_phone(m.group(0))
        if ph:
            phones.add(ph)

    socials = []
    href_re = re.compile(r'href=["\']([^"\']+)["\']', re.I)
    seen = set()
    for href in href_re.findall(html):
        try:
            host = (urlparse(href).hostname or "").lower()
        except Exception:
            continue
        if host.startswith("www."):
            host = host[4:]
        for sh, platform in SOCIAL_HOSTS.items():
            if host == sh or host.endswith("." + sh):
                if href not in seen:
                    seen.add(href)
                    socials.append({"platform": platform, "url": href})
                break
    return {"emails": sorted(emails), "phones": sorted(phones), "socials": socials}


@register
class OsintContactsEnricher(Enricher):
    name = "osint_contacts"
    description = "Extract emails, phones, social links from lab websites"
    input_types = ["Lab", "Website"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        labs = self.select_nodes(nodes, "Lab")
        labs = [l for l in labs if l.data.get("website")]
        total = len(labs)
        self.report(f"OSINT contacts for {total} labs", 0, total)
        findings: list[Finding] = []
        new_nodes: list[Node] = []
        new_edges: list[Edge] = []

        async with HttpClient(self.store, concurrency=12, per_host=2) as http:
            async def one(i: int, lab: Node) -> list[Finding]:
                out: list[Finding] = []
                html = ""
                cached = self.store.cache_get(f"html:{lab.id}")
                base = lab.data.get("final_url") or lab.data.get("website")
                if cached and cached.get("body"):
                    html = cached["body"].decode("utf-8", errors="replace")
                    base = cached["headers"].get("x-final-url") or base
                else:
                    resp = await http.get(base or lab.data["website"])
                    if not resp["error"] and resp["status"] < 400:
                        html = resp["text"]
                        base = resp["final_url"]
                if not html:
                    self.report(f"{lab.label}: no html", i + 1, total)
                    return out

                extracted = _extract(html, base or "")
                patch = {
                    "emails": extracted["emails"],
                    "phones": extracted["phones"],
                    "social_links": extracted["socials"],
                }
                self.store.update_node_data(lab.id, patch)

                for em in extracted["emails"]:
                    eid = node_id("email", em)
                    new_nodes.append(
                        Node(
                            id=eid,
                            type=NodeType.EMAIL,
                            label=em,
                            data={"email": em, "flowsint_type": "Email"},
                        )
                    )
                    new_edges.append(
                        Edge(
                            id=node_id("edge", lab.id, "HAS_EMAIL", eid),
                            source=lab.id,
                            target=eid,
                            type=EdgeType.HAS_EMAIL,
                            label="HAS_EMAIL",
                        )
                    )
                    out.append(
                        Finding(
                            node_id=lab.id,
                            enricher=self.name,
                            kind="email",
                            value=em,
                            confidence=0.85,
                            source=base or "",
                        )
                    )
                    # also attach to leaders if email local-part matches last name
                    for leader in lab.data.get("leaders") or []:
                        last = (leader.get("last_name") or "").lower()
                        local = em.split("@")[0].lower()
                        if last and len(last) > 2 and last in local:
                            # find person node
                            pid = node_id("person", leader["full_name"])
                            if self.store.get_node(pid):
                                new_edges.append(
                                    Edge(
                                        id=node_id("edge", pid, "HAS_EMAIL", eid),
                                        source=pid,
                                        target=eid,
                                        type=EdgeType.HAS_EMAIL,
                                        label="HAS_EMAIL",
                                    )
                                )
                                self.store.update_node_data(
                                    pid,
                                    {
                                        "emails": list(
                                            set(
                                                (self.store.get_node(pid).data.get("emails") or [])
                                                + [em]
                                            )
                                        )
                                    },
                                )

                for ph in extracted["phones"]:
                    pid = node_id("phone", ph)
                    new_nodes.append(
                        Node(
                            id=pid,
                            type=NodeType.PHONE,
                            label=ph,
                            data={"number": ph, "flowsint_type": "Phone"},
                        )
                    )
                    new_edges.append(
                        Edge(
                            id=node_id("edge", lab.id, "HAS_PHONE", pid),
                            source=lab.id,
                            target=pid,
                            type=EdgeType.HAS_PHONE,
                            label="HAS_PHONE",
                        )
                    )
                    out.append(
                        Finding(
                            node_id=lab.id,
                            enricher=self.name,
                            kind="phone",
                            value=ph,
                            confidence=0.7,
                            source=base or "",
                        )
                    )

                for soc in extracted["socials"]:
                    sid = node_id("social", soc["platform"], soc["url"])
                    new_nodes.append(
                        Node(
                            id=sid,
                            type=NodeType.SOCIAL,
                            label=f"{soc['platform']}: {soc['url']}",
                            data={
                                "platform": soc["platform"],
                                "url": soc["url"],
                                "flowsint_type": "SocialAccount",
                            },
                        )
                    )
                    new_edges.append(
                        Edge(
                            id=node_id("edge", lab.id, "HAS_SOCIAL", sid),
                            source=lab.id,
                            target=sid,
                            type=EdgeType.HAS_SOCIAL,
                            label="HAS_SOCIAL",
                        )
                    )
                    out.append(
                        Finding(
                            node_id=lab.id,
                            enricher=self.name,
                            kind="social_link",
                            value=soc["url"],
                            confidence=0.9,
                            source=base or "",
                            data=soc,
                        )
                    )

                self.report(
                    f"{lab.label}: {len(extracted['emails'])}e "
                    f"{len(extracted['phones'])}p {len(extracted['socials'])}s",
                    i + 1,
                    total,
                )
                return out

            for start in range(0, total, 15):
                chunk = labs[start : start + 15]
                results = await asyncio.gather(
                    *[one(start + j, lab) for j, lab in enumerate(chunk)]
                )
                for fs in results:
                    findings.extend(fs)

        if new_nodes:
            self.store.upsert_nodes(new_nodes)
        if new_edges:
            self.store.upsert_edges(new_edges)
        self.store.add_findings(findings)
        return findings
