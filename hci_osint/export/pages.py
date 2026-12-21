"""Build a static GitHub Pages snapshot of the browser UI."""

from __future__ import annotations

import shutil
from pathlib import Path

from hci_osint.store import Store

STATIC = Path(__file__).resolve().parents[1] / "web" / "static"


def _copy_ui(out: Path) -> None:
    static_out = out / "static"
    if static_out.exists():
        shutil.rmtree(static_out)
    shutil.copytree(
        STATIC,
        static_out,
        ignore=shutil.ignore_patterns("__pycache__", "*.py", "shell.html"),
    )
    (static_out / "index.html").unlink(missing_ok=True)
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/', 'href="static/')
    html = html.replace('src="/static/', 'src="static/')
    html = html.replace('href="/network"', 'href="static/network/index.html"')
    version = "1"
    token = "app.js?v="
    at = html.find(token)
    if at != -1:
        version = html[at + len(token):].split('"', 1)[0]
    needle = '<script defer src="static/app.js'
    if needle not in html:
        needle = '<script src="static/app.js'
    html = html.replace(
        needle,
        f'<script defer src="static/pages-api.js?v={version}"></script>\n  <script defer src="static/app.js',
        1,
    )
    (out / "index.html").write_text(html, encoding="utf-8")
    _write_english_entry(out)

    shell_src = STATIC / "shell.html"
    if shell_src.exists():
        (out / "shell.html").write_text(shell_src.read_text(encoding="utf-8"), encoding="utf-8")

    net = static_out / "network" / "index.html"
    net_html = net.read_text(encoding="utf-8")
    net_html = net_html.replace('href="/static/network/', 'href="')
    net_html = net_html.replace('src="/static/network/', 'src="')
    net_html = net_html.replace('src="/static/vendor/', 'src="../vendor/')
    net_html = net_html.replace('href="/"', 'href="../../index.html"')
    net.write_text(net_html, encoding="utf-8")

    net_js = static_out / "network" / "network.js"
    js = net_js.read_text(encoding="utf-8")
    js = js.replace(
        'const DATA_URL = "/static/network/data/sample.json";',
        'const DATA_URL = "data/sample.json";',
    )
    net_js.write_text(js, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")


def _write_english_entry(out: Path) -> None:
    """Same UI at /en, with asset URLs resolved against the site root."""
    html = (out / "index.html").read_text(encoding="utf-8")
    boot = (
        "<script>\n"
        "    (function () {\n"
        "      var path = location.pathname.replace(/\\/en\\/?$/, \"/\");\n"
        "      if (path.slice(-1) !== \"/\") path += \"/\";\n"
        "      document.write('<base href=\"' + path + '\">');\n"
        "    })();\n"
        "    </script>\n    "
    )
    if "<head>" not in html:
        raise RuntimeError("index.html has no <head> for the English entry")
    html = html.replace("<head>", "<head>\n    " + boot, 1)
    dest = out / "en"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "index.html").write_text(html, encoding="utf-8")


def _copy_sw(out: Path) -> None:
    src = Path(__file__).resolve().parents[1] / "web" / "sw.js"
    if not src.exists():
        return
    (out / "sw.js").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")


def export_pages(store: Store, out: Path) -> dict:
    """Write a GitHub Pages site (docs/) that serves the UI from JSON snapshots."""
    from hci_osint.export.snapshot import capture_state, inject_runtime_hints, write_pages_data

    out = Path(out)
    state = capture_state(out / "data") if (out / "data").exists() else {}
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "data").mkdir()
    print("UI…", flush=True)
    _copy_ui(out)
    manifest = write_pages_data(store, out / "data", state)
    inject_runtime_hints(out, manifest)
    _write_english_entry(out)
    _copy_sw(out)
    total = sum(path.stat().st_size for path in (out / "data").rglob("*") if path.is_file())
    print(f"wrote {out}  json={total/1e6:.1f} MB", flush=True)
    return {"out": str(out), "bytes": total, "manifest": manifest}


def refresh_pages_data(store: Store, out: Path) -> dict:
    """Rewrite the Pages data files from the database without deleting books or the UI."""
    from hci_osint.export.snapshot import capture_state, inject_runtime_hints, write_pages_data

    out = Path(out)
    data = out / "data"
    data.mkdir(parents=True, exist_ok=True)
    state = capture_state(data)
    manifest = write_pages_data(store, data, state)
    inject_runtime_hints(out, manifest)
    _write_english_entry(out)
    _copy_sw(out)
    print(
        f"refreshed {out}  nodes={manifest.get('counts', {}).get('nodes')} pubs={manifest.get('counts', {}).get('publications')}",
        flush=True,
    )
    return manifest
