"""Add arXiv sections and paper keywords as topics on the 2026 cs.HC list.

Subjects come from the yearly listing. Author keywords come from the HTML
paper and from a Keywords line in the abstract. Repeated title phrases fill
in where the authors did not write keywords. Translations of the existing
papers are kept.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import sys
import time
from collections import Counter
from html import unescape
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hci_osint.topics import HCI_TAGS, TAG_LABELS_RU

_spec = importlib.util.spec_from_file_location("fetch_arxiv_2026", ROOT / "scripts" / "fetch_arxiv_2026.py")
_fetch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_fetch)
RU_PATH = _fetch.RU_PATH
tag_paper = _fetch.tag_paper
translate_batch = _fetch.translate_batch

DATA = ROOT / "data"
META_PATH = DATA / "arxiv_2026_meta.json"
KW_PATH = DATA / "arxiv_2026_keywords.json"
OUT = ROOT / "docs" / "data" / "arxiv-2026.json"
LIST_URL = "https://arxiv.org/list/cs.HC/2026"
UA = "HCI-OSINT/0.1 (arxiv topics; mailto:hci-osint@local)"

STOP = {
    "a", "an", "the", "and", "or", "of", "for", "to", "in", "on", "with", "via",
    "from", "into", "onto", "over", "under", "across", "through", "without",
    "within", "between", "among", "about", "after", "before", "during", "by",
    "at", "as", "is", "are", "was", "were", "be", "been", "being", "have", "has",
    "had", "not", "but", "can", "may", "its", "our", "their", "this", "that",
    "these", "those", "using", "based", "towards", "toward", "via", "vs",
    "versus", "new", "novel", "study", "studies", "approach", "approaches",
    "method", "methods", "system", "systems", "paper", "analysis", "framework",
    "evaluation", "effect", "effects", "understanding", "exploring", "supporting",
    "case", "cases", "real", "world", "time", "data", "task", "tasks", "user",
    "users", "human", "humans", "computer", "computers", "interaction",
    "design", "model", "models", "multi", "single", "two", "three", "one",
    "first", "second", "general", "specific", "high", "low", "large", "small",
    "more", "less", "other", "such", "how", "what", "when", "where", "who",
    "why", "which", "into", "per", "we", "you", "they", "it", "non", "pre",
}

CATEGORY_RU = {
    "cs.HC": "Взаимодействие человека и компьютера",
    "cs.AI": "Искусственный интеллект",
    "cs.CL": "Компьютерная лингвистика",
    "cs.LG": "Машинное обучение",
    "cs.CV": "Компьютерное зрение",
    "cs.RO": "Робототехника",
    "cs.CY": "Компьютеры и общество",
    "cs.SI": "Социальные сети",
    "cs.GR": "Графика",
    "cs.MM": "Мультимедиа",
    "cs.SD": "Звук",
    "cs.IR": "Информационный поиск",
    "cs.CR": "Криптография и безопасность",
    "cs.SE": "Программная инженерия",
    "cs.DB": "Базы данных",
    "cs.DC": "Распределённые вычисления",
    "cs.MA": "Мультиагентные системы",
    "cs.GT": "Игры и теория игр",
    "cs.NE": "Нейронные сети",
    "cs.ET": "Новые технологии",
    "cs.AR": "Архитектура компьютеров",
    "cs.OS": "Операционные системы",
    "cs.PL": "Языки программирования",
    "cs.LO": "Логика",
    "cs.DS": "Структуры данных",
    "cs.CG": "Вычислительная геометрия",
    "cs.DL": "Цифровые библиотеки",
    "cs.GL": "Общая литература",
    "cs.OH": "Прочее в computer science",
    "eess.AS": "Аудио и речь",
    "eess.IV": "Обработка изображений",
    "eess.SP": "Обработка сигналов",
    "eess.SY": "Системы и управление",
    "stat.ML": "Статистическое обучение",
    "stat.AP": "Прикладная статистика",
    "math.OC": "Оптимизация",
    "q-bio.NC": "Нейроны и познание",
    "physics.ed-ph": "Обучение физике",
    "cs.HC ": "Взаимодействие человека и компьютера",
}


def _clean(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_list(html: str) -> dict[str, list[dict]]:
    found = {}
    for part in re.split(r"<dt>", html)[1:]:
        id_match = re.search(r'href\s*=\s*"/abs/(\d{4}\.\d+)"', part)
        if not id_match:
            continue
        block = re.search(r"list-subjects['\"]>(.*?)</div>", part, re.S)
        subjects = []
        if block:
            for name, code in re.findall(r"([^<>()]{2,90}?)\s*\(([A-Za-z0-9.]+)\)", block.group(1)):
                subjects.append({"code": code, "name": _clean(name).strip(" ;")})
        found[id_match.group(1)] = subjects
    return found


def refresh_subjects(papers: list[dict]) -> None:
    by_id = {paper["id"]: paper for paper in papers}
    skip = 0
    total = None
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as client:
        while total is None or skip < total:
            response = client.get(LIST_URL, params={"skip": skip, "show": 2000})
            response.raise_for_status()
            html = response.text
            if total is None:
                match = re.search(r"Total of (\d+) entries", html)
                total = int(match.group(1)) if match else 0
                print(f"list total {total}", flush=True)
            parsed = parse_list(html)
            filled = 0
            for arxiv_id, subjects in parsed.items():
                paper = by_id.get(arxiv_id)
                if not paper or not subjects:
                    continue
                paper["subjects"] = subjects
                paper["primary"] = subjects[0]["code"]
                filled += 1
            print(f"  skip {skip}: subjects {filled}", flush=True)
            skip += 2000
            if skip < (total or 0):
                time.sleep(3)
    META_PATH.write_text(json.dumps(papers, ensure_ascii=False), encoding="utf-8")
    print("subjects saved", sum(1 for paper in papers if paper.get("subjects")), flush=True)


def keywords_in_abstract(abstract: str) -> list[str]:
    match = re.search(r"\bkey\s*words?\s*[:：]\s*(.+)", abstract or "", re.I)
    if not match:
        return []
    tail = re.split(r"\.(?:\s|$)", match.group(1), maxsplit=1)[0]
    return split_keywords(tail)


def canon(text: str) -> str:
    phrase = unescape(text or "").replace("–", "-").replace("—", "-").replace("−", "-")
    phrase = re.sub(r"\s*-\s*", "-", phrase)
    return re.sub(r"\s+", " ", phrase).strip(" .;,-:\"'")


def split_keywords(text: str) -> list[str]:
    parts = re.split(r"[,;|]", unescape(text or ""))
    found = []
    seen = set()
    for part in parts:
        phrase = canon(part)
        key = phrase.casefold()
        if not phrase or key in seen or key in STOP:
            continue
        if not (2 <= len(phrase) <= 80):
            continue
        if re.fullmatch(r"[\d\W_]+", phrase):
            continue
        seen.add(key)
        found.append(phrase)
    return found


async def html_keywords(client: httpx.AsyncClient, arxiv_id: str) -> list[str]:
    url = f"https://arxiv.org/html/{arxiv_id}"
    try:
        async with client.stream("GET", url) as response:
            if response.status_code != 200:
                return []
            buffer = b""
            async for chunk in response.aiter_bytes():
                buffer += chunk
                if b"</head>" in buffer or len(buffer) > 60000:
                    break
    except httpx.HTTPError:
        return []
    text = buffer.decode("utf-8", "replace")
    match = re.search(r'<meta[^>]*name="keywords"[^>]*content="([^"]*)"', text, re.I)
    if not match:
        match = re.search(r'<meta[^>]*content="([^"]*)"[^>]*name="keywords"', text, re.I)
    if not match:
        return []
    return split_keywords(unescape(match.group(1)))


async def harvest_keywords(papers: list[dict]) -> dict[str, list[str]]:
    done: dict[str, list[str]] = {}
    if KW_PATH.exists():
        done = json.loads(KW_PATH.read_text(encoding="utf-8"))
    pending = [paper for paper in papers if paper["id"] not in done]
    print(f"keywords to fetch {len(pending)}, already {len(done)}", flush=True)
    semaphore = asyncio.Semaphore(8)

    async with httpx.AsyncClient(headers={"User-Agent": UA}, follow_redirects=True, timeout=30) as client:
        async def one(paper: dict) -> tuple[str, list[str]]:
            async with semaphore:
                found = keywords_in_abstract(paper.get("abstract") or "")
                for attempt in range(3):
                    try:
                        found.extend(await html_keywords(client, paper["id"]))
                        break
                    except httpx.HTTPError:
                        await asyncio.sleep(1.5 * (attempt + 1))
                unique = []
                seen = set()
                for phrase in found:
                    key = phrase.casefold()
                    if key in seen:
                        continue
                    seen.add(key)
                    unique.append(phrase)
                return paper["id"], unique

        for start in range(0, len(pending), 80):
            chunk = pending[start : start + 80]
            rows = await asyncio.gather(*(one(paper) for paper in chunk))
            for arxiv_id, phrases in rows:
                done[arxiv_id] = phrases
            KW_PATH.write_text(json.dumps(done, ensure_ascii=False), encoding="utf-8")
            hits = sum(1 for _id, phrases in rows if phrases)
            print(f"  keywords {min(start + 80, len(pending))}/{len(pending)} with words {hits}", flush=True)
    return done


TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?", re.I)


def title_phrases(title: str) -> list[str]:
    tokens = [token.casefold() for token in TOKEN.findall(title or "")]
    tokens = [token for token in tokens if token not in STOP and len(token) > 2]
    phrases = []
    for size in (2, 3):
        for index in range(len(tokens) - size + 1):
            phrases.append(" ".join(tokens[index : index + size]))
    return phrases


def translate_labels(labels: list[str]) -> dict[str, str]:
    mapping = {}
    pending = [label for label in labels if label]
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=60) as client:
        for start in range(0, len(pending), 30):
            chunk = pending[start : start + 30]
            for attempt in range(5):
                try:
                    translated = translate_batch(client, chunk)
                    break
                except (httpx.HTTPError, ValueError, json.JSONDecodeError, TypeError) as exc:
                    wait = min(60, 2 * (attempt + 1))
                    print(f"  label retry ({exc}) in {wait}s", flush=True)
                    time.sleep(wait)
            else:
                translated = chunk
            for source, target in zip(chunk, translated):
                mapping[source] = target or source
            print(f"  labels {min(start + 30, len(pending))}/{len(pending)}", flush=True)
            time.sleep(0.1)
    return mapping


def build(papers: list[dict], keywords: dict[str, list[str]]) -> None:
    translations = json.loads(RU_PATH.read_text(encoding="utf-8")) if RU_PATH.exists() else {}
    keyword_counts: Counter[str] = Counter()
    keyword_display: dict[str, str] = {}
    phrase_counts: Counter[str] = Counter()
    for paper in papers:
        for phrase in keywords.get(paper["id"]) or []:
            phrase = canon(phrase)
            key = phrase.casefold()
            keyword_counts[key] += 1
            keyword_display.setdefault(key, phrase)
        for phrase in title_phrases(paper.get("title") or ""):
            phrase_counts[phrase] += 1
    keyword_topics = {key for key, count in keyword_counts.items() if count >= 4}
    phrase_topics = {phrase for phrase, count in phrase_counts.items() if count >= (6 if phrase.count(" ") >= 2 else 12)}
    chosen = set(keyword_topics)
    for phrase, count in phrase_counts.most_common():
        if phrase in chosen:
            continue
        if phrase not in phrase_topics:
            continue
        chosen.add(phrase)
        if len(chosen) >= 500:
            break
    # Prefer author keywords if the cap dropped some of them.
    for key, _count in keyword_counts.most_common():
        if keyword_counts[key] >= 4:
            chosen.add(key)

    def topic_id(phrase: str) -> str:
        slug = re.sub(r"[^a-z0-9а-яё]+", "-", phrase.casefold()).strip("-")[:70]
        return "kw:" + (slug or "x")

    category_names: dict[str, str] = {}
    category_counts: Counter[str] = Counter()
    category_norm = {
        canon(subject.get("name") or "").casefold()
        for paper in papers
        for subject in (paper.get("subjects") or [])
        if subject.get("name")
    }
    rows = []
    for paper in papers:
        subjects = paper.get("subjects") or []
        for subject in subjects:
            code = subject.get("code") or ""
            if not code:
                continue
            category_counts[code] += 1
            category_names.setdefault(code, subject.get("name") or code)
        author = [canon(phrase) for phrase in (keywords.get(paper["id"]) or [])]
        paper_phrases = []
        seen = set()
        for phrase in author:
            key = phrase.casefold()
            if key in chosen and key not in seen:
                seen.add(key)
                paper_phrases.append(phrase)
        if not author:
            for phrase in title_phrases(paper.get("title") or ""):
                if phrase in chosen and phrase not in seen:
                    seen.add(phrase)
                    paper_phrases.append(phrase)
                if len(paper_phrases) >= 6:
                    break
        paper_phrases = [phrase for phrase in paper_phrases if phrase.casefold() not in category_norm]
        hci = tag_paper(paper.get("title") or "", paper.get("abstract") or "")
        topic_ids = list(hci or ["Other"])
        for subject in subjects:
            code = subject.get("code") or ""
            if code:
                topic_ids.append("ax:" + code)
        for phrase in paper_phrases:
            topic_ids.append(topic_id(phrase.casefold()))
        # dedupe preserving order
        unique_ids = []
        seen_ids = set()
        for item in topic_ids:
            if item in seen_ids:
                continue
            seen_ids.add(item)
            unique_ids.append(item)
        ru = translations.get(paper["id"]) or {}
        rows.append(
            {
                "id": paper["id"],
                "title": paper.get("title") or "",
                "title_ru": ru.get("title_ru") or "",
                "authors": paper.get("authors") or [],
                "published": paper.get("published") or "",
                "abstract": paper.get("abstract") or "",
                "abstract_ru": ru.get("abstract_ru") or "",
                "subjects": subjects,
                "primary": paper.get("primary") or (subjects[0]["code"] if subjects else ""),
                "keywords": paper_phrases[:8],
                "topics": unique_ids,
                "url": f"https://arxiv.org/abs/{paper['id']}",
                "pdf": f"https://arxiv.org/pdf/{paper['id']}",
            }
        )
    rows.sort(key=lambda row: (row["published"], row["id"]), reverse=True)

    counts: Counter[str] = Counter()
    for row in rows:
        counts.update(row["topics"])

    hci_topics = [
        {"id": tag, "label": TAG_LABELS_RU.get(tag, tag), "label_en": tag.replace("_", " "), "n": counts[tag], "kind": "hci"}
        for tag in HCI_TAGS
        if counts[tag]
    ]
    if counts["Other"]:
        hci_topics.append({"id": "Other", "label": "Без узкой темы", "label_en": "Other", "n": counts["Other"], "kind": "hci"})

    arxiv_topics = []
    for code, count in category_counts.most_common():
        name = category_names.get(code) or code
        arxiv_topics.append(
            {
                "id": "ax:" + code,
                "label": CATEGORY_RU.get(code) or name,
                "label_en": name,
                "code": code,
                "n": count,
                "kind": "arxiv",
                "_source": name,
            }
        )

    keyword_topic_rows = []
    for phrase in chosen:
        topic = topic_id(phrase)
        if phrase in category_norm or counts[topic] < 4:
            continue
        display = keyword_display.get(phrase) or phrase
        keyword_topic_rows.append(
            {
                "id": topic,
                "label": display,
                "label_en": display,
                "n": counts[topic],
                "kind": "keyword",
                "_source": display,
            }
        )
    keyword_topic_rows.sort(key=lambda item: item["n"], reverse=True)

    to_translate = []
    for topic in arxiv_topics:
        if topic["id"][3:] not in CATEGORY_RU:
            to_translate.append(topic["_source"])
    for topic in keyword_topic_rows:
        to_translate.append(topic["_source"])
    print(f"translate {len(to_translate)} topic labels", flush=True)
    labels = translate_labels(to_translate) if to_translate else {}
    for topic in arxiv_topics:
        if topic["id"][3:] not in CATEGORY_RU:
            topic["label"] = labels.get(topic["_source"]) or topic["label"]
        del topic["_source"]
    for topic in keyword_topic_rows:
        topic["label"] = labels.get(topic["_source"]) or topic["label"]
        del topic["_source"]

    topics = hci_topics + arxiv_topics + keyword_topic_rows
    payload = {
        "source": LIST_URL,
        "year": 2026,
        "page_size": 100,
        "count": len(rows),
        "topics": topics,
        "papers": rows,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {len(rows)} papers, topics {len(topics)} (hci {len(hci_topics)}, arxiv {len(arxiv_topics)}, keywords {len(keyword_topic_rows)})", flush=True)


def main() -> None:
    papers = json.loads(META_PATH.read_text(encoding="utf-8"))
    if not any(paper.get("subjects") for paper in papers):
        refresh_subjects(papers)
    else:
        print("subjects already present", flush=True)
    keywords = asyncio.run(harvest_keywords(papers))
    build(papers, keywords)


if __name__ == "__main__":
    main()
