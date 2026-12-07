"""SQLite store for graph, findings, publications, and HTTP cache."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

from hci_osint.types import (
    Edge,
    EdgeType,
    Finding,
    Node,
    NodeType,
    Publication,
    PubType,
)

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "hci.db"

_WRITE_LOCK = threading.RLock()


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        # Serialize writes across asyncio tasks / threads
        with _WRITE_LOCK:
            conn = sqlite3.connect(self.path, timeout=60)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=60000")
            conn.execute("PRAGMA foreign_keys=ON")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS nodes (
                    id TEXT PRIMARY KEY,
                    type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    data TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS edges (
                    id TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    target TEXT NOT NULL,
                    type TEXT NOT NULL,
                    label TEXT NOT NULL DEFAULT '',
                    data TEXT NOT NULL DEFAULT '{}',
                    FOREIGN KEY(source) REFERENCES nodes(id),
                    FOREIGN KEY(target) REFERENCES nodes(id)
                );
                CREATE INDEX IF NOT EXISTS idx_edges_source ON edges(source);
                CREATE INDEX IF NOT EXISTS idx_edges_target ON edges(target);
                CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(type);
                CREATE INDEX IF NOT EXISTS idx_nodes_label ON nodes(label);

                CREATE TABLE IF NOT EXISTS findings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    enricher TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    value TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    source TEXT NOT NULL DEFAULT '',
                    data TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(node_id) REFERENCES nodes(id)
                );
                CREATE INDEX IF NOT EXISTS idx_findings_node ON findings(node_id);

                CREATE TABLE IF NOT EXISTS publications (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    authors TEXT NOT NULL DEFAULT '',
                    venue TEXT NOT NULL DEFAULT '',
                    pub_type TEXT NOT NULL DEFAULT 'статья',
                    published TEXT,
                    doi TEXT,
                    arxiv_id TEXT,
                    url TEXT,
                    sources TEXT NOT NULL DEFAULT '[]',
                    lab_ids TEXT NOT NULL DEFAULT '[]',
                    country TEXT NOT NULL DEFAULT '',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    is_new INTEGER NOT NULL DEFAULT 0,
                    data TEXT NOT NULL DEFAULT '{}',
                    seen_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_pubs_published ON publications(published);
                CREATE INDEX IF NOT EXISTS idx_pubs_doi ON publications(doi);

                CREATE TABLE IF NOT EXISTS http_cache (
                    key TEXT PRIMARY KEY,
                    status INTEGER,
                    headers TEXT NOT NULL DEFAULT '{}',
                    body BLOB,
                    fetched_at TEXT NOT NULL,
                    expires_at TEXT
                );

                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    # ---- nodes / edges ----

    def upsert_node(self, node: Node) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO nodes(id, type, label, data) VALUES(?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    type=excluded.type,
                    label=excluded.label,
                    data=excluded.data
                """,
                (node.id, node.type.value, node.label, json.dumps(node.data, ensure_ascii=False)),
            )

    def upsert_nodes(self, nodes: list[Node]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO nodes(id, type, label, data) VALUES(?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    type=excluded.type,
                    label=excluded.label,
                    data=excluded.data
                """,
                [
                    (n.id, n.type.value, n.label, json.dumps(n.data, ensure_ascii=False))
                    for n in nodes
                ],
            )

    def upsert_edge(self, edge: Edge) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO edges(id, source, target, type, label, data) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    label=excluded.label,
                    data=excluded.data
                """,
                (
                    edge.id,
                    edge.source,
                    edge.target,
                    edge.type.value,
                    edge.label or edge.type.value,
                    json.dumps(edge.data, ensure_ascii=False),
                ),
            )

    def upsert_edges(self, edges: list[Edge]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO edges(id, source, target, type, label, data) VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET
                    label=excluded.label,
                    data=excluded.data
                """,
                [
                    (
                        e.id,
                        e.source,
                        e.target,
                        e.type.value,
                        e.label or e.type.value,
                        json.dumps(e.data, ensure_ascii=False),
                    )
                    for e in edges
                ],
            )

    def get_node(self, node_id: str) -> Optional[Node]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
        return self._row_to_node(row) if row else None

    def get_nodes(
        self,
        type: Optional[NodeType] = None,
        country: Optional[str] = None,
        q: Optional[str] = None,
        limit: int = 200,
        offset: int = 0,
    ) -> list[Node]:
        clauses: list[str] = []
        params: list[Any] = []
        if type:
            clauses.append("type=?")
            params.append(type.value)
        if country:
            clauses.append("json_extract(data,'$.country')=?")
            params.append(country)
        if q:
            clauses.append("(label LIKE ? OR json_extract(data,'$.organization') LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%"])
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.extend([limit, offset])
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM nodes {where} ORDER BY label LIMIT ? OFFSET ?",
                params,
            ).fetchall()
        return [self._row_to_node(r) for r in rows]

    def count_nodes(self, type: Optional[NodeType] = None) -> int:
        with self.connect() as conn:
            if type:
                row = conn.execute(
                    "SELECT COUNT(*) FROM nodes WHERE type=?", (type.value,)
                ).fetchone()
            else:
                row = conn.execute("SELECT COUNT(*) FROM nodes").fetchone()
        return int(row[0])

    def neighbors(self, node_id: str, depth: int = 1) -> tuple[list[Node], list[Edge]]:
        """Return nodes and edges within `depth` hops of node_id."""
        seen_nodes = {node_id}
        frontier = {node_id}
        edges: dict[str, Edge] = {}
        for _ in range(depth):
            if not frontier:
                break
            placeholders = ",".join("?" * len(frontier))
            params = list(frontier) + list(frontier)
            with self.connect() as conn:
                rows = conn.execute(
                    f"""
                    SELECT * FROM edges
                    WHERE source IN ({placeholders}) OR target IN ({placeholders})
                    """,
                    params,
                ).fetchall()
            next_frontier: set[str] = set()
            for row in rows:
                e = self._row_to_edge(row)
                edges[e.id] = e
                for nid in (e.source, e.target):
                    if nid not in seen_nodes:
                        next_frontier.add(nid)
                        seen_nodes.add(nid)
            frontier = next_frontier
        with self.connect() as conn:
            placeholders = ",".join("?" * len(seen_nodes))
            node_rows = conn.execute(
                f"SELECT * FROM nodes WHERE id IN ({placeholders})",
                list(seen_nodes),
            ).fetchall()
        return [self._row_to_node(r) for r in node_rows], list(edges.values())

    def update_node_data(self, node_id: str, patch: dict[str, Any]) -> None:
        node = self.get_node(node_id)
        if not node:
            return
        node.data.update(patch)
        self.upsert_node(node)

    # ---- findings ----

    def add_finding(self, finding: Finding) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO findings(node_id, enricher, kind, value, confidence, source, data, created_at)
                VALUES(?,?,?,?,?,?,?,?)
                """,
                (
                    finding.node_id,
                    finding.enricher,
                    finding.kind,
                    finding.value,
                    finding.confidence,
                    finding.source,
                    json.dumps(finding.data, ensure_ascii=False),
                    finding.created_at.isoformat(),
                ),
            )

    def add_findings(self, findings: list[Finding]) -> None:
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO findings(node_id, enricher, kind, value, confidence, source, data, created_at)
                VALUES(?,?,?,?,?,?,?,?)
                """,
                [
                    (
                        f.node_id,
                        f.enricher,
                        f.kind,
                        f.value,
                        f.confidence,
                        f.source,
                        json.dumps(f.data, ensure_ascii=False),
                        f.created_at.isoformat(),
                    )
                    for f in findings
                ],
            )

    def get_findings(self, node_id: Optional[str] = None, enricher: Optional[str] = None) -> list[dict]:
        clauses: list[str] = []
        params: list[Any] = []
        if node_id:
            clauses.append("node_id=?")
            params.append(node_id)
        if enricher:
            clauses.append("enricher=?")
            params.append(enricher)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM findings {where} ORDER BY created_at DESC",
                params,
            ).fetchall()
        return [dict(r) | {"data": json.loads(r["data"])} for r in rows]

    # ---- publications ----

    def upsert_publication(self, pub: Publication) -> None:
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id, sources, lab_ids, is_new FROM publications WHERE id=?",
                (pub.id,),
            ).fetchone()
            if existing:
                old_sources = set(json.loads(existing["sources"]))
                old_labs = set(json.loads(existing["lab_ids"]))
                sources = sorted(old_sources | set(pub.sources))
                lab_ids = sorted(old_labs | set(pub.lab_ids))
                old_row = conn.execute(
                    "SELECT data, published FROM publications WHERE id=?", (pub.id,)
                ).fetchone()
                old_data = json.loads(old_row["data"] or "{}") if old_row else {}
                merged_data = {**old_data, **(pub.data or {})}
                # Prefer non-empty abstract
                if not merged_data.get("abstract") and old_data.get("abstract"):
                    merged_data["abstract"] = old_data["abstract"]
                new_published = pub.published.isoformat() if pub.published else None
                # Don't wipe a known date with NULL; don't keep future dates
                if new_published is None:
                    new_published = old_row["published"] if old_row else None
                from datetime import date as _date

                if new_published and new_published > _date.today().isoformat():
                    new_published = None
                conn.execute(
                    """
                    UPDATE publications SET
                        title=?, authors=?, venue=?, pub_type=?, published=?,
                        doi=COALESCE(?, doi), arxiv_id=COALESCE(?, arxiv_id),
                        url=COALESCE(?, url), sources=?, lab_ids=?,
                        country=CASE WHEN country='' THEN ? ELSE country END,
                        confidence=MAX(confidence, ?),
                        data=?
                    WHERE id=?
                    """,
                    (
                        pub.title,
                        pub.authors,
                        pub.venue,
                        pub.pub_type.value,
                        new_published,
                        pub.doi,
                        pub.arxiv_id,
                        pub.url,
                        json.dumps(sources, ensure_ascii=False),
                        json.dumps(lab_ids, ensure_ascii=False),
                        pub.country,
                        pub.confidence,
                        json.dumps(merged_data, ensure_ascii=False),
                        pub.id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO publications(
                        id, title, authors, venue, pub_type, published, doi, arxiv_id,
                        url, sources, lab_ids, country, confidence, is_new, data, seen_at
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        pub.id,
                        pub.title,
                        pub.authors,
                        pub.venue,
                        pub.pub_type.value,
                        pub.published.isoformat() if pub.published else None,
                        pub.doi,
                        pub.arxiv_id,
                        pub.url,
                        json.dumps(pub.sources, ensure_ascii=False),
                        json.dumps(pub.lab_ids, ensure_ascii=False),
                        pub.country,
                        pub.confidence,
                        1 if pub.is_new else 0,
                        json.dumps(pub.data, ensure_ascii=False),
                        datetime.utcnow().isoformat(),
                    ),
                )

    def upsert_publications(self, pubs: list[Publication]) -> None:
        for p in pubs:
            self.upsert_publication(p)

    def get_publications(
        self,
        q: Optional[str] = None,
        country: Optional[str] = None,
        lab_id: Optional[str] = None,
        source: Optional[str] = None,
        pub_type: Optional[str] = None,
        only_new: bool = False,
        since: Optional[str] = None,
        until: Optional[str] = None,
        include_undated: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        clauses: list[str] = []
        params: list[Any] = []
        if q:
            clauses.append("(title LIKE ? OR authors LIKE ? OR data LIKE ?)")
            params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
        if country:
            clauses.append("country=?")
            params.append(country)
        if lab_id:
            clauses.append("lab_ids LIKE ?")
            params.append(f'%"{lab_id}"%')
        if source:
            clauses.append("sources LIKE ?")
            params.append(f'%"{source}"%')
        if pub_type:
            clauses.append("pub_type=?")
            params.append(pub_type)
        if only_new:
            clauses.append("is_new=1")
        # Date window. Undated rows are excluded from the global feed (since alone),
        # but included for lab/person modals so preview and modal stay in sync.
        if since or until:
            dated: list[str] = []
            if since:
                dated.append("published >= ?")
                params.append(since)
            if until:
                dated.append("published <= ?")
                params.append(until)
            dated_sql = "(" + " AND ".join(dated) + ")" if dated else "0"
            if include_undated:
                clauses.append(
                    f"(published IS NULL OR published = '' OR {dated_sql})"
                )
            else:
                clauses.append(dated_sql)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        params.extend([limit, offset])
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM publications {where}
                ORDER BY published DESC NULLS LAST, title
                LIMIT ? OFFSET ?
                """,
                params,
            ).fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["sources"] = json.loads(r["sources"])
            d["lab_ids"] = json.loads(r["lab_ids"])
            data = json.loads(r["data"] or "{}")
            d["data"] = data
            d["is_new"] = bool(r["is_new"])
            d["abstract"] = (
                data.get("abstract")
                or data.get("summary")
                or data.get("description")
                or ""
            )
            result.append(d)
        return result

    def scrub_future_publications(self, today: Optional[str] = None) -> int:
        """Null out published dates beyond today (bad crawl years like 2027-01-01)."""
        if not today:
            today = datetime.utcnow().date().isoformat()
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE publications SET published=NULL WHERE published > ?",
                (today,),
            )
            return cur.rowcount

    def count_publications(self, **kwargs) -> int:
        # reuse filter logic lightly
        pubs = self.get_publications(**{**kwargs, "limit": 10_000_000, "offset": 0})
        return len(pubs)

    def mark_publications_seen(self) -> None:
        with self.connect() as conn:
            conn.execute("UPDATE publications SET is_new=0")

    # ---- HTTP cache ----

    def cache_get(self, key: str) -> Optional[dict]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM http_cache WHERE key=?", (key,)).fetchone()
        if not row:
            return None
        expires = row["expires_at"]
        if expires and expires < datetime.utcnow().isoformat():
            return None
        return {
            "status": row["status"],
            "headers": json.loads(row["headers"]),
            "body": row["body"],
            "fetched_at": row["fetched_at"],
        }

    def cache_set(
        self,
        key: str,
        status: int,
        headers: dict,
        body: bytes | str | None,
        expires_at: Optional[str] = None,
    ) -> None:
        if isinstance(body, str):
            body = body.encode("utf-8", errors="replace")
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO http_cache(key, status, headers, body, fetched_at, expires_at)
                VALUES(?,?,?,?,?,?)
                ON CONFLICT(key) DO UPDATE SET
                    status=excluded.status,
                    headers=excluded.headers,
                    body=excluded.body,
                    fetched_at=excluded.fetched_at,
                    expires_at=excluded.expires_at
                """,
                (
                    key,
                    status,
                    json.dumps(headers),
                    body,
                    datetime.utcnow().isoformat(),
                    expires_at,
                ),
            )

    # ---- meta ----

    def set_meta(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )

    def get_meta(self, key: str, default: str = "") -> str:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def stats(self) -> dict[str, Any]:
        with self.connect() as conn:
            by_type = {
                r["type"]: r["c"]
                for r in conn.execute(
                    "SELECT type, COUNT(*) AS c FROM nodes GROUP BY type"
                ).fetchall()
            }
            edge_count = conn.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
            finding_count = conn.execute("SELECT COUNT(*) FROM findings").fetchone()[0]
            pub_count = conn.execute("SELECT COUNT(*) FROM publications").fetchone()[0]
            new_pubs = conn.execute(
                "SELECT COUNT(*) FROM publications WHERE is_new=1"
            ).fetchone()[0]
            site_status = {
                r["s"] or "не проверен": r["c"]
                for r in conn.execute(
                    """
                    SELECT json_extract(data,'$.site_status') AS s, COUNT(*) AS c
                    FROM nodes WHERE type='Lab' GROUP BY s
                    """
                ).fetchall()
            }
            countries = [
                {"country": r["country"], "count": r["c"]}
                for r in conn.execute(
                    """
                    SELECT json_extract(data,'$.country') AS country, COUNT(*) AS c
                    FROM nodes WHERE type='Lab' AND json_extract(data,'$.country') IS NOT NULL
                    GROUP BY country ORDER BY c DESC
                    """
                ).fetchall()
            ]
            from datetime import date, timedelta

            since_2y = (date.today() - timedelta(days=730)).isoformat()
            since_5y = (date.today() - timedelta(days=365 * 5)).isoformat()
            pubs_2y = conn.execute(
                "SELECT COUNT(*) FROM publications WHERE published IS NOT NULL AND published >= ?",
                (since_2y,),
            ).fetchone()[0]
            pubs_5y = conn.execute(
                "SELECT COUNT(*) FROM publications WHERE published IS NOT NULL AND published >= ?",
                (since_5y,),
            ).fetchone()[0]
            lab_ids_with_pubs: set[str] = set()
            lab_ids_with_site: set[str] = set()
            for r in conn.execute("SELECT lab_ids, sources FROM publications").fetchall():
                try:
                    lids = json.loads(r["lab_ids"] or "[]")
                    sources = json.loads(r["sources"] or "[]")
                except Exception:
                    continue
                for lid in lids:
                    lab_ids_with_pubs.add(lid)
                    if "site_crawl" in sources:
                        lab_ids_with_site.add(lid)
            labs_total = by_type.get("Lab", 0)
        return {
            "nodes_by_type": by_type,
            "edges": edge_count,
            "findings": finding_count,
            "publications": pub_count,
            "new_publications": new_pubs,
            "publications_since_2y": pubs_2y,
            "publications_since_5y": pubs_5y,
            "labs_with_publications": len(lab_ids_with_pubs),
            "labs_with_site": len(lab_ids_with_site),
            "labs_total": labs_total,
            "site_status": site_status,
            "countries": countries,
            "last_run": self.get_meta("last_run"),
            "last_feed": self.get_meta("last_feed"),
        }

    def clear_graph(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                DELETE FROM findings;
                DELETE FROM edges;
                DELETE FROM nodes;
                """
            )

    # ---- helpers ----

    @staticmethod
    def _row_to_node(row: sqlite3.Row) -> Node:
        return Node(
            id=row["id"],
            type=NodeType(row["type"]),
            label=row["label"],
            data=json.loads(row["data"]),
        )

    @staticmethod
    def _row_to_edge(row: sqlite3.Row) -> Edge:
        return Edge(
            id=row["id"],
            source=row["source"],
            target=row["target"],
            type=EdgeType(row["type"]),
            label=row["label"],
            data=json.loads(row["data"]),
        )
