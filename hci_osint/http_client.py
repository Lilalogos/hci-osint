"""Shared async HTTP client with per-host limits, retries and SQLite cache."""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from hci_osint.store import Store

USER_AGENT = (
    "HCI-OSINT/0.1 (+https://github.com/local/hci-osint; research database hygiene; "
    "contact: local)"
)

# Temporary answers: retried with backoff and never kept in the cache for long.
TRANSIENT_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
TRANSIENT_CACHE_MINUTES = 15
ERROR_CACHE_HOURS = 6
MAX_RETRY_AFTER = 30.0

# Request arguments that change the response and so belong in the cache key.
_KEYED_KWARGS = ("params", "json", "data", "content")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is_transient(status: int) -> bool:
    return status in TRANSIENT_STATUSES


class HttpClient:
    def __init__(
        self,
        store: Store,
        concurrency: int = 20,
        per_host: int = 2,
        timeout: float = 20.0,
        cache_hours: int = 72,
        retries: int = 2,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.store = store
        self.concurrency = max(1, int(concurrency))
        self.per_host = max(1, int(per_host))
        self.timeout = timeout
        self.cache_hours = cache_hours
        self.retries = max(0, int(retries))
        self._transport = transport
        self._sem = asyncio.Semaphore(self.concurrency)
        self._host_sems: dict[str, asyncio.Semaphore] = {}
        self._inflight: dict[str, asyncio.Future] = {}
        self._client: Optional[httpx.AsyncClient] = None

    def _host_sem(self, host: str) -> asyncio.Semaphore:
        if host not in self._host_sems:
            self._host_sems[host] = asyncio.Semaphore(self.per_host)
        return self._host_sems[host]

    async def __aenter__(self) -> "HttpClient":
        self._client = httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(self.timeout, connect=min(10.0, self.timeout)),
            limits=httpx.Limits(
                max_connections=self.concurrency * 2,
                max_keepalive_connections=self.concurrency,
                keepalive_expiry=30.0,
            ),
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            verify=True,
            transport=self._transport,
        )
        try:
            self.store.cache_purge()
        except (sqlite3.Error, AttributeError):
            pass
        return self

    async def __aexit__(self, *exc) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def cache_key(method: str, url: str, extra: Optional[dict] = None) -> str:
        """Key for a request. `extra` holds params/json/data, if any.

        Requests without such arguments keep the key they always had, so the
        existing cache stays valid.
        """
        raw = f"{method}:{url}"
        if extra:
            keyed = {k: extra[k] for k in _KEYED_KWARGS if extra.get(k) is not None}
            if keyed:
                raw += "|" + json.dumps(keyed, sort_keys=True, default=repr)
        return hashlib.sha1(raw.encode()).hexdigest()

    # ---- cache ----

    def _cache_read(self, key: str, url: str) -> Optional[dict]:
        try:
            cached = self.store.cache_get(key)
        except sqlite3.Error:
            return None
        if cached is None:
            return None
        status = cached["status"] or 0
        if _is_transient(status):
            # Older versions kept 429/5xx for days. Trust them for minutes only.
            try:
                age = _utcnow() - datetime.fromisoformat(cached["fetched_at"])
            except (TypeError, ValueError):
                return None
            if age > timedelta(minutes=TRANSIENT_CACHE_MINUTES):
                return None
        headers = cached["headers"] or {}
        body = cached["body"] or b""
        return {
            "url": url,
            "final_url": headers.get("x-final-url", url),
            "status": status,
            "headers": headers,
            "body": body,
            "text": body.decode("utf-8", errors="replace") if body else "",
            "from_cache": True,
            "error": None,
        }

    def _cache_write(self, key: str, result: dict) -> None:
        if result["error"]:
            ttl = timedelta(hours=ERROR_CACHE_HOURS)
            headers = {"x-error": result["error"], "x-final-url": result["url"]}
        elif _is_transient(result["status"]):
            ttl = timedelta(minutes=TRANSIENT_CACHE_MINUTES)
            headers = result["headers"]
        else:
            ttl = timedelta(hours=self.cache_hours)
            headers = result["headers"]
        try:
            self.store.cache_set(
                key,
                result["status"],
                headers,
                result["body"],
                (_utcnow() + ttl).isoformat(),
            )
        except sqlite3.Error:
            # A cache write must never fail the request itself.
            pass

    # ---- network ----

    async def _attempt(self, method: str, url: str, max_body: int, kwargs: dict) -> dict:
        """One network attempt. Never raises (except on cancellation)."""
        assert self._client is not None
        client = self._client

        async def read() -> tuple[int, dict, str, bytes]:
            async with client.stream(method, url, **kwargs) as resp:
                chunks: list[bytes] = []
                size = 0
                if method != "HEAD":
                    # Stop at max_body instead of downloading a huge file whole.
                    async for chunk in resp.aiter_bytes():
                        chunks.append(chunk)
                        size += len(chunk)
                        if size >= max_body:
                            break
                headers = {k.lower(): v for k, v in resp.headers.items()}
                headers["x-final-url"] = str(resp.url)
                return resp.status_code, headers, str(resp.url), b"".join(chunks)[:max_body]

        retry = ""
        try:
            # Hard ceiling: per-read timeouts alone do not stop a slow drip.
            status, headers, final_url, body = await asyncio.wait_for(
                read(), timeout=max(self.timeout * 3, 1.0)
            )
        except (httpx.TimeoutException, asyncio.TimeoutError) as e:
            err, retry = f"{type(e).__name__}: {e}".rstrip(": "), "timeout"
        except httpx.ConnectError as e:
            # DNS failure / refused connection: a retry gives the same answer.
            err = f"{type(e).__name__}: {e}"
        except (httpx.NetworkError, httpx.RemoteProtocolError) as e:
            err, retry = f"{type(e).__name__}: {e}", "transport"
        except (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError, OSError, ValueError) as e:
            err = f"{type(e).__name__}: {e}"
        else:
            return {
                "url": url,
                "final_url": final_url,
                "status": status,
                "headers": headers,
                "body": body,
                "text": body.decode("utf-8", errors="replace"),
                "from_cache": False,
                "error": None,
                "_retry": "status" if _is_transient(status) else "",
            }
        return {
            "url": url,
            "final_url": url,
            "status": 0,
            "headers": {},
            "body": b"",
            "text": "",
            "from_cache": False,
            "error": err,
            "_retry": retry,
        }

    def _retry_delay(self, result: dict, attempt: int) -> Optional[float]:
        """Seconds to wait before the next attempt, or None to stop."""
        kind = result.get("_retry")
        if not kind:
            return None
        # A timeout already cost `timeout` seconds: one more try at most.
        allowed = min(self.retries, 1) if kind == "timeout" else self.retries
        if attempt >= allowed:
            return None
        if kind == "status":
            retry_after = (result["headers"].get("retry-after") or "").strip()
            if retry_after.isdigit():
                return min(float(retry_after), MAX_RETRY_AFTER)
        return min(2.0**attempt, MAX_RETRY_AFTER) * (0.5 + random.random() / 2)

    async def _fetch(self, method: str, url: str, max_body: int, kwargs: dict) -> dict:
        try:
            host = urlparse(url).hostname or ""
        except ValueError:
            host = ""  # malformed URL: the attempt below reports it as an error
        attempt = 0
        while True:
            # Host slot first: tasks queued for one slow host no longer hold the
            # global slots that other hosts need.
            async with self._host_sem(host):
                async with self._sem:
                    result = await self._attempt(method, url, max_body, kwargs)
            delay = self._retry_delay(result, attempt)
            if delay is None:
                break
            attempt += 1
            await asyncio.sleep(delay)
        result.pop("_retry", None)
        return result

    async def request(
        self,
        method: str,
        url: str,
        *,
        use_cache: bool = True,
        max_body: int = 500_000,
        **kwargs: Any,
    ) -> dict:
        method = method.upper()
        key = self.cache_key(method, url, kwargs)
        if not use_cache:
            result = await self._fetch(method, url, max_body, kwargs)
            self._cache_write(key, result)
            return result

        cached = self._cache_read(key, url)
        if cached is not None:
            return cached

        # Same request already in flight: wait for it instead of repeating it.
        pending = self._inflight.get(key)
        if pending is not None:
            try:
                return dict(await asyncio.shield(pending))
            except asyncio.CancelledError:
                if not pending.cancelled():
                    raise  # we were cancelled ourselves
                # the owner was cancelled: fall through and fetch on our own

        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        self._inflight[key] = fut
        try:
            result = await self._fetch(method, url, max_body, kwargs)
            self._cache_write(key, result)
            fut.set_result(result)
            return result
        except BaseException:
            if not fut.done():
                fut.cancel()
            raise
        finally:
            if self._inflight.get(key) is fut:
                del self._inflight[key]

    async def get(self, url: str, **kwargs) -> dict:
        return await self.request("GET", url, **kwargs)

    async def head(self, url: str, **kwargs) -> dict:
        return await self.request("HEAD", url, **kwargs)

    async def get_json(self, url: str, **kwargs) -> dict:
        r = await self.get(url, **kwargs)
        if r["error"] or r["status"] >= 400:
            return {"_error": r["error"] or f"HTTP {r['status']}", "_raw": r}
        try:
            return json.loads(r["text"])
        except Exception as e:
            return {"_error": f"JSON: {e}", "_raw": r}
