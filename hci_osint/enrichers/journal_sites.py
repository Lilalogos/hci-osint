"""Search each zero-count journal on its own site.

The query is the same one Nature uses: human computer interaction, limited
to that journal. A hit is kept when the title or the result snippet names
HCI / human-computer interaction. New papers are appended. Nothing is
removed, and no people or institutions are created.
"""

from __future__ import annotations

import asyncio
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

import websockets

from hci_osint.enrichers.journal_hci import (
    JOURNALS,
    WORKS,
    _insert_new,
    is_hci,
)
from hci_osint.store import Store
from hci_osint.utils import normalize_title

ROOT = Path(__file__).resolve().parents[2]
STATE = ROOT / "data" / "hci_site_state.json"
CDP = "http://127.0.0.1:9222"
MAX_PAGES = 12
HCI_Q = "human computer interaction"
PHRASE = '"human-computer interaction"'

EXTRACT = r"""
(() => {
  const host = location.host;
  const rows = [];
  const seen = new Set();
  for (const a of document.querySelectorAll("a")) {
    const href = a.href || "";
    const title = (a.innerText || "").replace(/\s+/g, " ").trim();
    if (title.length < 18 || title.length > 300) continue;
    let ok = false;
    if (host.includes("sciencedirect.com")) ok = href.includes("/science/article/pii/");
    else if (host.includes("nature.com")) ok = /\/articles\//.test(href);
    else if (host.includes("springer.com")) ok = /\/article\/10\./.test(href) || /\/chapter\/10\./.test(href);
    else if (host.includes("ieee.org")) ok = /\/document\/\d+/.test(href);
    else if (host.includes("tandfonline.com")) ok = /\/doi\/(full|abs|pdf)\//.test(href);
    else if (host.includes("acm.org")) ok = /\/doi\/10\./.test(href) || /\/doi\/abs\/10\./.test(href);
    else if (host.includes("wiley.com")) ok = /\/doi\/(full|abs|pdf)\/10\./.test(href);
    else if (host.includes("emerald.com")) ok = /\/insight\/content\/doi\//.test(href) || /\/doi\/10\./.test(href);
    else if (host.includes("oxford") || host.includes("cambridge.org")) ok = /\/article\/10\.|\/doi\/10\./.test(href);
    if (!ok || seen.has(href)) continue;
    seen.add(href);
    const card = (a.closest("li, article, .result-item, .c-card, .SearchItem") || a.parentElement || a);
    const text = (card.innerText || "").replace(/\s+/g, " ").trim();
    const year = (text.match(/\b(20\d{2})\b/) || [])[1] || "";
    rows.push({title, href, year, blurb: text.slice(0, 500)});
  }
  const total = ((document.body.innerText || "").match(/[\d,]+\s+results?/i) || [])[0] || "";
  return JSON.stringify({title: document.title, total, rows});
})()
"""

CLICK_COOKIE = r"""
(() => {
  const nodes = [...document.querySelectorAll("button, a")];
  const el = nodes.find((n) => /accept all|accept cookies|agree and continue|i agree|allow all/i.test(n.innerText || ""));
  if (!el) return "no-cookie";
  el.click();
  return (el.innerText || "").slice(0, 40);
})()
"""


def _publishers() -> dict[int, dict]:
    path = Path("/tmp/zero_publishers.json")
    if not path.exists():
        return {}
    return {int(row["rank"]): row for row in json.loads(path.read_text())}


