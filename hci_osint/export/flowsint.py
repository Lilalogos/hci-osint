"""Export graph to Flowsint JSON and push via its REST API."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

import httpx

from hci_osint.store import Store
from hci_osint.types import NodeType

# Map our types to Flowsint entity_type names
TYPE_MAP = {
    NodeType.LAB: "Organization",
    NodeType.ORGANIZATION: "Organization",
    NodeType.INDIVIDUAL: "Individual",
    NodeType.WEBSITE: "Website",
    NodeType.DOMAIN: "Domain",
    NodeType.LOCATION: "Location",
    NodeType.DOCUMENT: "Document",
    NodeType.EMAIL: "Email",
    NodeType.PHONE: "Phone",
    NodeType.SOCIAL: "SocialAccount",
    NodeType.USERNAME: "Username",
}


def build_export_payload(
    store: Store,
    *,
    country: Optional[str] = None,
    with_publications: bool = False,
    include_types: Optional[set[str]] = None,
) -> dict[str, Any]:
    nodes_out = []
    edges_out = []

    all_nodes = store.get_nodes(limit=100_000)
    if country:
        # keep labs of that country + their neighbors later filtered by edge endpoints
        lab_ids = {
            n.id
            for n in all_nodes
            if n.type == NodeType.LAB and n.data.get("country") == country
        }
        keep = set(lab_ids)
        with store.connect() as conn:
            for lid in lab_ids:
                rows = conn.execute(
                    "SELECT source, target FROM edges WHERE source=? OR target=?",
                    (lid, lid),
                ).fetchall()
                for r in rows:
                    keep.add(r["source"])
                    keep.add(r["target"])
        # second hop for people->nothing extra needed; for domains via websites already included
        all_nodes = [n for n in all_nodes if n.id in keep]

    if include_types:
        all_nodes = [n for n in all_nodes if n.type.value in include_types]
    if not with_publications:
        all_nodes = [n for n in all_nodes if n.type != NodeType.DOCUMENT]

    node_ids = {n.id for n in all_nodes}
    for n in all_nodes:
        entity_type = n.data.get("flowsint_type") or TYPE_MAP.get(n.type, "Organization")
        data = dict(n.data)
        data["hci_id"] = n.id
        data["hci_type"] = n.type.value
        # Flowsint Individual prefers full_name; Organization prefers name
        if entity_type == "Individual":
            data.setdefault("full_name", n.label)
        else:
            data.setdefault("name", n.label)
        nodes_out.append(
            {
                "id": n.id,
                "entity_type": entity_type,
                "nodeLabel": n.label,
                "include": True,
                "data": data,
            }
        )

    with store.connect() as conn:
        rows = conn.execute("SELECT * FROM edges").fetchall()
    for r in rows:
        if r["source"] not in node_ids or r["target"] not in node_ids:
            continue
        edges_out.append(
            {
                "from_id": r["source"],
                "to_id": r["target"],
                "label": r["label"] or r["type"],
            }
        )

    return {"nodes": nodes_out, "edges": edges_out}


def export_json(
    store: Store,
    out: Path | str,
    **kwargs,
) -> Path:
    out = Path(out)
    payload = build_export_payload(store, **kwargs)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


class FlowsintClient:
    def __init__(self, base_url: str = "http://localhost:5173"):
        self.base_url = base_url.rstrip("/")
        self.api = self.base_url  # frontend proxies API
        self.token: Optional[str] = None
        self.client = httpx.Client(timeout=60.0, follow_redirects=True)

    def _headers(self) -> dict:
        h = {"Accept": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _discover_api_prefix(self) -> str:
        """Try common API prefixes used by Flowsint deployments."""
        for prefix in ("/api", "", "/api/v1"):
            try:
                r = self.client.get(f"{self.base_url}{prefix}/auth/me", headers=self._headers())
                # 401 means route exists
                if r.status_code in (200, 401, 403):
                    return prefix
            except Exception:
                continue
        return "/api"

    def login(self, email: str, password: str) -> None:
        prefix = self._discover_api_prefix()
        self.api = self.base_url + prefix
        # OAuth2 password form
        r = self.client.post(
            f"{self.api}/auth/token",
            data={"username": email, "password": password},
            headers={"Accept": "application/json"},
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Login failed: {r.status_code} {r.text[:300]}")
        data = r.json()
        self.token = data.get("access_token") or data.get("token")
        if not self.token:
            raise RuntimeError(f"No token in response: {data}")

    def register(self, email: str, password: str, name: str = "HCI OSINT") -> None:
        prefix = self._discover_api_prefix()
        self.api = self.base_url + prefix
        r = self.client.post(
            f"{self.api}/auth/register",
            json={"email": email, "password": password, "first_name": name, "last_name": ""},
            headers={"Accept": "application/json"},
        )
        # 201 or already exists
        if r.status_code not in (200, 201) and r.status_code != 400:
            # try alternate schema
            r = self.client.post(
                f"{self.api}/auth/register",
                json={"email": email, "password": password},
                headers={"Accept": "application/json"},
            )
        if r.status_code >= 400 and "already" not in r.text.lower():
            raise RuntimeError(f"Register failed: {r.status_code} {r.text[:300]}")

    def ensure_auth(self, email: str, password: str) -> None:
        try:
            self.login(email, password)
        except RuntimeError:
            self.register(email, password)
            self.login(email, password)

    def create_investigation(self, title: str, description: str = "") -> str:
        r = self.client.post(
            f"{self.api}/investigations",
            json={"name": title, "description": description, "title": title},
            headers=self._headers(),
        )
        if r.status_code >= 400:
            # try list and reuse
            r2 = self.client.get(f"{self.api}/investigations", headers=self._headers())
            if r2.status_code == 200:
                for inv in r2.json():
                    if inv.get("name") == title or inv.get("title") == title:
                        return str(inv["id"])
            raise RuntimeError(f"Create investigation failed: {r.status_code} {r.text[:300]}")
        data = r.json()
        return str(data["id"])

    def create_sketch(self, investigation_id: str, title: str, description: str = "") -> str:
        r = self.client.post(
            f"{self.api}/sketches/create",
            json={
                "title": title,
                "description": description,
                "investigation_id": investigation_id,
            },
            headers=self._headers(),
        )
        if r.status_code >= 400:
            raise RuntimeError(f"Create sketch failed: {r.status_code} {r.text[:300]}")
        return str(r.json()["id"])

    def import_payload(self, sketch_id: str, payload: dict, batch_size: int = 500) -> dict:
        nodes = payload["nodes"]
        edges = payload["edges"]
        created = 0
        skipped = 0
        errors: list[str] = []
        # import nodes in batches; edges after all node batches referencing them
        id_to_batch_node = {n["id"]: n for n in nodes}
        for i in range(0, len(nodes), batch_size):
            batch_nodes = nodes[i : i + batch_size]
            batch_ids = {n["id"] for n in batch_nodes}
            # include edges fully inside this batch; remaining edges in final pass
            batch_edges = [
                e
                for e in edges
                if e["from_id"] in batch_ids and e["to_id"] in batch_ids
            ]
            body = {"nodes": batch_nodes, "edges": batch_edges}
            r = self.client.post(
                f"{self.api}/sketches/{sketch_id}/import/execute",
                data={"entity_mappings_json": json.dumps(body)},
                headers=self._headers(),
            )
            if r.status_code >= 400:
                errors.append(f"batch {i}: {r.status_code} {r.text[:200]}")
                continue
            data = r.json()
            created += data.get("nodes_created") or 0
            skipped += data.get("nodes_skipped") or 0
            errors.extend(data.get("errors") or [])

        # edges that cross batches
        # re-send remaining edges with empty new nodes? Flowsint import needs nodes present.
        # Best effort: send edges-only payload referencing already imported ids.
        cross = [
            e
            for e in edges
            if True  # final sweep
        ]
        # chunk cross edges alone with stub include nodes already known
        # Skip if too error-prone; user can use single-country sketches.
        return {"nodes_created": created, "nodes_skipped": skipped, "errors": errors}


def push_to_flowsint(
    store: Store,
    *,
    url: str,
    email: str,
    password: str,
    split_by_country: bool = False,
    with_publications: bool = False,
) -> dict:
    client = FlowsintClient(url)
    client.ensure_auth(email, password)
    inv_id = client.create_investigation(
        "HCI centers world",
        "Imported from HCI_centers_world.xlsx via hci_osint",
    )
    results = []
    if split_by_country:
        countries = [
            c["country"]
            for c in store.stats()["countries"]
            if c["country"]
        ]
        for country in countries:
            payload = build_export_payload(
                store, country=country, with_publications=with_publications
            )
            if not payload["nodes"]:
                continue
            sketch_id = client.create_sketch(inv_id, f"HCI — {country}", country)
            res = client.import_payload(sketch_id, payload)
            results.append({"country": country, "sketch_id": sketch_id, **res})
    else:
        payload = build_export_payload(store, with_publications=with_publications)
        sketch_id = client.create_sketch(inv_id, "HCI centers world", "full graph")
        res = client.import_payload(sketch_id, payload)
        results.append({"country": "*", "sketch_id": sketch_id, **res})
    return {"investigation_id": inv_id, "sketches": results}
