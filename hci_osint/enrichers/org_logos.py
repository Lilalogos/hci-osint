"""Attach institution favicons to organization and lab nodes.

The mark comes from the site's public favicon, keyed by the hostname of the
lab website. Organizations use the most common hostname among their labs.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote, urlparse

import httpx

from hci_osint.store import Store
from hci_osint.types import NodeType

LOGO_DIR = Path(__file__).resolve().parents[1] / "web" / "static" / "photos" / "logos"
JUNK_SUFFIXES = (
    "google.com",
    "googleusercontent.com",
    "github.io",
    "github.com",
    "gitlab.io",
    "medium.com",
    "wordpress.com",
    "blogspot.com",
    "wixsite.com",
    "notion.site",
    "notion.so",
    "linkedin.com",
    "facebook.com",
    "youtube.com",
    "twitter.com",
    "x.com",
    "wikipedia.org",
    "researchgate.net",
    "sharepoint.com",
    "dropbox.com",
    "weebly.com",
    "carrd.co",
)
UA = "HCI-OSINT/1.0 (institution logos; https://github.com/Lilalogos/hci-osint)"


def host_of(url: str) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def junk_host(host: str) -> bool:
    return not host or any(host == suffix or host.endswith("." + suffix) for suffix in JUNK_SUFFIXES)


def favicon_url(host: str) -> str:
    return (
        "https://t2.gstatic.com/faviconV2?client=SOCIAL&type=FAVICON"
        f"&fallback_opts=TYPE,SIZE,URL&url={quote('https://' + host, safe='')}&size=128"
    )


def _pick_host(hosts: list[str]) -> str:
    ranked = Counter(host for host in hosts if not junk_host(host))
    if not ranked:
        return ""
    # Most common host; shorter name wins a tie (closer to the institution root).
    return sorted(ranked, key=lambda host: (-ranked[host], len(host), host))[0]


async def collect_org_logos(store: Store, progress=None) -> dict:
    labs = {node.id: node for node in store.get_nodes(type=NodeType.LAB, limit=100_000)}
    orgs = {node.id: node for node in store.get_nodes(type=NodeType.ORGANIZATION, limit=100_000)}
    lab_hosts: dict[str, str] = {}
    org_hosts: dict[str, list[str]] = defaultdict(list)
    for lab in labs.values():
        host = host_of(lab.data.get("website") or "")
        if host:
            lab_hosts[lab.id] = host
    with store.connect() as conn:
        rows = conn.execute("SELECT source, target FROM edges WHERE type='PART_OF'").fetchall()
    for row in rows:
        host = lab_hosts.get(row["source"])
        if host and row["target"] in orgs:
            org_hosts[row["target"]].append(host)

    chosen: dict[str, str] = {}
    for org_id, hosts in org_hosts.items():
        host = _pick_host(hosts)
        if host:
            chosen[org_id] = host
    for lab_id, host in lab_hosts.items():
        if not junk_host(host):
            chosen[lab_id] = host

    hosts = sorted(set(chosen.values()))
    saved: dict[str, str] = {}
    if progress:
        progress(f"Favicons for {len(hosts)} hosts", 0, len(hosts))
    LOGO_DIR.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(12)
    default_digest = None

    async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, timeout=20) as client:
        async def one(index: int, host: str) -> None:
            nonlocal default_digest
            dest = LOGO_DIR / f"{host.replace('/', '_')}.png"
            if dest.exists() and dest.stat().st_size > 200:
                saved[host] = f"static/photos/logos/{dest.name}"
                return
            async with sem:
                try:
                    resp = await client.get(favicon_url(host))
                except httpx.HTTPError:
                    return
            body = resp.content
            digest = hashlib.sha1(body).hexdigest()
            if default_digest is None and host == "example.com":
                default_digest = digest
            if resp.status_code != 200 or len(body) < 200 or not body.startswith(b"\x89PNG"):
                return
            if digest == "2d7c9b60d1e2b4f4726141de2e4ab738110b9287":
                return
            dest.write_bytes(body)
            saved[host] = f"static/photos/logos/{dest.name}"
            if progress and index % 80 == 0:
                progress(f"Favicons {index}/{len(hosts)}", index, len(hosts))

        await asyncio.gather(*(one(i, host) for i, host in enumerate(hosts)))

    written = 0
    for node_id, host in chosen.items():
        url = saved.get(host)
        if not url:
            continue
        node = orgs.get(node_id) or labs.get(node_id)
        if not node or node.data.get("photo") == url:
            if node and node.data.get("photo") == url:
                written += 1
            continue
        # Do not replace a person's portrait; labs and orgs had no photos.
        if node.type == NodeType.INDIVIDUAL:
            continue
        store.update_node_data(
            node_id,
            {"photo": url, "photo_source": "logo", "photo_host": host, "photo_checked": True},
        )
        written += 1
    if progress:
        progress(f"Logos on {written} nodes", written, len(chosen))
    return {"hosts": len(hosts), "files": len(saved), "nodes": written}
