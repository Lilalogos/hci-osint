"""Username → social accounts (Flowsint Maigret/Sherlock style).

Uses a built-in probe of common platforms; optionally shells out to `maigret`
or `sherlock` if installed on PATH.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Optional
from urllib.parse import quote

from hci_osint.enrichers.base import Enricher, register
from hci_osint.http_client import HttpClient
from hci_osint.types import Edge, EdgeType, Finding, Node, NodeType
from hci_osint.utils import node_id

# platform -> url template with {u} (lean set — academic / research-relevant)
PROBES = {
    "github": "https://github.com/{u}",
    "gitlab": "https://gitlab.com/{u}",
    "twitter": "https://x.com/{u}",
    "reddit": "https://www.reddit.com/user/{u}",
    "keybase": "https://keybase.io/{u}",
    "devto": "https://dev.to/{u}",
    "medium": "https://medium.com/@{u}",
}


def usernames_from_person(person: Node) -> list[str]:
    """Derive likely usernames from a person's name."""
    full = person.data.get("full_name") or person.label
    # strip accents lightly
    full = full.replace("'", "").replace("'", "").replace(".", " ")
    parts = [p for p in re.split(r"\s+", full) if p and p.isalpha()]
    if not parts:
        return []
    first = parts[0].lower()
    last = parts[-1].lower()
    candidates = {
        first + last,
        first + "." + last,
        first + "_" + last,
        first[0] + last,
        last + first[0],
        last,
        first,
    }
    # also from existing openalex / dblp if any
    if person.data.get("orcid"):
        m = re.search(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", str(person.data["orcid"]))
        if m:
            candidates.add(m.group(1))
    return [c for c in candidates if 2 < len(c) < 40]


@register
class OsintSocialsEnricher(Enricher):
    name = "osint_socials"
    description = "Probe social platforms for leader usernames (+ maigret/sherlock if installed)"
    input_types = ["Individual"]

    async def run(self, nodes: Optional[list[Node]] = None) -> list[Finding]:
        people = self.select_nodes(nodes, "Individual")
        force = bool(self.kwargs.get("force"))
        if not force:
            before = len(people)
            people = [p for p in people if not p.data.get("social_accounts")]
            skipped = before - len(people)
            if skipped:
                self.report(f"Resume: skip {skipped} with socials", 0, len(people))
        total = len(people)
        use_maigret = self.kwargs.get("maigret", True) and shutil.which("maigret")
        use_sherlock = self.kwargs.get("sherlock", False) and shutil.which("sherlock")
        self.report(
            f"OSINT socials for {total} people"
            f"{' +maigret' if use_maigret else ''}{' +sherlock' if use_sherlock else ''}",
            0,
            total,
        )
        if total == 0:
            return []
        findings: list[Finding] = []
        new_nodes: list[Node] = []
        new_edges: list[Edge] = []

        async with HttpClient(self.store, concurrency=10, per_host=2, timeout=12) as http:
            async def probe_username(username: str) -> list[dict]:
                hits = []
                for platform, tmpl in PROBES.items():
                    url = tmpl.format(u=quote(username))
                    resp = await http.get(url, use_cache=True, max_body=80_000)
                    status = resp.get("status") or 0
                    if resp.get("error") or status in (0, 404, 410):
                        continue
                    if status >= 400:
                        continue
                    text = (resp.get("text") or "").lower()
                    final = (resp.get("final_url") or url).lower()
                    soft404 = any(
                        x in text
                        for x in (
                            "page not found",
                            "user not found",
                            "doesn't exist",
                            "does not exist",
                            "sorry, this page",
                            "account suspended",
                            "couldn't find",
                            "could not find",
                            "no such user",
                            "not found",
                            "404",
                            "sign up",
                            "create your account",
                            "join twitter",
                            "join x",
                        )
                    )
                    if soft404:
                        continue
                    # username must still appear in final URL for most platforms
                    u_l = username.lower()
                    if platform in (
                        "github",
                        "gitlab",
                        "instagram",
                        "reddit",
                        "youtube",
                        "keybase",
                        "devto",
                        "aboutme",
                        "tiktok",
                        "twitch",
                        "pinterest",
                        "steam",
                    ):
                        if u_l not in final:
                            continue
                    if platform == "twitter" and u_l not in final and "/home" in final:
                        continue
                    # require some profile signal in body when HTML is present
                    if text and platform in ("github", "gitlab"):
                        if '"login"' not in text and u_l not in text and "repositories" not in text:
                            # github 404-ish SPA still returns 200 sometimes
                            if "not found" in text or "404" in text:
                                continue
                    hits.append(
                        {
                            "platform": platform,
                            "url": resp.get("final_url") or url,
                            "username": username,
                            "source": "probe",
                        }
                    )
                return hits

            def run_maigret(username: str) -> list[dict]:
                out_file = Path(f"/tmp/report_{username}_simple.json")
                try:
                    subprocess.run(
                        ["maigret", username, "-J", "simple", "-fo", "/tmp"],
                        capture_output=True,
                        text=True,
                        timeout=120,
                    )
                except Exception:
                    return []
                if not out_file.exists():
                    return []
                try:
                    raw = json.loads(out_file.read_text(encoding="utf-8"))
                except Exception:
                    return []
                hits = []
                for platform, profile in raw.items():
                    if profile.get("status", {}).get("status") != "Claimed":
                        continue
                    status = profile.get("status") or {}
                    url = status.get("url") or profile.get("url_user")
                    if url:
                        hits.append(
                            {
                                "platform": platform,
                                "url": url,
                                "username": username,
                                "source": "maigret",
                            }
                        )
                return hits

            async def one(i: int, person: Node) -> list[Finding]:
                out: list[Finding] = []
                unames = usernames_from_person(person)
                # prefer shortest distinctive ones first (cap at 2 for speed)
                unames = sorted(set(unames), key=lambda u: (len(u), u))[:2]
                all_hits = []
                for u in unames:
                    uid = node_id("user", u)
                    new_nodes.append(
                        Node(
                            id=uid,
                            type=NodeType.USERNAME,
                            label=u,
                            data={"username": u, "flowsint_type": "Username"},
                        )
                    )
                    new_edges.append(
                        Edge(
                            id=node_id("edge", person.id, "HAS_USERNAME", uid),
                            source=person.id,
                            target=uid,
                            type=EdgeType.HAS_USERNAME,
                            label="HAS_USERNAME",
                        )
                    )
                    hits = await probe_username(u)
                    if use_maigret:
                        # run in thread to not block loop too hard
                        extra = await asyncio.to_thread(run_maigret, u)
                        hits.extend(extra)
                    all_hits.extend(hits)

                # dedupe by url
                seen = set()
                socials = []
                for h in all_hits:
                    if h["url"] in seen:
                        continue
                    seen.add(h["url"])
                    socials.append(h)
                    sid = node_id("social", h["platform"], h["url"])
                    new_nodes.append(
                        Node(
                            id=sid,
                            type=NodeType.SOCIAL,
                            label=f"{h['platform']}: {h.get('username', '')}",
                            data={**h, "flowsint_type": "SocialAccount"},
                        )
                    )
                    new_edges.append(
                        Edge(
                            id=node_id("edge", person.id, "HAS_SOCIAL", sid),
                            source=person.id,
                            target=sid,
                            type=EdgeType.HAS_SOCIAL,
                            label="HAS_SOCIAL",
                        )
                    )
                    out.append(
                        Finding(
                            node_id=person.id,
                            enricher=self.name,
                            kind="social_account",
                            value=h["url"],
                            confidence=0.6 if h.get("source") != "maigret" else 0.85,
                            source=h.get("source", "probe"),
                            data=h,
                        )
                    )

                self.store.update_node_data(
                    person.id,
                    {
                        "usernames": unames,
                        "social_accounts": socials,
                    },
                )
                self.report(f"{person.label}: {len(socials)} accounts", i + 1, total)
                return out

            for start in range(0, total, 5):
                chunk = people[start : start + 5]
                results = await asyncio.gather(
                    *[one(start + j, p) for j, p in enumerate(chunk)]
                )
                for fs in results:
                    findings.extend(fs)

        if new_nodes:
            self.store.upsert_nodes(new_nodes)
        if new_edges:
            self.store.upsert_edges(new_edges)
        self.store.add_findings(findings)
        return findings
