"""Store and HTTP client: speed and stability regressions."""

from __future__ import annotations

import asyncio
import threading
from datetime import date, timedelta

import httpx

from hci_osint.http_client import HttpClient
from hci_osint.store import Store, _utcnow
from hci_osint.types import Edge, EdgeType, Node, NodeType, Publication


def _store(tmp_path) -> Store:
    return Store(tmp_path / "t.db")


def _lab(i: int, country: str = "Австрия") -> Node:
    return Node(id=f"lab:{i}", type=NodeType.LAB, label=f"Lab {i}", data={"country": country})


def test_connection_is_reused_per_thread(tmp_path):
    store = _store(tmp_path)
    with store.connect() as a:
        pass
    with store.connect() as b:
        pass
    assert a is b
    other = []
    t = threading.Thread(target=lambda: other.append(store._conn()))
    t.start()
    t.join()
    assert other[0] is not a


def test_rollback_on_error(tmp_path):
    store = _store(tmp_path)
    try:
        with store.connect() as conn:
            conn.execute("INSERT INTO meta(key,value) VALUES('k','v')")
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert store.get_meta("k", "none") == "none"


def test_count_publications_matches_list(tmp_path):
    store = _store(tmp_path)
    today = date.today()
    pubs = [
        Publication(
            id=f"p{i}",
            title=f"Paper {i}",
            published=(today - timedelta(days=i * 40)) if i % 3 else None,
            lab_ids=[f"lab:{i % 4}"],
            country="Австрия" if i % 2 else "Чехия",
            is_new=bool(i % 5 == 0),
        )
        for i in range(60)
    ]
    store.upsert_publications(pubs)
    since = (today - timedelta(days=365)).isoformat()
    cases = [
        {},
        {"country": "Австрия"},
        {"lab_id": "lab:1"},
        {"only_new": True},
        {"since": since},
        {"since": since, "until": today.isoformat(), "include_undated": True},
        {"q": "Paper 1"},
    ]
    for kw in cases:
        assert store.count_publications(**kw) == len(
            store.get_publications(**kw, limit=10_000)
        ), kw


def test_upsert_publication_merges(tmp_path):
    store = _store(tmp_path)
    d = date.today() - timedelta(days=10)
    store.upsert_publications(
        [
            Publication(id="p", title="T", published=d, sources=["a"], lab_ids=["l1"],
                        data={"abstract": "text"}),
            Publication(id="p", title="T2", sources=["b"], lab_ids=["l2"], data={"abstract": ""}),
        ]
    )
    (row,) = store.get_publications(include_undated=True)
    assert row["title"] == "T2"
    assert row["published"] == d.isoformat()
    assert row["sources"] == ["a", "b"] and row["lab_ids"] == ["l1", "l2"]
    assert row["abstract"] == "text"


def test_neighbors_of_a_large_hub(tmp_path):
    store = _store(tmp_path)
    n = 2500
    store.upsert_nodes([_lab(i) for i in range(n)])
    store.upsert_edges(
        [Edge(id=f"e{i}", source="lab:0", target=f"lab:{i}", type=EdgeType.PART_OF) for i in range(1, n)]
    )
    nodes, edges = store.neighbors("lab:0", depth=2)
    assert len(nodes) == n and len(edges) == n - 1


def test_stats_cache_sees_writes(tmp_path):
    store = _store(tmp_path)
    store.upsert_nodes([_lab(1), _lab(2, "Чехия")])
    first = store.stats()
    assert first["labs_total"] == 2
    assert store.stats() == first
    first["countries"].clear()  # callers may mutate their copy
    assert len(store.stats()["countries"]) == 2
    store.upsert_node(_lab(3))
    assert store.stats()["labs_total"] == 3
    Store(store.path).upsert_node(_lab(4))  # another Store object, same thread
    done = threading.Thread(target=lambda: Store(store.path).upsert_node(_lab(5)))
    done.start()
    done.join()
    assert store.stats()["labs_total"] == 5


