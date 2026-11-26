"""Check lab websites: alive / redirect / domain change / dead."""

from __future__ import annotations

import asyncio
from typing import Optional
from urllib.parse import urlparse

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Finding, Node, NodeType, SiteStatus
from hci_osint.utils import domain_from_url, normalize_url


def classify(original_url: str, result: dict) -> tuple[SiteStatus, dict]:
    info: dict = {
        "original": original_url,
        "final_url": result.get("final_url"),
        "status_code": result.get("status"),
        "error": result.get("error"),
        "from_cache": result.get("from_cache"),
    }
    if result.get("error"):
        err = result["error"].lower()
        if "connect" in err or "name" in err or "dns" in err or "resolve" in err:
            return SiteStatus.DEAD, info
        return SiteStatus.ERROR, info

    code = result.get("status") or 0
    if code == 0:
        return SiteStatus.ERROR, info
    if code >= 400:
        return SiteStatus.DEAD, info

    orig_host = domain_from_url(original_url)
    final_host = domain_from_url(result.get("final_url"))
    if orig_host and final_host and orig_host != final_host:
        return SiteStatus.DOMAIN_CHANGE, info
    if normalize_url(original_url) != normalize_url(result.get("final_url")):
        return SiteStatus.REDIRECT, info
    return SiteStatus.ALIVE, info


def content_match(text: str, lab: Node) -> dict:
    text_l = text.lower()
    name = (lab.label or "").lower()
    hits = {}
    # check significant tokens from lab name (skip short words)
    tokens = [t for t in name.replace("(", " ").replace(")", " ").split() if len(t) > 3]
    name_hit = sum(1 for t in tokens if t in text_l)
    hits["name_tokens_hit"] = name_hit
    hits["name_tokens_total"] = len(tokens)
    leaders = lab.data.get("leaders") or []
    leader_hits = []
    for leader in leaders:
        last = (leader.get("last_name") or "").lower()
        if last and len(last) > 2 and last in text_l:
            leader_hits.append(leader.get("full_name"))
    hits["leader_hits"] = leader_hits
    hits["matched"] = bool(name_hit >= max(1, len(tokens) // 3) or leader_hits)
    return hits


@register
class WebsiteStatusEnricher(Enricher):
    name = "links"
    description = "Check website status for labs"
    input_types = ["Lab"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        labs = self.select_nodes(nodes, "Lab")
        labs = [l for l in labs if l.data.get("website")]
        force = bool(self.kwargs.get("force"))
        if not force:
            pending = [
                l
                for l in labs
                if (l.data.get("site_status") or "не проверен") == "не проверен"
            ]
            skipped = len(labs) - len(pending)
            labs = pending
            if skipped:
                self.report(f"Resume: skip {skipped} already checked", 0, len(labs))
        findings: list[Finding] = []
        total = len(labs)
        self.report(f"Checking {total} websites", 0, total)
        if total == 0:
            return findings

        async with HttpClient(self.store, concurrency=12, per_host=2) as http:
            async def check_one(i: int, lab: Node) -> list[Finding]:
                url = lab.data["website"]
                # Prefer GET so we can also sniff content + store HTML for feed enrichers
                result = await http.get(url, max_body=400_000)
                # Some servers reject GET but accept HEAD — rare; if 405 try HEAD
                if result["status"] == 405:
                    result = await http.head(url)

                status, info = classify(url, result)
                match = {}
                html = ""
                if status in (SiteStatus.ALIVE, SiteStatus.REDIRECT, SiteStatus.DOMAIN_CHANGE):
                    html = result.get("text") or ""
                    if html:
                        match = content_match(html, lab)
                        info["content_match"] = match
                        # stash small excerpt for later RSS discovery
                        self.store.cache_set(
                            f"html:{lab.id}",
                            result["status"],
                            {"x-final-url": result.get("final_url", url)},
                            html[:300_000].encode("utf-8", errors="replace"),
                        )

                patch = {
                    "site_status": status.value,
                    "final_url": info.get("final_url"),
                    "status_code": info.get("status_code"),
                    "site_error": info.get("error"),
                    "content_match": match.get("matched") if match else None,
                }
                self.store.update_node_data(lab.id, patch)

                # also update Website node if present
                site_nodes = [
                    n
                    for n in self.store.neighbors(lab.id, depth=1)[0]
                    if n.type == NodeType.WEBSITE
                ]
                for sn in site_nodes:
                    self.store.update_node_data(
                        sn.id,
                        {
                            "site_status": status.value,
                            "final_url": info.get("final_url"),
                            "status_code": info.get("status_code"),
                        },
                    )

                f = Finding(
                    node_id=lab.id,
                    enricher=self.name,
                    kind="site_status",
                    value=status.value,
                    confidence=1.0 if status != SiteStatus.ERROR else 0.5,
                    source=info.get("final_url") or url,
                    data={**info, "content_match": match},
                )
                self.report(f"{lab.label}: {status.value}", i + 1, total)
                return [f]

            # process in batches; persist findings after each batch for crash-resume
            batch_size = 20
            for start in range(0, total, batch_size):
                batch = labs[start : start + batch_size]
                results = await asyncio.gather(
                    *[check_one(start + j, lab) for j, lab in enumerate(batch)]
                )
                batch_findings: list[Finding] = []
                for fs in results:
                    batch_findings.extend(fs)
                self.store.add_findings(batch_findings)
                findings.extend(batch_findings)
                self.store.set_meta(
                    "links_progress",
                    f"{min(start + batch_size, total)}/{total}",
                )

        return findings
