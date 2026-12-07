"""Attach Google Books covers to shelf records that do not have one yet.

The ISBN image URL often returns Google's "no cover" placeholder. The Books
view API returns a real thumbnail only when Google actually has the book.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from urllib.parse import quote, urljoin

import httpx
from PIL import Image

from hci_osint.enrichers.books_openalex import BOOKS_PATH

COVER_DIR = Path(__file__).resolve().parents[1] / "web" / "static" / "photos" / "covers"
_ISBN = re.compile(r"97[89][-\d]{10,}")
_UA = "Mozilla/5.0 (compatible; HCI-OSINT/1.0; book covers)"
_CROSSREF = {"User-Agent": "HCI-OSINT/1.0 (mailto:hci-osint@local.research)"}


def _isbn_in(text: str) -> str:
    match = _ISBN.search(text or "")
    if not match:
        return ""
    digits = re.sub(r"\D", "", match.group(0))
    return digits[:13] if len(digits) >= 13 else ""


def _book_isbn(book: dict) -> str:
    return _isbn_in(f"{book.get('url') or ''} {book.get('id') or ''}")


def _thumb_url(raw: str) -> str:
    url = raw.replace("\\u0026", "&").replace("zoom=5", "zoom=2")
    url = re.sub(r"&edge=curl", "", url)
    return url


def _good_cover(path: Path) -> bool:
    try:
        with Image.open(path) as image:
            width, height = image.size
    except Exception:
        return False
    if width == 575 and height == 750:
        return False
    if width < 80 or height < 80:
        return False
    # Drop site banners. Square jackets and landscape proceedings stay.
    return width < height * 2.4


async def _bibkeys(client: httpx.AsyncClient, isbns: list[str]) -> dict[str, str]:
    found: dict[str, str] = {}
    for start in range(0, len(isbns), 30):
        chunk = isbns[start : start + 30]
        url = "https://books.google.com/books?jscmd=viewapi&bibkeys=" + ",".join(
            f"ISBN:{isbn}" for isbn in chunk
        )
        try:
            response = await client.get(url, headers={"User-Agent": _UA})
            text = response.text
        except httpx.HTTPError:
            continue
        payload = text.split("=", 1)[-1].strip().rstrip(";")
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        for key, info in data.items():
            thumb = (info or {}).get("thumbnail_url") or ""
            isbn = key.split(":")[-1]
            if thumb and isbn:
                found[isbn] = _thumb_url(thumb)
    return found


async def _download(client: httpx.AsyncClient, url: str, isbn: str) -> str:
    for suffix in (".jpg", ".png", ".webp"):
        existing = COVER_DIR / f"{isbn}{suffix}"
        if existing.exists() and existing.stat().st_size > 2000 and _good_cover(existing):
            return f"static/photos/covers/{existing.name}"
    try:
        response = await client.get(url, headers={"User-Agent": _UA}, follow_redirects=True)
    except httpx.HTTPError:
        return ""
    kind = (response.headers.get("content-type") or "").lower()
    if response.status_code != 200 or "image" not in kind or len(response.content) < 2000:
        return ""
    suffix = ".png" if "png" in kind else ".webp" if "webp" in kind else ".jpg"
    dest = COVER_DIR / f"{isbn}{suffix}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(response.content)
    if not _good_cover(dest):
        dest.unlink(missing_ok=True)
        return ""
    return f"static/photos/covers/{dest.name}"


async def _crossref_isbn(client: httpx.AsyncClient, book: dict) -> str:
    url = book.get("url") or ""
    doi = ""
    if "doi.org/" in url:
        doi = url.split("doi.org/", 1)[1].split("?", 1)[0]
    try:
        if doi:
            response = await client.get(
                "https://api.crossref.org/works/" + quote(doi, safe=""),
                headers=_CROSSREF,
            )
            message = response.json().get("message") or {}
        else:
            author = (book.get("authors") or "").split(",")[0].strip()
            query = f"{book.get('title') or ''} {author}".strip()
            response = await client.get(
                "https://api.crossref.org/works",
                params={"query.bibliographic": query, "rows": 3},
                headers=_CROSSREF,
            )
            items = (response.json().get("message") or {}).get("items") or []
            title = (book.get("title") or "").lower()[:48]
            message = {}
            for item in items:
                candidate = ((item.get("title") or [""])[0] or "").lower()
                if title and title[:24] in candidate:
                    message = item
                    break
        for value in message.get("ISBN") or []:
            isbn = _isbn_in(str(value))
            if isbn:
                return isbn
    except (httpx.HTTPError, json.JSONDecodeError, ValueError):
        return ""
    return ""


async def collect_covers(progress=None) -> dict:
    payload = json.loads(BOOKS_PATH.read_text(encoding="utf-8"))
    books = payload.get("books") or []
    by_isbn: dict[str, list[dict]] = {}
    for book in books:
        isbn = _book_isbn(book)
        if isbn:
            by_isbn.setdefault(isbn, []).append(book)

    limits = httpx.Limits(max_connections=12, max_keepalive_connections=6)
    timeout = httpx.Timeout(30.0)
    saved: dict[str, str] = {}

    async with httpx.AsyncClient(limits=limits, timeout=timeout, follow_redirects=True) as client:
        if progress:
            progress(f"Google Books for {len(by_isbn)} ISBNs", 0, len(by_isbn) or 1)
        thumbs = await _bibkeys(client, list(by_isbn))
        sem = asyncio.Semaphore(8)
        done = 0

        async def pull(isbn: str, url: str) -> None:
            nonlocal done
            async with sem:
                rel = await _download(client, url, isbn)
            if rel:
                saved[isbn] = rel
            done += 1
            if progress and done % 40 == 0:
                progress(f"Covers {len(saved)}", done, max(len(thumbs), 1))

        await asyncio.gather(*(pull(isbn, url) for isbn, url in thumbs.items()))

        missing = [book for book in books if _book_isbn(book) not in saved and not book.get("cover")]
        # Books whose ISBN Google does not stock, plus books with no ISBN at all.
        need_lookup = [
            book
            for book in books
            if _book_isbn(book) not in saved and _book_isbn(book) not in thumbs
        ]
        if progress:
            progress(f"Crossref ISBN for {len(need_lookup)} books", 0, len(need_lookup) or 1)
        extra: dict[str, str] = {}
        lookup_sem = asyncio.Semaphore(4)
        looked = 0

        async def lookup(book: dict) -> None:
            nonlocal looked
            async with lookup_sem:
                isbn = await _crossref_isbn(client, book)
            looked += 1
            if isbn and isbn not in saved and isbn not in by_isbn:
                extra[isbn] = isbn
                book["_lookup_isbn"] = isbn
            elif isbn:
                book["_lookup_isbn"] = isbn
            if progress and looked % 50 == 0:
                progress(f"Crossref {looked}", looked, len(need_lookup) or 1)

        await asyncio.gather(*(lookup(book) for book in need_lookup))
        new_isbns = [isbn for isbn in {book.get("_lookup_isbn") or "" for book in need_lookup} if isbn and isbn not in saved]
        more = await _bibkeys(client, new_isbns)
        await asyncio.gather(*(pull(isbn, url) for isbn, url in more.items() if isbn not in saved))

    linked = 0
    for book in books:
        isbn = book.pop("_lookup_isbn", None) or _book_isbn(book)
        path = saved.get(isbn or "")
        if path:
            book["cover"] = path
            book["cover_source"] = "google"
            linked += 1
        elif book.get("cover_source") == "google":
            book.pop("cover", None)
            book.pop("cover_source", None)

    payload["with_cover"] = linked
    BOOKS_PATH.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return {
        "isbns": len(by_isbn),
        "google_thumbs": len(thumbs),
        "files": len(saved),
        "books": linked,
        "still_without": len(books) - linked,
    }
