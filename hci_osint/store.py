"""SQLite store for graph, findings, publications, and HTTP cache."""

from __future__ import annotations

import copy
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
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

# Serializes the store's own write methods inside one process. Reads never take it:
# in WAL mode readers do not block writers and vice versa.
_WRITE_LOCK = threading.RLock()

# Stay well below SQLITE_MAX_VARIABLE_NUMBER (999 on old builds).
_IN_CHUNK = 400


def _utcnow() -> datetime:
    """Naive UTC timestamp, same string format as the old datetime.utcnow()."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _chunks(items: list, size: int = _IN_CHUNK) -> Iterator[list]:
    for i in range(0, len(items), size):
        yield items[i : i + size]


class Store:
    def __init__(self, path: Path | str = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._init_schema()

    # ---- connections ----

    def _conn(self) -> sqlite3.Connection:
        """One long-lived connection per thread (was: a new one for every call)."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=60)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA busy_timeout=60000")
            conn.execute("PRAGMA foreign_keys=ON")
            for pragma in (
                "PRAGMA synchronous=NORMAL",
                "PRAGMA temp_store=MEMORY",
                "PRAGMA cache_size=-16000",
                "PRAGMA mmap_size=268435456",
            ):
                try:
                    conn.execute(pragma)
                except sqlite3.Error:
                    pass
            self._local.conn = conn
            self._local.depth = 0
            self._local.stats = None
        return conn

    def close(self) -> None:
        """Close the calling thread's connection (it reopens on next use)."""
        conn = getattr(self._local, "conn", None)
        self._local.conn = None
        self._local.depth = 0
        self._local.stats = None
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield this thread's connection; commit on exit, roll back on error.

        Nested use on one thread shares the transaction of the outermost block.
        """
        conn = self._conn()
        self._local.depth += 1
        try:
            yield conn
        except BaseException:
            self._local.depth -= 1
            if self._local.depth <= 0:
                try:
                    conn.rollback()
                except sqlite3.Error:
                    self.close()
            raise
        else:
            self._local.depth -= 1
            if self._local.depth <= 0:
                try:
                    conn.commit()
                except sqlite3.Error:
                    self.close()
                    raise

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with _WRITE_LOCK:
            with self.connect() as conn:
                yield conn

    def _init_schema(self) -> None:
        with self._write() as conn:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.Error:
                pass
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
        # Extra indexes are an optimisation only: a read-only or busy database
        # must not stop the UI from starting.
        for ddl in (
            "CREATE INDEX IF NOT EXISTS idx_pubs_country ON publications(country)",
            "CREATE INDEX IF NOT EXISTS idx_pubs_new ON publications(is_new) WHERE is_new=1",
            "CREATE INDEX IF NOT EXISTS idx_findings_enricher ON findings(enricher)",
            "CREATE INDEX IF NOT EXISTS idx_cache_expires ON http_cache(expires_at)",
            "CREATE INDEX IF NOT EXISTS idx_nodes_country "
            "ON nodes(json_extract(data,'$.country'))",
        ):
            try:
                with self._write() as conn:
                    conn.execute(ddl)
            except sqlite3.Error:
                pass

    # ---- nodes / edges ----

    _NODE_UPSERT = """
        INSERT INTO nodes(id, type, label, data) VALUES(?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            type=excluded.type,
            label=excluded.label,
            data=excluded.data
    """

    _EDGE_UPSERT = """
        INSERT INTO edges(id, source, target, type, label, data) VALUES(?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            label=excluded.label,
            data=excluded.data
    """

    @staticmethod
    def _node_row(n: Node) -> tuple:
        return (n.id, n.type.value, n.label, json.dumps(n.data, ensure_ascii=False))

    @staticmethod
    def _edge_row(e: Edge) -> tuple:
        return (
            e.id,
            e.source,
            e.target,
            e.type.value,
            e.label or e.type.value,
            json.dumps(e.data, ensure_ascii=False),
        )

    def upsert_node(self, node: Node) -> None:
        with self._write() as conn:
            conn.execute(self._NODE_UPSERT, self._node_row(node))

    def upsert_nodes(self, nodes: list[Node]) -> None:
        if not nodes:
            return
        with self._write() as conn:
            conn.executemany(self._NODE_UPSERT, [self._node_row(n) for n in nodes])

    def upsert_edge(self, edge: Edge) -> None:
        with self._write() as conn:
            conn.execute(self._EDGE_UPSERT, self._edge_row(edge))

    def upsert_edges(self, edges: list[Edge]) -> None:
        if not edges:
            return
        with self._write() as conn:
            conn.executemany(self._EDGE_UPSERT, [self._edge_row(e) for e in edges])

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
        with self.connect() as conn:
            for _ in range(depth):
                if not frontier:
                    break
                rows: list[sqlite3.Row] = []
                # Chunked: a hub node used to overflow the SQL variable limit.
                for part in _chunks(list(frontier)):
                    ph = ",".join("?" * len(part))
                    rows.extend(
                        conn.execute(
                            f"SELECT * FROM edges WHERE source IN ({ph})", part
                        ).fetchall()
                    )
                    rows.extend(
                        conn.execute(
                            f"SELECT * FROM edges WHERE target IN ({ph})", part
                        ).fetchall()
                    )
                next_frontier: set[str] = set()
                for row in rows:
                    if row["id"] in edges:
                        continue
                    e = self._row_to_edge(row)
                    edges[e.id] = e
                    for nid in (e.source, e.target):
                        if nid not in seen_nodes:
                            next_frontier.add(nid)
                            seen_nodes.add(nid)
                frontier = next_frontier
            node_rows: list[sqlite3.Row] = []
            for part in _chunks(list(seen_nodes)):
                ph = ",".join("?" * len(part))
                node_rows.extend(
                    conn.execute(
                        f"SELECT * FROM nodes WHERE id IN ({ph})", part
                    ).fetchall()
                )
        return [self._row_to_node(r) for r in node_rows], list(edges.values())

    def update_node_data(self, node_id: str, patch: dict[str, Any]) -> None:
        # Read-modify-write under the lock, so parallel enrichers do not lose patches.
        with self._write() as conn:
            row = conn.execute("SELECT * FROM nodes WHERE id=?", (node_id,)).fetchone()
            if not row:
                return
            node = self._row_to_node(row)
            node.data.update(patch)
            conn.execute(self._NODE_UPSERT, self._node_row(node))

    # ---- findings ----

    _FINDING_INSERT = """
        INSERT INTO findings(node_id, enricher, kind, value, confidence, source, data, created_at)
        VALUES(?,?,?,?,?,?,?,?)
    """

    @staticmethod
    def _finding_row(f: Finding) -> tuple:
        return (
            f.node_id,
            f.enricher,
            f.kind,
            f.value,
            f.confidence,
            f.source,
            json.dumps(f.data, ensure_ascii=False),
            f.created_at.isoformat(),
        )

    def add_finding(self, finding: Finding) -> None:
        with self._write() as conn:
            conn.execute(self._FINDING_INSERT, self._finding_row(finding))

    def add_findings(self, findings: list[Finding]) -> None:
        if not findings:
            return
        with self._write() as conn:
            conn.executemany(
                self._FINDING_INSERT, [self._finding_row(f) for f in findings]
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

    @staticmethod
    def _upsert_publication(conn: sqlite3.Connection, pub: Publication) -> None:
        existing = conn.execute(
            "SELECT sources, lab_ids, data, published FROM publications WHERE id=?",
            (pub.id,),
        ).fetchone()
        if existing:
            old_sources = set(json.loads(existing["sources"]))
            old_labs = set(json.loads(existing["lab_ids"]))
            sources = sorted(old_sources | set(pub.sources))
            lab_ids = sorted(old_labs | set(pub.lab_ids))
            old_data = json.loads(existing["data"] or "{}")
            merged_data = {**old_data, **(pub.data or {})}
            # Prefer non-empty abstract
            if not merged_data.get("abstract") and old_data.get("abstract"):
                merged_data["abstract"] = old_data["abstract"]
            new_published = pub.published.isoformat() if pub.published else None
            # Don't wipe a known date with NULL; don't keep future dates
            if new_published is None:
                new_published = existing["published"]
            if new_published and new_published > date.today().isoformat():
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
                    _utcnow().isoformat(),
                ),
            )

    def upsert_publication(self, pub: Publication) -> None:
        with self._write() as conn:
            self._upsert_publication(conn, pub)

    def upsert_publications(self, pubs: list[Publication]) -> None:
        """One transaction per batch (was: a connection and a commit per row)."""
        for part in _chunks(list(pubs), 500):
            with self._write() as conn:
                for p in part:
                    self._upsert_publication(conn, p)

    @staticmethod
    def _publication_filters(
        q: Optional[str] = None,
        country: Optional[str] = None,
        lab_id: Optional[str] = None,
        source: Optional[str] = None,
        pub_type: Optional[str] = None,
        only_new: bool = False,
        since: Optional[str] = None,
        until: Optional[str] = None,
        include_undated: bool = False,
    ) -> tuple[str, list[Any]]:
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
        return where, params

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
        where, params = self._publication_filters(
            q=q,
            country=country,
            lab_id=lab_id,
            source=source,
            pub_type=pub_type,
            only_new=only_new,
            since=since,
            until=until,
            include_undated=include_undated,
        )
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
            today = _utcnow().date().isoformat()
        with self._write() as conn:
            cur = conn.execute(
                "UPDATE publications SET published=NULL WHERE published > ?",
                (today,),
            )
            return cur.rowcount

    def count_publications(self, **kwargs) -> int:
        """COUNT(*) in SQL (was: load and JSON-decode every matching row)."""
        kwargs.pop("limit", None)
        kwargs.pop("offset", None)
        where, params = self._publication_filters(**kwargs)
        with self.connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) FROM publications {where}", params
            ).fetchone()
        return int(row[0])

    def mark_publications_seen(self) -> None:
        with self._write() as conn:
            conn.execute("UPDATE publications SET is_new=0 WHERE is_new<>0")

    # ---- HTTP cache ----

    def cache_get(self, key: str) -> Optional[dict]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM http_cache WHERE key=?", (key,)).fetchone()
        if not row:
            return None
        expires = row["expires_at"]
        if expires and expires < _utcnow().isoformat():
            return None
        try:
            headers = json.loads(row["headers"])
        except (TypeError, ValueError):
            return None
        return {
            "status": row["status"],
            "headers": headers,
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
        with self._write() as conn:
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
                    _utcnow().isoformat(),
                    expires_at,
                ),
            )

    def cache_purge(self, limit: int = 5000) -> int:
        """Delete expired cache rows, at most `limit` per call.

        Expired rows were never removed, which is most of what makes hci.db grow.
        Freed pages are reused by SQLite; run VACUUM by hand to shrink the file.
        """
        with self._write() as conn:
            cur = conn.execute(
                """
                DELETE FROM http_cache WHERE key IN (
                    SELECT key FROM http_cache
                    WHERE expires_at IS NOT NULL AND expires_at < ?
                    LIMIT ?
                )
                """,
                (_utcnow().isoformat(), int(limit)),
            )
            return cur.rowcount

    # ---- meta ----

    def set_meta(self, key: str, value: str) -> None:
        with self._write() as conn:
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
            # Unchanged database -> reuse the previous answer. data_version moves on
            # commits from other connections, total_changes on our own writes.
            version = (
                conn.execute("PRAGMA data_version").fetchone()[0],
                conn.total_changes,
                date.today().isoformat(),
            )
            cached = getattr(self._local, "stats", None)
            if cached and cached[0] == version:
                return copy.deepcopy(cached[1])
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
            # Distinct pairs only: far fewer rows to decode than the whole table.
            for r in conn.execute(
                "SELECT DISTINCT lab_ids, sources FROM publications WHERE lab_ids <> '[]'"
            ):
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
        result = {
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
        self._local.stats = (version, copy.deepcopy(result))
        return result

    def clear_graph(self) -> None:
        with self._write() as conn:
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
