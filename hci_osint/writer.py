"""Write enriched xlsx copy with new columns and report sheets."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font

from hci_osint.store import Store
from hci_osint.types import NodeType


def write_enriched(
    source: Path | str,
    store: Store,
    out: Optional[Path | str] = None,
) -> Path:
    source = Path(source)
    if out is None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        out = source.with_name(f"HCI_centers_world_enriched_{stamp}.xlsx")
    out = Path(out)

    wb = load_workbook(source)
    sheet_name = "Лаборатории и группы"
    ws = wb[sheet_name]

    # Map existing headers
    headers = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
    # Replace/append enrichment columns (idempotent if re-running)
    from hci_osint.topics import TAG_LABELS_RU

    topic_extra = [
        "Тема (primary)",
        "Тема RU",
        "Теги",
        "Уверенность темы",
    ]
    extra = [
        "Статус сайта",
        "Итоговый URL",
        "OpenAlex: совпадение руководителей",
        "Возможный дубль",
        "Публикаций за 12 мес.",
        *topic_extra,
    ]
    # If columns already exist from a previous enrich, reuse their indices
    header_index = {h: i + 1 for i, h in enumerate(headers) if h}
    start_col = len(headers) + 1
    col_map: dict[str, int] = {}
    for h in extra:
        if h in header_index:
            col_map[h] = header_index[h]
        else:
            col_map[h] = start_col
            cell = ws.cell(1, start_col, h)
            cell.font = Font(bold=True)
            start_col += 1

    # Index labs by row_num
    labs = {
        n.data.get("row_num"): n
        for n in store.get_nodes(type=NodeType.LAB, limit=100_000)
    }

    # Build person openalex summary per lab
    people = store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000)
    people_by_lab: dict[str, list] = {}
    for p in people:
        for lid in p.data.get("labs") or []:
            people_by_lab.setdefault(lid, []).append(p)

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        row_num = row[0].value
        try:
            row_num = int(row_num)
        except Exception:
            continue
        lab = labs.get(row_num)
        if not lab:
            continue
        r = row[0].row
        ws.cell(r, col_map["Статус сайта"], lab.data.get("site_status") or "")
        ws.cell(r, col_map["Итоговый URL"], lab.data.get("final_url") or "")
        # openalex summary
        matched = []
        for p in people_by_lab.get(lab.id, []):
            if p.data.get("openalex_id"):
                conf = p.data.get("openalex_confidence") or 0
                flag = " ⚠переезд" if p.data.get("possibly_moved") else ""
                matched.append(f"{p.label} ({conf:.0%}){flag}")
        ws.cell(r, col_map["OpenAlex: совпадение руководителей"], "; ".join(matched))
        ws.cell(
            r,
            col_map["Возможный дубль"],
            "да" if lab.data.get("possible_duplicate") else "",
        )
        ws.cell(r, col_map["Публикаций за 12 мес."], lab.data.get("pub_count_12m") or 0)

        primary = lab.data.get("primary_tag") or ""
        tags = lab.data.get("tags") or []
        conf = lab.data.get("tag_confidence") or {}
        conf_s = ""
        if primary and isinstance(conf, dict):
            conf_s = str(conf.get(primary, ""))
        elif isinstance(conf, (int, float)):
            conf_s = str(conf)
        ws.cell(r, col_map["Тема (primary)"], primary)
        ws.cell(r, col_map["Тема RU"], TAG_LABELS_RU.get(primary, primary))
        ws.cell(
            r,
            col_map["Теги"],
            ", ".join(tags) if isinstance(tags, list) else str(tags or ""),
        )
        ws.cell(r, col_map["Уверенность темы"], conf_s)

    # Report sheets
    _sheet_sites(wb, store)
    _sheet_leaders(wb, store)
    _sheet_coauthors(wb, store)
    _sheet_dupes(wb, store)
    _sheet_feed(wb, store)
    _sheet_osint(wb, store)
    _sheet_topics(wb, store)
    _sheet_summary(wb, store)

    wb.save(out)
    return out


def _ensure_sheet(wb: Workbook, name: str):
    if name in wb.sheetnames:
        del wb[name]
    return wb.create_sheet(name)


def _sheet_sites(wb, store: Store):
    ws = _ensure_sheet(wb, "Проверка сайтов")
    ws.append(
        ["Лаборатория", "Страна", "URL", "Статус", "Итоговый URL", "Код", "Совпадение контента", "Ошибка"]
    )
    for lab in store.get_nodes(type=NodeType.LAB, limit=100_000):
        if not lab.data.get("website"):
            continue
        ws.append(
            [
                lab.label,
                lab.data.get("country"),
                lab.data.get("website"),
                lab.data.get("site_status"),
                lab.data.get("final_url"),
                lab.data.get("status_code"),
                lab.data.get("content_match"),
                lab.data.get("site_error"),
            ]
        )


def _sheet_leaders(wb, store: Store):
    ws = _ensure_sheet(wb, "Руководители — OpenAlex")
    ws.append(
        [
            "Имя",
            "Лаборатории",
            "OpenAlex ID",
            "Уверенность",
            "ORCID",
            "Работ",
            "Цитирований",
            "Последняя аффилиация",
            "Возможный переезд",
        ]
    )
    labs = {n.id: n for n in store.get_nodes(type=NodeType.LAB, limit=100_000)}
    for p in store.get_nodes(type=NodeType.INDIVIDUAL, limit=100_000):
        lab_names = ", ".join(
            labs[lid].label for lid in (p.data.get("labs") or []) if lid in labs
        )
        ws.append(
            [
                p.label,
                lab_names,
                p.data.get("openalex_id"),
                p.data.get("openalex_confidence"),
                p.data.get("orcid"),
                p.data.get("works_count"),
                p.data.get("cited_by_count"),
                p.data.get("last_affiliation"),
                "да" if p.data.get("possibly_moved") else "",
            ]
        )


def _sheet_coauthors(wb, store: Store):
    ws = _ensure_sheet(wb, "Связи соавторства")
    ws.append(["Источник", "Цель", "Тип", "Число совместных", "Примеры"])
    with store.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM edges WHERE type='COAUTHOR'"
        ).fetchall()
    nodes = {
        n.id: n
        for n in store.get_nodes(limit=100_000)
    }
    import json

    for r in rows:
        data = json.loads(r["data"])
        src = nodes.get(r["source"])
        tgt = nodes.get(r["target"])
        ws.append(
            [
                src.label if src else r["source"],
                tgt.label if tgt else r["target"],
                src.type.value if src else "",
                data.get("count"),
                "; ".join(data.get("titles") or [])[:500],
            ]
        )


def _sheet_dupes(wb, store: Store):
    ws = _ensure_sheet(wb, "Дубли и пересечения")
    ws.append(["Узел", "Тип находки", "Значение", "Уверенность", "Данные"])
    import json

    for f in store.get_findings(enricher="dupes"):
        ws.append(
            [
                f["node_id"],
                f["kind"],
                f["value"],
                f["confidence"],
                json.dumps(f["data"], ensure_ascii=False)[:500],
            ]
        )


def _sheet_feed(wb, store: Store):
    ws = _ensure_sheet(wb, "Лента публикаций")
    ws.append(
        [
            "Дата",
            "Название",
            "Авторы",
            "Площадка",
            "Тип",
            "DOI",
            "URL",
            "Источники",
            "Страна",
            "Уверенность",
            "Новое",
        ]
    )
    for p in store.get_publications(limit=50_000):
        ws.append(
            [
                p.get("published"),
                p.get("title"),
                p.get("authors"),
                p.get("venue"),
                p.get("pub_type"),
                p.get("doi"),
                p.get("url"),
                ", ".join(p.get("sources") or []),
                p.get("country"),
                p.get("confidence"),
                "да" if p.get("is_new") else "",
            ]
        )


def _sheet_osint(wb, store: Store):
    ws = _ensure_sheet(wb, "OSINT")
    ws.append(["Узел", "Энричер", "Тип", "Значение", "Уверенность", "Источник"])
    for en in (
        "osint_contacts",
        "osint_socials",
        "osint_gravatar",
        "osint_whois",
        "osint_hudsonrock",
        "osint_breaches",
    ):
        for f in store.get_findings(enricher=en):
            ws.append(
                [
                    f["node_id"],
                    f["enricher"],
                    f["kind"],
                    f["value"],
                    f["confidence"],
                    f.get("source"),
                ]
            )


def _sheet_topics(wb, store: Store):
    from collections import Counter

    from hci_osint.topics import HCI_TAGS, TAG_LABELS_RU, TAG_SYNONYMS

    ws = _ensure_sheet(wb, "Темы")
    ws.append(
        [
            "Тема",
            "Тема RU",
            "Лабораторий (primary)",
            "Синонимы / варианты (фрагмент)",
        ]
    )
    labs = store.get_nodes(type=NodeType.LAB, limit=100_000)
    counts = Counter(
        (lab.data.get("primary_tag") or "") for lab in labs if lab.data.get("primary_tag")
    )
    for tag in HCI_TAGS:
        syns = TAG_SYNONYMS.get(tag) or ()
        ws.append(
            [
                tag,
                TAG_LABELS_RU.get(tag, tag),
                counts.get(tag, 0),
                "; ".join(syns[:18]),
            ]
        )
    ws.append([])
    ws.append(["Без темы", "", sum(1 for lab in labs if not lab.data.get("primary_tag")), ""])
    ws.append([])
    ws.append(["Лаборатория", "Страна", "Тема", "Теги", "Уверенность", "Исходный topic"])
    for lab in sorted(labs, key=lambda n: n.label.lower()):
        primary = lab.data.get("primary_tag") or ""
        tags = lab.data.get("tags") or []
        conf = lab.data.get("tag_confidence") or {}
        conf_v = conf.get(primary, "") if isinstance(conf, dict) else ""
        ws.append(
            [
                lab.label,
                lab.data.get("country"),
                primary,
                ", ".join(tags) if isinstance(tags, list) else "",
                conf_v,
                (lab.data.get("topic") or "")[:400],
            ]
        )


def _sheet_summary(wb, store: Store):
    from collections import Counter

    from hci_osint.topics import TAG_LABELS_RU

    ws = _ensure_sheet(wb, "Сводка проверки")
    stats = store.stats()
    ws.append(["Метрика", "Значение"])
    ws.append(["Узлов всего", sum(stats["nodes_by_type"].values())])
    for t, c in stats["nodes_by_type"].items():
        ws.append([f"  {t}", c])
    ws.append(["Рёбер", stats["edges"]])
    ws.append(["Находок", stats["findings"]])
    ws.append(["Публикаций", stats["publications"]])
    ws.append(["Новых публикаций", stats["new_publications"]])
    ws.append(["Последний прогон", stats["last_run"]])
    ws.append([])
    ws.append(["Статус сайта", "Число"])
    for s, c in stats["site_status"].items():
        ws.append([s, c])
    ws.append([])
    ws.append(["Страна", "Лабораторий"])
    for row in stats["countries"][:40]:
        ws.append([row["country"], row["count"]])
    ws.append([])
    ws.append(["Тема (primary)", "RU", "Лабораторий"])
    labs = store.get_nodes(type=NodeType.LAB, limit=100_000)
    counts = Counter(
        (lab.data.get("primary_tag") or "—") for lab in labs
    )
    for tag, n in counts.most_common():
        ws.append([tag, TAG_LABELS_RU.get(tag, ""), n])