def test_update_node_data_from_threads(tmp_path):
    store = _store(tmp_path)
    store.upsert_node(_lab(1))
    threads = [
        threading.Thread(target=store.update_node_data, args=("lab:1", {f"k{i}": i}))
        for i in range(16)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    data = store.get_node("lab:1").data
    assert all(data.get(f"k{i}") == i for i in range(16))


def test_cache_purge(tmp_path):
    store = _store(tmp_path)
    past = (_utcnow() - timedelta(hours=1)).isoformat()
    future = (_utcnow() + timedelta(hours=1)).isoformat()
    store.cache_set("old", 200, {}, b"x", past)
    store.cache_set("new", 200, {}, b"x", future)
    assert store.cache_purge() == 1
    assert store.cache_get("new") is not None


def _run(store, handler, coro_fn, **kw):
    async def main():
        async with HttpClient(store, transport=httpx.MockTransport(handler), **kw) as http:
            return await coro_fn(http)

    return asyncio.run(main())


def test_retry_on_429_then_cached(tmp_path, monkeypatch):
    store = _store(tmp_path)
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"ok": True})

    async def go(http):
        a = await http.get_json("https://api.test/x")
        b = await http.get("https://api.test/x")
        return a, b

    a, b = _run(store, handler, go)
    assert a == {"ok": True} and b["from_cache"] and len(calls) == 3


def test_transient_status_is_not_trusted_for_long(tmp_path):
    store = _store(tmp_path)
    key = HttpClient.cache_key("GET", "https://api.test/y")
    store.cache_set(key, 429, {}, b"", (_utcnow() + timedelta(hours=72)).isoformat())
    with store.connect() as conn:
        conn.execute(
            "UPDATE http_cache SET fetched_at=?",
            ((_utcnow() - timedelta(hours=2)).isoformat(),),
        )

    r = _run(store, lambda req: httpx.Response(200, text="fresh"), lambda h: h.get("https://api.test/y"))
    assert r["status"] == 200 and r["text"] == "fresh" and not r["from_cache"]


def test_params_are_part_of_the_cache_key(tmp_path):
    store = _store(tmp_path)

    def handler(request):
        return httpx.Response(200, text=request.url.params.get("q", ""))

    async def go(http):
        a = await http.get("https://api.test/s", params={"q": "one"})
        b = await http.get("https://api.test/s", params={"q": "two"})
        return a["text"], b["text"]

    assert _run(store, handler, go) == ("one", "two")
    assert HttpClient.cache_key("GET", "u") == HttpClient.cache_key("GET", "u", {"headers": {}})


def test_identical_concurrent_requests_hit_network_once(tmp_path):
    store = _store(tmp_path)
    calls = []

    async def handler(request):
        calls.append(1)
        await asyncio.sleep(0.05)
        return httpx.Response(200, text="x")

    async def go(http):
        return await asyncio.gather(*[http.get("https://a.test/") for _ in range(10)])

    results = _run(store, handler, go)
    assert len(calls) == 1 and all(r["text"] == "x" for r in results)


def test_body_is_capped_and_errors_do_not_raise(tmp_path):
    store = _store(tmp_path)

    def handler(request):
        if request.url.host == "big.test":
            return httpx.Response(200, content=b"a" * 2_000_000)
        raise httpx.ConnectError("no route")

    async def go(http):
        big = await http.get("https://big.test/", max_body=1000)
        dead = await http.get("https://dead.test/")
        bad = await http.get("http://[broken")
        return big, dead, bad

    big, dead, bad = _run(store, handler, go)
    assert len(big["body"]) == 1000
    assert dead["status"] == 0 and "ConnectError" in dead["error"]
    assert bad["status"] == 0 and bad["error"]


def test_slow_host_does_not_starve_others(tmp_path):
    store = _store(tmp_path)
    order = []

    async def handler(request):
        if request.url.host == "slow.test":
            await asyncio.sleep(0.2)
        order.append(request.url.host)
        return httpx.Response(200, text="ok")

    async def go(http):
        slow = [http.get(f"https://slow.test/{i}") for i in range(6)]
        fast = [http.get("https://fast.test/")]
        await asyncio.gather(*slow, *fast)

    _run(store, handler, go, concurrency=2, per_host=1)
    assert order.index("fast.test") <= 1
