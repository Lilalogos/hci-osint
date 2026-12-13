"""Pack node photos into one JSON of data URIs per graph."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import urllib.request
from pathlib import Path

MAX_BYTES = 6000
THUMB_EDGE = 128
THUMB_MAX_BYTES = 12_000
REMOTE_DIR = "static/photos/remote"
MIME = {".webp": "image/webp", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}


def remote_photo_rel(url: str) -> str:
    return f"{REMOTE_DIR}/{hashlib.sha1(url.encode('utf-8')).hexdigest()[:12]}.webp"


def cache_remote_photos(urls, static_parent: Path, timeout: float = 8.0) -> dict[str, str]:
    """Download remote photos once into static/photos/remote as small WebP.

    static_parent is the folder that holds static/, so the cached files ship
    with the UI. Returns url -> site-relative path for every cached url.
    """
    from PIL import Image

    cached: dict[str, str] = {}
    for url in sorted({u for u in urls if u.startswith(("http://", "https://"))}):
        rel = remote_photo_rel(url)
        dest = static_parent / rel
        if not dest.is_file():
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=timeout) as response:
                    body = response.read()
                with Image.open(io.BytesIO(body)) as img:
                    frame = img.convert("RGBA")
                frame.thumbnail((240, 240), Image.Resampling.LANCZOS)
                dest.parent.mkdir(parents=True, exist_ok=True)
                frame.save(dest, "WEBP", quality=78, method=4)
            except Exception:
                continue
        cached[url] = rel
    return cached


def localize_remote_photos(photos: dict, site_root: Path) -> dict:
    """Point remote photo urls at their cached copy when one exists."""
    out = {}
    for node_id, rel in photos.items():
        if rel.startswith(("http://", "https://")):
            local = remote_photo_rel(rel)
            if (site_root / local).is_file():
                rel = local
        out[node_id] = rel
    return out


def photo_data_uri(path: Path) -> str | None:
    mime = MIME.get(path.suffix.lower())
    if not mime or not path.is_file():
        return None
    body = path.read_bytes()
    if len(body) > MAX_BYTES:
        body = _thumbnail_webp(body)
        mime = "image/webp"
        if not body or len(body) > THUMB_MAX_BYTES:
            return None
    return f"data:{mime};base64," + base64.b64encode(body).decode("ascii")


def _thumbnail_webp(body: bytes) -> bytes | None:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(body)) as img:
            frame = img.convert("RGBA")
        frame.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.Resampling.LANCZOS)
        out = io.BytesIO()
        frame.save(out, "WEBP", quality=72, method=4)
        return out.getvalue()
    except Exception:
        return None


def write_photo_pack(node_ids, photos: dict, site_root: Path, out_path: Path) -> int:
    """photos: node id -> relative path such as static/photos/ab12.webp."""
    pack = {}
    for node_id in node_ids:
        rel = photos.get(node_id) or ""
        if not rel or rel.startswith(("http://", "https://", "data:")):
            continue
        uri = photo_data_uri(site_root / rel.lstrip("/"))
        if uri:
            pack[node_id] = uri
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(pack, separators=(",", ":")), encoding="utf-8")
    return len(pack)


def compress_display_images(site_root: Path) -> dict[str, str]:
    """Rewrite oversized covers and logos to WebP at the size the page shows.

    Covers sit on the shelf at about 112×168, logos in a 40px face. The
    returned map is old site-relative path to the new WebP path. Portraits
    stay as they are. Missing Pillow leaves the originals in place.
    """
    try:
        from PIL import Image
    except ImportError:
        return {}
    mapping: dict[str, str] = {}
    specs = (
        ("static/photos/covers", 360, 24_000),
        ("static/photos/logos", 96, 8_000),
    )
    for folder, max_edge, min_bytes in specs:
        root = site_root / folder
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in MIME:
                continue
            rel = path.relative_to(site_root).as_posix()
            new = _display_webp(path, site_root, max_edge, min_bytes, Image)
            if new and new != rel:
                mapping[rel] = new
    return mapping


def _display_webp(path: Path, site_root: Path, max_edge: int, min_bytes: int, image_mod) -> str:
    rel = path.relative_to(site_root).as_posix()
    try:
        size = path.stat().st_size
        with image_mod.open(path) as img:
            edge = max(img.size)
            if size <= min_bytes and edge <= max_edge:
                return rel
            frame = img.convert("RGBA")
        frame.thumbnail((max_edge, max_edge), image_mod.Resampling.LANCZOS)
        dest = path.with_suffix(".webp")
        frame.save(dest, "WEBP", quality=72, method=4)
    except Exception:
        return rel
    if not dest.is_file():
        return rel
    if dest != path and dest.stat().st_size >= size:
        dest.unlink(missing_ok=True)
        return rel
    return dest.relative_to(site_root).as_posix()
