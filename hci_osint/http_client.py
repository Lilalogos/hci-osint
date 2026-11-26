"""Shared async HTTP client with per-host limits and SQLite cache."""

from __future__ import annotations

import asyncio
import hashlib
from datetime import datetime, timedelta
from typing import Optional
from urllib.parse import urlparse

import httpx

from hci_osint.store import Store

USER_AGENT = (
    "HCI-OSINT/0.1 (+https://github.com/local/hci-osint; research database hygiene; "
    "contact: local)"
)


class HttpClient:
    def __init__(
        self,
        store: Store,
        concurrency: int = 20,
        per_host: int = 2,
        timeout: float = 20.0,
        cache_hours: int = 72,
    ):
        self.store = store
        self.concurrency = concurrency
        self.per_host = per_host
        self.timeout = timeout
        self.cache_hours = cache_hours
        self._sem = asyncio.Semaphore(concurrency)
        self._host_sems: dict[str, asyncio.Semaphore] = {}
        self._client: Optional[httpx.AsyncClient] = None

    def _host_sem(self, host: str) -> asyncio.Semaphore:
        if host not in self._host_sems:
            self._host_sems[host] = asyncio.Semaphore(self.per_host)
        return self._host_sems[host]

    async def __aenter__(self) -> "HttpClient":
        self._client = httpx.AsyncClient(
            follow_redirects=True,
            timeout=httpx.Timeout(self.timeout),
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            verify=True,
        )
        return self

    async def __aexit__(self, *exc) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def cache_key(method: str, url: str) -> str:
        return hashlib.sha1(f"{method}:{url}".encode()).hexdigest()

    async def request(
        self,
        method: str,
        url: str,
        *,
        use_cache: bool = True,
        max_body: int = 500_000,
        **kwargs,
    ) -> dict:
        key = self.cache_key(method.upper(), url)
        if use_cache:
            cached = self.store.cache_get(key)
            if cached is not None:
                body = cached["body"] or b""
                return {
                    "url": url,
                    "final_url": cached["headers"].get("x-final-url", url),
                    "status": cached["status"],
                    "headers": cached["headers"],
                    "body": body,
                    "text": body.decode("utf-8", errors="replace") if body else "",
                    "from_cache": True,
                    "error": None,
                }

        host = urlparse(url).hostname or ""
        async with self._sem, self._host_sem(host):
            assert self._client is not None
            try:
                resp = await self._client.request(method.upper(), url, **kwargs)
                body = resp.content[:max_body]
                headers = {k.lower(): v for k, v in resp.headers.items()}
                headers["x-final-url"] = str(resp.url)
                expires = (datetime.utcnow() + timedelta(hours=self.cache_hours)).isoformat()
                self.store.cache_set(key, resp.status_code, headers, body, expires)
                return {
                    "url": url,
                    "final_url": str(resp.url),
                    "status": resp.status_code,
                    "headers": headers,
                    "body": body,
                    "text": body.decode("utf-8", errors="replace"),
                    "from_cache": False,
                    "error": None,
                }
            except httpx.HTTPError as e:
                err = f"{type(e).__name__}: {e}"
                self.store.cache_set(
                    key,
                    0,
                    {"x-error": err, "x-final-url": url},
                    b"",
                    (datetime.utcnow() + timedelta(hours=6)).isoformat(),
                )
                return {
                    "url": url,
                    "final_url": url,
                    "status": 0,
                    "headers": {},
                    "body": b"",
                    "text": "",
                    "from_cache": False,
                    "error": err,
                }

    async def get(self, url: str, **kwargs) -> dict:
        return await self.request("GET", url, **kwargs)

    async def head(self, url: str, **kwargs) -> dict:
        return await self.request("HEAD", url, **kwargs)

    async def get_json(self, url: str, **kwargs) -> dict:
        r = await self.get(url, **kwargs)
        if r["error"] or r["status"] >= 400:
            return {"_error": r["error"] or f"HTTP {r['status']}", "_raw": r}
        import json

        try:
            return json.loads(r["text"])
        except Exception as e:
            return {"_error": f"JSON: {e}", "_raw": r}
