"""Attach public portrait URLs to lab leaders.

Sources, in order, only when the identifier matches the person:
- Wikidata image (P18) via ORCID (P496)
- English Wikipedia page image for the same Wikidata item
- Gravatar for an email stored on the person
- A portrait on the lab website, only when the page ties the image to that
  person's first and last name (profile URL, filename, or the same small card)
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import subprocess
import unicodedata
from html import unescape
from pathlib import Path
from typing import Optional
from urllib.parse import quote, urljoin, urlparse

import httpx

from hci_osint.store import Store
from hci_osint.types import NodeType

PHOTOS_DIR = Path(__file__).resolve().parents[1] / "web" / "static" / "photos"


def published_photo(url: str) -> str:
    """Point a stored portrait path at the file that is actually on disk.

    Portraits were converted to WebP, while the database still names the old JPEG.
    """
    text = str(url or "").strip()
    if not text or text.startswith(("http://", "https://", "data:")):
        return text
    path, _, query = text.partition("?")
    name = path.rsplit("/", 1)[-1]
    if not name or "." not in name:
        return text
    if (PHOTOS_DIR / name).is_file():
        return text
    webp = PHOTOS_DIR / f"{Path(name).stem}.webp"
    if not webp.is_file():
        return text
    prefix = path[: -len(name)] if path.endswith(name) else ""
    fixed = prefix + webp.name
    return f"{fixed}?{query}" if query else fixed

UA = "HCI-OSINT/1.0 (leader portraits; https://github.com/Lilalogos/hci-osint)"
ORCID_RE = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", re.I)


def orcid_of(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    m = ORCID_RE.search(str(value))
    return m.group(1).upper() if m else None


def commons_thumb(url: str, width: int = 256) -> str:
    url = url.replace("http://", "https://")
    if "width=" in url:
        return url
    joiner = "&" if "?" in url else "?"
    return f"{url}{joiner}width={width}"


def _batches(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


async def _wikidata_by_orcid(client: httpx.AsyncClient, orcids: list[str]) -> dict[str, dict]:
    """Return orcid -> {image?, enwiki?}."""
    found: dict[str, dict] = {}
    for batch in _batches(orcids, 80):
        values = " ".join(f'"{o}"' for o in batch)
        query = f"""
        SELECT ?orcid ?image ?enwiki WHERE {{
          VALUES ?orcid {{ {values} }}
          ?person wdt:P496 ?orcid .
          OPTIONAL {{ ?person wdt:P18 ?image }}
          OPTIONAL {{
            ?sitelink schema:about ?person ;
                      schema:isPartOf <https://en.wikipedia.org/> ;
                      schema:name ?enwiki .
          }}
        }}
        """
        resp = await client.get(
            "https://query.wikidata.org/sparql",
            params={"query": query, "format": "json"},
            headers={"Accept": "application/sparql-results+json", "User-Agent": UA},
            timeout=90,
        )
        resp.raise_for_status()
        for row in resp.json()["results"]["bindings"]:
            orcid = row["orcid"]["value"]
            slot = found.setdefault(orcid, {})
            if "image" in row and not slot.get("image"):
                slot["image"] = commons_thumb(row["image"]["value"])
            if "enwiki" in row and not slot.get("enwiki"):
                slot["enwiki"] = row["enwiki"]["value"]
        await asyncio.sleep(1.0)
    return found


async def _wiki_thumbs(client: httpx.AsyncClient, titles: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for batch in _batches(titles, 40):
        resp = await client.get(
            "https://en.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "prop": "pageimages",
                "piprop": "thumbnail",
                "pithumbsize": "256",
                "titles": "|".join(batch),
            },
            headers={"User-Agent": UA},
            timeout=40,
        )
        resp.raise_for_status()
        pages = (resp.json().get("query") or {}).get("pages") or {}
        for page in pages.values():
            title = page.get("title")
            thumb = ((page.get("thumbnail") or {}).get("source"))
            if title and thumb:
                out[title] = thumb
        await asyncio.sleep(0.3)
    return out


async def _gravatar(client: httpx.AsyncClient, email: str) -> Optional[str]:
    digest = hashlib.md5(email.strip().lower().encode()).hexdigest()
    url = f"https://www.gravatar.com/avatar/{digest}?d=404&s=256"
    try:
        resp = await client.head(url, timeout=15, follow_redirects=True)
    except httpx.HTTPError:
        return None
    if resp.status_code == 200:
        return url
    return None


async def collect_leader_photos(store: Store, progress=None) -> dict:
    people = store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
    by_orcid: dict[str, list] = {}
    for person in people:
        orcid = orcid_of(person.data.get("orcid"))
        if orcid:
            by_orcid.setdefault(orcid, []).append(person)

    async with httpx.AsyncClient(headers={"User-Agent": UA}) as client:
        if progress:
            progress(f"Wikidata for {len(by_orcid)} ORCIDs", 0, len(people))
        wiki = await _wikidata_by_orcid(client, list(by_orcid))
        need_titles = sorted({v["enwiki"] for v in wiki.values() if v.get("enwiki") and not v.get("image")})
        if progress:
            progress(f"Wikipedia thumbs {len(need_titles)}", 0, len(need_titles))
        thumbs = await _wiki_thumbs(client, need_titles) if need_titles else {}

        found = 0
        for orcid, persons in by_orcid.items():
            slot = wiki.get(orcid) or {}
            url = slot.get("image")
            source = "wikidata"
            if not url and slot.get("enwiki"):
                url = thumbs.get(slot["enwiki"])
                source = "wikipedia"
            if not url:
                continue
            for person in persons:
                if person.data.get("photo") == url:
                    found += 1
                    continue
                store.update_node_data(
                    person.id,
                    {"photo": url, "photo_source": source, "photo_checked": True},
                )
                found += 1

        # Gravatar only fills people still without a portrait
        email_jobs = []
        for person in people:
            if person.data.get("photo"):
                continue
            for email in person.data.get("emails") or []:
                if email and "@" in email:
                    email_jobs.append((person, email.strip().lower()))
                    break
        if progress:
            progress(f"Gravatar {len(email_jobs)}", 0, len(email_jobs))
        sem = asyncio.Semaphore(8)

        async def one(person, email):
            async with sem:
                url = await _gravatar(client, email)
            if not url:
                store.update_node_data(person.id, {"photo_checked": True})
                return
            store.update_node_data(
                person.id,
                {"photo": url, "photo_source": "gravatar", "photo_checked": True},
            )

        await asyncio.gather(*[one(p, e) for p, e in email_jobs])

    site = await harvest_site_portraits(store, progress=progress)
    local = await localize_photos(store, progress=progress)
    people = store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
    with_photo = sum(1 for p in people if p.data.get("photo"))
    # mark the rest as checked so the pass is complete
    for person in people:
        if not person.data.get("photo_checked"):
            store.update_node_data(person.id, {"photo_checked": True})
    return {
        "people": len(people),
        "with_photo": with_photo,
        "orcid_queried": len(by_orcid),
        "gravatar_tried": len(email_jobs),
        "site_pages": site.get("pages", 0),
        "site_matched": site.get("matched", 0),
        "localized": local.get("saved", 0),
    }


_SKIP_HREF = re.compile(
    r"linkedin\.com|facebook\.com|twitter\.com|(^|\.)x\.com|instagram\.com|"
    r"youtube\.com|tiktok\.com|scholar\.google|sharepoint\.com|mailto:|javascript:",
    re.I,
)
_INDEX_WORD = re.compile(
    r"(?<![a-z])(people|members|team|faculty|staff|mitarbeiter|personen|equipe|personnes|our-team)(?![a-z])"
)
_BAD_IMG = re.compile(
    r"logo|icon|sprite|banner|badge|wordmark|favicon|seal|spacer|pixel|placeholder|"
    r"no[-_]?image|1x1|blank|arrow|button|social|facebook|twitter|linkedin|instagram|"
    r"youtube|flag|emoji|gravatar|wp-includes|generic|default-avatar|silhouette|"
    r"anonymous|user-default|header|footer|nav-|navbar",
    re.I,
)
_ALIVE = {None, "", "жив", "редирект", "смена домена", "не проверен"}
_GENERIC_PHOTO = re.compile(
    r"collection-image|hero|cover|slide|gallery|banner|stock|thumb-default|logo",
    re.I,
)


def fold(value: str) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return text.casefold()


def name_forms(value: str) -> set[str]:
    raw = value or ""
    expanded = (
        raw.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
        .replace("Ä", "ae").replace("Ö", "oe").replace("Ü", "ue")
        .replace("ø", "oe").replace("Ø", "oe")
        .replace("æ", "ae").replace("Æ", "ae")
        .replace("ß", "ss").replace("ł", "l").replace("Ł", "l")
        .replace("đ", "d").replace("Đ", "d")
    )
    return {f for f in (fold(raw), fold(expanded)) if len(f) >= 2}


def has_word(text: str, word: str) -> bool:
    if len(word) < 2:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text) is not None


def has_form(text: str, forms: set[str], min_len: int = 2) -> bool:
    return any(has_word(text, form) for form in forms if len(form) >= min_len)


def keep_image(url: str, last_forms: set[str]) -> bool:
    blob = fold(url.replace("-", " ").replace("_", " ").replace("%20", " "))
    if has_form(blob, last_forms, 3):
        return True
    return _GENERIC_PHOTO.search(url) is None


def acceptable_image(url: str) -> bool:
    if not url or url.startswith("data:"):
        return False
    if _BAD_IMG.search(url):
        return False
    low = url.lower()
    path = urlparse(url).path.lower()
    if path.endswith((".svg", ".gif", ".ico", ".bmp", ".pdf", ".js", ".css", ".mjs")):
        return False
    if path.rstrip("/").endswith("/js") or "googletagmanager" in low or "jquery" in low:
        return False
    return True


def abs_image(base: str, src: str) -> Optional[str]:
    src = (src or "").strip()
    if not src or src.startswith("data:"):
        return None
    url = urljoin(base, src)
    return url if acceptable_image(url) else None


def _img_sources(img) -> list[str]:
    found = []
    for attr in ("src", "data-src", "data-lazy-src", "data-original", "data-lazy"):
        value = img.attributes.get(attr)
        if value:
            found.append(value)
    srcset = img.attributes.get("srcset") or img.attributes.get("data-srcset") or ""
    if srcset:
        first = srcset.split(",")[0].strip().split(" ")[0]
        if first:
            found.append(first)
    return found


def match_portraits(page_url: str, html: str, members: list) -> dict[str, str]:
    """Map person id -> image URL when the page itself ties them together."""
    from selectolax.lexbor import LexborHTMLParser as HTMLParser

    if not html or not members:
        return {}
    tree = HTMLParser(html)
    raw = unescape(html)
    images: list[tuple[str, str, str]] = []
    for img in tree.css("img"):
        src = None
        for candidate in _img_sources(img):
            src = abs_image(page_url, candidate)
            if src:
                break
        if not src:
            continue
        context = ""
        node = img.parent
        for _ in range(7):
            if node is None or (node.tag or "").lower() in {"html", "body"}:
                break
            text = " ".join((node.text() or "").split())
            if 12 <= len(text) <= 420:
                context = fold(text)
                break
            node = node.parent
        images.append((src, context, fold(f"{img.attributes.get('alt') or ''} {src}")))

    found: dict[str, str] = {}
    page_fold = fold(urlparse(page_url).path.replace("-", " ").replace("_", " ").replace(".", " "))
    for person in members:
        first_forms = name_forms(person.data.get("first_name") or "")
        last_forms = name_forms(person.data.get("last_name") or "")
        if not last_forms or not first_forms:
            continue
        # filename or alt carries the surname, and the card or the URL carries the given name
        for src, context, blob in images:
            if not has_form(blob, last_forms, 3):
                continue
            if has_form(context, first_forms, 2) or has_form(page_fold, first_forms, 2) or has_form(blob, first_forms, 3):
                if keep_image(src, last_forms):
                    found[person.id] = src
                    break
        if person.id in found:
            continue
        cards = [
            (len(context), src)
            for src, context, _blob in images
            if has_form(context, last_forms, 3) and has_form(context, first_forms, 2)
        ]
        if cards:
            cards.sort()
            if (len(cards) == 1 or cards[0][0] + 40 < cards[1][0]) and keep_image(cards[0][1], last_forms):
                found[person.id] = cards[0][1]
                continue
        window_hit = _image_near_name(
            raw, page_url, first_forms, last_forms, person.data.get("last_name") or ""
        )
        if window_hit and keep_image(window_hit, last_forms):
            found[person.id] = window_hit
            continue
        if has_form(page_fold, last_forms, 4) and has_form(page_fold, first_forms, 2):
            og = _og_image(tree, page_url)
            if og and has_form(fold(og.replace("-", " ").replace("_", " ")), last_forms, 3):
                found[person.id] = og

    counts: dict[str, int] = {}
    for url in found.values():
        counts[url] = counts.get(url, 0) + 1
    return {pid: url for pid, url in found.items() if counts[url] == 1}


def _og_image(tree, page_url: str) -> Optional[str]:
    for sel in ("meta[property='og:image']", "meta[name='og:image']", "meta[name='twitter:image']"):
        el = tree.css_first(sel)
        if not el:
            continue
        url = abs_image(page_url, el.attributes.get("content") or "")
        if url:
            return url
    return None


def _image_near_name(
    raw: str, page_url: str, first_forms: set[str], last_forms: set[str], last_name: str
) -> Optional[str]:
    needles = [last_name] if len(last_name) >= 3 else []
    needles.extend(sorted(last_forms, key=len, reverse=True))
    seen_needles: set[str] = set()
    for last in needles:
        key = last.casefold()
        if key in seen_needles or len(last) < 3:
            continue
        seen_needles.add(key)
        for match in re.finditer(rf"(?<![A-Za-z0-9]){re.escape(last)}(?![A-Za-z0-9])", raw, re.I):
            window = raw[max(0, match.start() - 900) : match.end() + 500]
            folded_window = fold(window)
            if not has_form(folded_window, first_forms, 2):
                continue
            urls = re.findall(r"""url\(\s*['\"]?([^)'\"]+)""", window, re.I)
            urls += re.findall(
                r"""(?:src|data-src|data-lazy-src|data-original)=['\"]([^'\"]+)""",
                window,
                re.I,
            )
            good = []
            for src in urls:
                url = abs_image(page_url, src)
                if url:
                    good.append(url)
            unique = list(dict.fromkeys(good))
            named = [url for url in unique if has_form(fold(url), last_forms, 3)]
            if len(named) == 1:
                return named[0]
            if len(unique) == 1:
                return unique[0]
    return None


def _candidate_pages(html: str, base: str, members: list) -> tuple[list[str], list[str]]:
    from selectolax.lexbor import LexborHTMLParser as HTMLParser

    tree = HTMLParser(html or "")
    profiles: list[str] = []
    indexes: list[str] = []
    seen: set[str] = set()
    base_host = (urlparse(base).hostname or "").lower()
    for anchor in tree.css("a"):
        href = anchor.attributes.get("href") or ""
        if not href or href.startswith(("#", "mailto:", "javascript:")):
            continue
        absolute = urljoin(base, href).split("#")[0]
        parsed = urlparse(absolute)
        if parsed.scheme not in {"http", "https"} or _SKIP_HREF.search(absolute):
            continue
        if parsed.path.lower().endswith((".pdf", ".zip", ".ppt", ".pptx", ".doc", ".docx")):
            continue
        if absolute in seen:
            continue
        text = fold(anchor.text() or "")
        host = (parsed.hostname or "").lower()
        same_site = host == base_host or host.endswith("." + base_host) or base_host.endswith("." + host)
        is_profile = False
        for person in members:
            if has_form(text, name_forms(person.data.get("last_name") or ""), 3) and has_form(
                text, name_forms(person.data.get("first_name") or ""), 2
            ):
                profiles.append(absolute)
                seen.add(absolute)
                is_profile = True
                break
        if is_profile:
            continue
        path_fold = fold(parsed.path.replace("-", " ").replace("_", " "))
        if same_site and (_INDEX_WORD.search(path_fold) or _INDEX_WORD.search(text)):
            indexes.append(absolute)
            seen.add(absolute)
    return profiles[:8], indexes[:2]


def _guess_indexes(base: str) -> list[str]:
    parsed = urlparse(base)
    if not parsed.scheme or not parsed.hostname:
        return []
    path = parsed.path or "/"
    if not path.endswith("/"):
        path = path.rsplit("/", 1)[0] + "/"
    root = f"{parsed.scheme}://{parsed.hostname}{path}"
    return [urljoin(root, suffix) for suffix in ("people", "team", "members")]


def _image_magic(body: bytes) -> bool:
    return (
        body.startswith(b"\xff\xd8\xff")
        or body.startswith(b"\x89PNG\r\n\x1a\n")
        or body.startswith(b"RIFF")
        or body.startswith(b"GIF8")
    )


async def harvest_site_portraits(store: Store, progress=None, only_lab_ids=None, write: bool = True) -> dict:
    from hci_osint.http_client import HttpClient

    labs = {lab.id: lab for lab in store.get_nodes(type=NodeType.LAB, limit=100_000)}
    pending = [
        person
        for person in store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
        if not person.data.get("photo")
    ]
    by_lab: dict[str, list] = {}
    for person in pending:
        for lab_id in person.data.get("labs") or []:
            if only_lab_ids and lab_id not in only_lab_ids:
                continue
            lab = labs.get(lab_id)
            if not lab or not lab.data.get("website"):
                continue
            if lab.data.get("site_status") not in _ALIVE:
                continue
            by_lab.setdefault(lab_id, []).append(person)

    state = {"matched": 0, "pages": 0, "done": 0}
    examples: list[tuple[str, str]] = []
    lab_ids = list(by_lab)
    total = len(lab_ids)

    async def one(lab_id: str) -> None:
        lab = labs[lab_id]
        members = [person for person in by_lab[lab_id] if not person.data.get("photo")]
        if not members:
            state["done"] += 1
            return
        base = lab.data.get("final_url") or lab.data.get("website")
        cached = store.cache_get(f"html:{lab.id}")
        html = ""
        if cached and cached.get("body"):
            body = cached["body"]
            html = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else body
            base = (cached.get("headers") or {}).get("x-final-url") or base
        elif base:
            result = await http.get(base, max_body=400_000)
            state["pages"] += 1
            if result["status"] and result["status"] < 400:
                html = result["text"]
                base = result["final_url"] or base
        if html and base:
            hits = match_portraits(base, html, members)
            profiles, indexes = _candidate_pages(html, base, members)
            extra = profiles + [url for url in indexes if url.rstrip("/") != base.rstrip("/")]
            if not indexes:
                extra.extend(_guess_indexes(base)[:2])
            seen = {base.rstrip("/")}
            for url in extra:
                if url.rstrip("/") in seen:
                    continue
                seen.add(url.rstrip("/"))
                if len(seen) > 10:
                    break
                result = await http.get(url, max_body=400_000)
                state["pages"] += 1
                if not result["text"] or not result["status"] or result["status"] >= 400:
                    continue
                for pid, url_hit in match_portraits(result["final_url"] or url, result["text"], members).items():
                    hits.setdefault(pid, url_hit)
            for person in members:
                url = hits.get(person.id)
                if not url or person.data.get("photo"):
                    continue
                person.data["photo"] = url
                state["matched"] += 1
                if len(examples) < 40:
                    examples.append((person.label, url))
                if write:
                    store.update_node_data(
                        person.id,
                        {"photo": url, "photo_source": "website", "photo_remote": url, "photo_checked": True},
                    )
        state["done"] += 1
        if progress and state["done"] % 40 == 0:
            progress(
                f"Lab sites {state['done']}/{total}, portraits {state['matched']}",
                state["done"],
                total,
            )

    async with HttpClient(store, concurrency=14, per_host=1, timeout=12, cache_hours=24 * 14) as http:
        if progress:
            progress(f"Lab sites 0/{total}, portraits 0", 0, total)
        await asyncio.gather(*(one(lab_id) for lab_id in lab_ids))
    if progress:
        progress(f"Lab sites done, portraits {state['matched']}", total, total)
    return {"labs": total, "pages": state["pages"], "matched": state["matched"], "examples": examples}


async def localize_photos(store: Store, progress=None) -> dict:
    """Save portraits next to the UI so the graph can draw them without CORS."""
    from hci_osint.http_client import HttpClient

    PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
    people = [
        person
        for person in store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
        if str(person.data.get("photo") or "").startswith("http")
    ]
    state = {"saved": 0, "dropped": 0, "done": 0}
    total = len(people)

    async def one(person) -> None:
        remote = person.data.get("photo")
        file_id = person.id.split(":")[-1]
        dest = PHOTOS_DIR / f"{file_id}.jpg"
        if dest.exists() and dest.stat().st_size > 1500:
            state["saved"] += 1
            store.update_node_data(
                person.id,
                {"photo": f"static/photos/{file_id}.jpg", "photo_remote": remote, "photo_checked": True},
            )
            state["done"] += 1
            return
        headers = {}
        try:
            remote.encode("ascii")
            headers["Referer"] = remote
        except UnicodeEncodeError:
            headers["Referer"] = "https://commons.wikimedia.org/"
        try:
            result = await http.get(remote, max_body=4_000_000, headers=headers)
        except Exception:
            state["dropped"] += 1
            state["done"] += 1
            return
        body = result.get("body") or b""
        content_type = (result.get("headers") or {}).get("content-type", "")
        looks_html = body[:200].lstrip().lower().startswith((b"<!doctype", b"<html", b"<head"))
        bad_body = looks_html or (
            result.get("status") == 200 and (len(body) < 2500 or (
                content_type and not content_type.startswith("image/") and not _image_magic(body)
            ))
        )
        if result.get("status") != 200 or bad_body or not _save_thumb(body, dest):
            state["dropped"] += 1
            if (bad_body or result.get("status") == 200) and person.data.get("photo_source") == "website":
                store.update_node_data(person.id, {"photo": "", "photo_checked": True})
        else:
            state["saved"] += 1
            store.update_node_data(
                person.id,
                {"photo": f"static/photos/{file_id}.jpg", "photo_remote": remote, "photo_checked": True},
            )
        state["done"] += 1
        if progress and state["done"] % 40 == 0:
            progress(f"Saving portraits {state['done']}/{total}", state["done"], total)

    async with HttpClient(store, concurrency=10, per_host=2, timeout=20, cache_hours=24 * 30) as http:
        if progress:
            progress(f"Saving portraits 0/{total}", 0, total)
        await asyncio.gather(*(one(person) for person in people))
    return {"saved": state["saved"], "dropped": state["dropped"], "tried": total}


def _save_thumb(body: bytes, dest: Path) -> bool:
    raw = dest.with_suffix(".bin")
    raw.write_bytes(body)
    try:
        proc = subprocess.run(
            ["sips", "-s", "format", "jpeg", "-s", "formatOptions", "72", "-Z", "256", str(raw), "--out", str(dest)],
            capture_output=True,
            timeout=20,
        )
        if proc.returncode != 0 or not dest.exists() or dest.stat().st_size < 1500:
            return False
        info = subprocess.run(
            ["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(dest)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        nums = [int(part) for part in re.findall(r"pixel(?:Width|Height): (\d+)", info.stdout)]
        if len(nums) == 2:
            width, height = nums
            if width < 48 or height < 48:
                dest.unlink(missing_ok=True)
                return False
            ratio = width / height
            if ratio > 1.85 or ratio < 0.45:
                dest.unlink(missing_ok=True)
                return False
        return True
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        raw.unlink(missing_ok=True)
