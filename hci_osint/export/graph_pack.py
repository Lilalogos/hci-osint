"""Compact cobweb JSON. The API still returns the expanded shape."""

from __future__ import annotations

# Short keys inside a packed node. Keep in sync with pages-api.js expandGraph.
_SHORT = {
    "country": "c",
    "city": "ci",
    "level": "lv",
    "site_status": "ss",
    "organization": "o",
    "openalex_id": "oa",
    "possibly_moved": "mv",
    "pub_count_12m": "p12",
    "lab_count": "lc",
    "tags": "tg",
    "primary_tag": "pt",
}
_LONG = {short: long for long, short in _SHORT.items()}


def pack_graph(payload: dict) -> dict:
    """Drop fields the canvas does not read and store edges as index rows."""
    ids: list[str] = []
    index: dict[str, int] = {}
    nodes = []
    for node in payload.get("nodes") or []:
        index[node["id"]] = len(ids)
        ids.append(node["id"])
        data = node.get("data") or {}
        packed: dict = {}
        for long, short in _SHORT.items():
            value = data.get(long)
            if value in (None, "", [], {}):
                continue
            packed[short] = value
        if isinstance(data.get("x"), (int, float)) and isinstance(data.get("y"), (int, float)):
            packed["x"] = int(round(float(data["x"])))
            packed["y"] = int(round(float(data["y"])))
        nodes.append([node.get("type") or "", node.get("label") or "", packed])

    types = sorted({edge.get("type") or "" for edge in payload.get("edges") or []})
    type_index = {name: i for i, name in enumerate(types)}
    edges = []
    for edge in payload.get("edges") or []:
        source = index.get(edge.get("source"))
        target = index.get(edge.get("target"))
        if source is None or target is None:
            continue
        weight = (edge.get("data") or {}).get("weight") or 1
        try:
            weight = round(float(weight), 2)
        except (TypeError, ValueError):
            weight = 1
        row = [source, target, type_index.get(edge.get("type") or "", 0), 0 if weight == 1 else weight]
        label = edge.get("label") or ""
        if label and label != edge.get("type"):
            row.append(label)
        edges.append(row)
    return {
        "layout": "fcose",
        "total_labs": payload.get("total_labs") or 0,
        "scope": payload.get("scope") or "core",
        "projection": payload.get("projection") or "web",
        "ids": ids,
        "types": types,
        "nodes": nodes,
        "edges": edges,
    }


def expand_graph(payload: dict) -> dict:
    """Turn a packed cobweb back into the object /api/graph has always returned."""
    if not isinstance(payload, dict) or "ids" not in payload:
        return payload
    ids = payload.get("ids") or []
    types = payload.get("types") or []
    nodes = []
    for i, row in enumerate(payload.get("nodes") or []):
        if len(row) < 3:
            continue
        kind, label, packed = row[0], row[1], row[2] or {}
        data = {}
        for key, value in packed.items():
            if key in ("x", "y"):
                data[key] = value
            elif key in _LONG:
                data[_LONG[key]] = value
        nodes.append({"id": ids[i], "type": kind, "label": label, "data": data})
    edges = []
    for i, row in enumerate(payload.get("edges") or []):
        if len(row) < 3:
            continue
        weight = row[3] if len(row) > 3 and row[3] else 1
        kind = types[row[2]] if isinstance(row[2], int) and row[2] < len(types) else row[2]
        label = row[4] if len(row) > 4 and row[4] else kind
        edges.append(
            {
                "id": f"e{i}",
                "source": ids[row[0]],
                "target": ids[row[1]],
                "type": kind,
                "label": label,
                "data": {"weight": weight},
            }
        )
    return {
        "total_labs": payload.get("total_labs") or 0,
        "scope": payload.get("scope") or "core",
        "projection": payload.get("projection") or "web",
        "layout": payload.get("layout") or "fcose",
        "nodes": nodes,
        "edges": edges,
    }