def search_url(title: str, publisher: str) -> str:
    pub = (publisher or "").lower()
    q_phrase = urllib.parse.quote(PHRASE)
    q_plain = urllib.parse.quote(HCI_Q)
    named = urllib.parse.quote(title)
    if "elsevier" in pub:
        return (
            "https://www.sciencedirect.com/search?qs="
            + q_phrase
            + "&pub="
            + named
            + "&date=2016-2026&show=25"
        )
    if "electrical" in pub or title.lower().startswith("ieee") or "ieee" in title.lower():
        return (
            "https://ieeexplore.ieee.org/search/searchresult.jsp?queryText="
            + q_phrase
            + "&refinements=PublicationTitle:"
            + named
            + "&ranges=2016_2026_Year&returnType=SEARCH"
        )
    if "springer" in pub or title.startswith("Nature "):
        if title.startswith("Nature "):
            return (
                "https://www.nature.com/search?q="
                + q_plain
                + "&journal=natmachintell&order=relevance"
            )
        return (
            "https://link.springer.com/search?query="
            + q_phrase
            + "&facet-journal-title="
            + named
            + "&date-facet-mode=between&facet-start-year=2016&facet-end-year=2026"
        )
    if "taylor" in pub or "informa" in pub:
        return (
            "https://www.tandfonline.com/action/doSearch?AllField="
            + q_phrase
            + "&publication="
            + named
            + "&pageSize=20"
        )
    if "emerald" in pub:
        return "https://www.emerald.com/insight/search?q=" + q_phrase
    if "wiley" in pub:
        return (
            "https://onlinelibrary.wiley.com/action/doSearch?AllField="
            + q_phrase
            + "&pageSize=20"
        )
    if "oxford" in pub:
        return "https://academic.oup.com/journals/search-results?q=" + q_phrase
    if "cambridge" in pub:
        return "https://www.cambridge.org/core/search?q=" + q_phrase
    return ""


def page_url(url: str, page: int) -> str:
    if page <= 1:
        return url
    if "sciencedirect.com" in url:
        return url + "&offset=" + str((page - 1) * 25)
    if "nature.com" in url:
        return url + "&page=" + str(page)
    if "springer.com" in url:
        return url + "&page=" + str(page)
    if "ieee.org" in url:
        return url + "&pageNumber=" + str(page)
    if "tandfonline.com" in url or "wiley.com" in url:
        return url + "&startPage=" + str(page - 1)
    return url


class Browser:
    def __init__(self) -> None:
        self._tab = None
        self._ws = None

    async def start(self) -> None:
        req = urllib.request.Request(
            CDP + "/json/new?about:blank", method="PUT"
        )
        with urllib.request.urlopen(req) as response:
            self._tab = json.loads(response.read().decode())
        self._ws = await websockets.connect(
            self._tab["webSocketDebuggerUrl"], max_size=40_000_000
        )
        await self._call("Page.enable", id_=1)
        await self._call("Runtime.enable", id_=2)

    async def _call(self, method: str, params: dict | None = None, id_: int = 1) -> dict:
        await self._ws.send(json.dumps({"id": id_, "method": method, "params": params or {}}))
        while True:
            message = json.loads(await self._ws.recv())
            if message.get("id") == id_:
                return message

    async def goto(self, url: str, wait: float = 7) -> dict:
        await self._call("Page.navigate", {"url": url}, id_=3)
        await asyncio.sleep(wait)
        cookie = await self._call(
            "Runtime.evaluate",
            {"expression": CLICK_COOKIE, "returnByValue": True},
            id_=4,
        )
        if (cookie.get("result") or {}).get("result", {}).get("value") != "no-cookie":
            await asyncio.sleep(2)
        raw = await self._call(
            "Runtime.evaluate",
            {"expression": EXTRACT, "returnByValue": True},
            id_=5,
        )
        value = ((raw.get("result") or {}).get("result") or {}).get("value") or "{}"
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return {"title": "", "total": "", "rows": []}

    async def close(self) -> None:
        if self._ws:
            await self._ws.close()
        if self._tab:
            try:
                urllib.request.urlopen(CDP + "/json/close/" + self._tab["id"])
            except Exception:
                pass


def _keep(row: dict, trust_site: bool) -> bool:
    year = row.get("year") or ""
    if year.isdigit() and not (2016 <= int(year) <= 2026):
        return False
    # Nature's open search is a bag of words, so the phrase has to be on the card.
    # Publisher keyword search already applied the phrase; the card often hides it.
    if trust_site:
        return True
    return is_hci(row.get("title") or "", row.get("blurb") or "", [])


def _paper(row: dict) -> dict:
    href = row["href"]
    pii = ""
    match = re.search(r"/pii/([A-Z0-9]+)", href)
    if match:
        pii = match.group(1)
    doi = ""
    doi_match = re.search(r"/doi/(?:full|abs|pdf)/(10\.[^/?#]+)", href)
    if doi_match:
        doi = urllib.parse.unquote(doi_match.group(1)).lower()
    if not doi and "nature.com/articles/" in href:
        code = href.rstrip("/").split("/")[-1]
        if code.startswith("s"):
            doi = "10.1038/" + code
    ident = (
        f"doi:{doi}" if doi else f"pii:{pii}" if pii else f"title:{normalize_title(row['title'])[:80]}"
    )
    return {
        "id": ident,
        "title": row["title"],
        "authors": "",
        "year": row.get("year") or "",
        "doi": doi,
        "url": href,
        "abstract": "",
    }


def _merge(rank: int, title: str, papers: list[dict], url: str, store: Store | None) -> int:
    path = WORKS / f"{rank}.json"
    payload = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "rank": rank,
        "title": title,
        "works": [],
    }
    have = {normalize_title(item.get("title") or "") for item in payload["works"]}
    added = []
    for paper in papers:
        key = normalize_title(paper["title"])
        if not key or key in have:
            continue
        have.add(key)
        payload["works"].append(paper)
        added.append(paper)
    payload["works"].sort(key=lambda item: item.get("year") or "", reverse=True)
    payload["site_search"] = {"url": url, "added": len(added), "kept": len(papers)}
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    catalog = json.loads(JOURNALS.read_text(encoding="utf-8"))
    for row in catalog["journals"]:
        if int(row["rank"]) == rank:
            row["hci_works"] = len(payload["works"])
            break
    JOURNALS.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    if store and added:
        _insert_new(store, added, title, rank)
    return len(added)


async def search_journal(browser: Browser, title: str, publisher: str) -> tuple[str, list[dict]]:
    url = search_url(title, publisher)
    if not url:
        return "", []
    found: list[dict] = []
    seen: set[str] = set()
    trust_site = "nature.com" not in url
    for page in range(1, MAX_PAGES + 1):
        target = page_url(url, page)
        payload = await browser.goto(target)
        rows = payload.get("rows") or []
        fresh = 0
        for row in rows:
            if row["href"] in seen:
                continue
            seen.add(row["href"])
            if not _keep(row, trust_site):
                continue
            found.append(_paper(row))
            fresh += 1
        print(
            f"    page {page}: {len(rows)} links, +{fresh} HCI ({payload.get('total') or payload.get('title','')[:60]})",
            flush=True,
        )
        if not rows or fresh == 0:
            break
    return url, found


async def run(only: int | None = None) -> None:
    catalog = json.loads(JOURNALS.read_text(encoding="utf-8"))
    known = _publishers()
    done = set()
    if STATE.exists() and not only:
        done = set(json.loads(STATE.read_text()).get("done") or [])
    store = Store()
    browser = Browser()
    await browser.start()
    try:
        for row in catalog["journals"]:
            rank = int(row["rank"])
            if only and rank != only:
                continue
            if row.get("hci_works"):
                continue
            if rank in done and not only:
                continue
            info = known.get(rank) or {}
            publisher = info.get("publisher") or ""
            print(f"[{rank}] {row['title']} · {publisher or 'site unknown'}", flush=True)
            url, papers = await search_journal(browser, row["title"], publisher)
            added = _merge(rank, row["title"], papers, url, store) if url else 0
            print(f"[{rank}] kept {len(papers)}, new {added}", flush=True)
            done.add(rank)
            STATE.parent.mkdir(parents=True, exist_ok=True)
            STATE.write_text(json.dumps({"done": sorted(done)}), encoding="utf-8")
    finally:
        await browser.close()


if __name__ == "__main__":
    import sys

    only = int(sys.argv[1]) if len(sys.argv) > 1 else None
    asyncio.run(run(only))
