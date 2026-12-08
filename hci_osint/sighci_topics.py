"""Topic list from Lilalogos/SIGHCI: 33 clusters with Russian and English names.

The names and colors follow scripts/build_data.py and src/topicRu.ts in that
project. Search aliases cover both languages.
"""

from __future__ import annotations

import unicodedata

# id, Russian label, English label, HCI tag, color, extra aliases
_ROWS: tuple[tuple[str, str, str, str, str, tuple[str, ...]], ...] = (
    ("video", "Видеозвонки", "video calls", "Creative_Media", "#6ec4dc", ("видеоконферен", "telepresence", "video communication", "media space")),
    ("socialmedia", "Социальные медиа", "social media", "Social_Computing", "#e07090", ("социальные сети", "online social network", "facebook")),
    ("socialcomputing", "Социальные вычисления", "social computing", "Social_Computing", "#5b88c4", ("социальные вычисления",)),
    ("gaze", "Отслеживание взгляда", "eye tracking", "Input_Sensing", "#8cbe6e", ("айтрекинг", "взгляд", "gaze")),
    ("wearable", "Носимые устройства", "wearable", "Ubicomp_Wearables", "#4a9a8c", ("wearable computing", "носимые")),
    ("datascience", "Наука о данных", "data science", "Cognitive_Engineering", "#e0b84a", ("human-centered data science", "visual analytics", "визуальная аналитика")),
    ("games", "Игры", "games and play", "Games_Play", "#d08070", ("game design", "игровой", "playful")),
    ("hri", "Роботы и автопилот", "human-robot interaction", "HRI_Robotics", "#b890c8", ("роботы", "social robot", "hri", "автопилот")),
    ("children", "Дети и семьи", "children and families", "HCI_Education", "#8fb8d0", ("child-computer", "дети", "parenting")),
    ("sustainability", "Устойчивость", "sustainability", "Ethics_Responsible_AI", "#7aab7a", ("sustainable hci", "экология", "climate")),
    ("haptics", "Осязание и тело", "haptics", "Input_Sensing", "#c9a07a", ("хаптика", "tangible", "embodied interaction")),
    ("speech", "Речь и голос", "speech and voice", "Cognitive_Engineering", "#a0b8c8", ("голос", "voice interface", "conversational agent")),
    ("search", "Поиск", "information retrieval", "Interaction_Design", "#c4b060", ("информационный поиск", "search engine", "sensemaking")),
    ("ubicomp", "Вездесущие вычисления", "ubiquitous computing", "Ubicomp_Wearables", "#5b9e9a", ("ubicomp", "pervasive computing", "вездесущие")),
    ("critical", "Критический дизайн", "critical design", "Ethics_Responsible_AI", "#c0a0c0", ("design fiction", "speculative design", "критический")),
    ("aging", "Старение", "aging", "Accessibility", "#b8c49a", ("older adults", "пожилые", "ageing")),
    ("crowdsourcing", "Коллективный вклад", "crowdsourcing", "CSCW_Collaboration", "#6aabb8", ("краудсорсинг", "human computation", "citizen science")),
    ("mobile", "Мобильное взаимодействие", "mobile HCI", "Interaction_Design", "#7aa8c4", ("mobile computing", "мобильные", "smartphone")),
    ("affective", "Эмоции", "affective computing", "Health_Wellbeing", "#d4a0b8", ("аффективные вычисления", "emotion")),
    ("ethics", "Этика и ИИ", "AI ethics", "Ethics_Responsible_AI", "#c4a090", ("этика", "responsible ai", "fairness")),
    ("accessibility", "Доступность", "accessibility", "Accessibility", "#7eb8a8", ("доступность", "assistive technology", "inclusive design")),
    ("cscw", "Совместная работа", "CSCW", "CSCW_Collaboration", "#6ea8d8", ("совместная работа", "groupware", "online communities", "компьютерно-опосредованная связь")),
    ("ai", "Человек и ИИ", "human-AI", "Design_AI", "#c4a0e8", ("человеко-ориентированный ии", "human-centered ai", "искусственный интеллект", "machine learning")),
    ("privacy", "Конфиденциальность", "privacy", "Privacy_Security", "#d09090", ("приватность", "usable privacy", "security")),
    ("health", "Здоровье", "health", "Health_Wellbeing", "#e0a070", ("здоровье", "wellbeing", "healthcare")),
    ("input", "Ввод и жесты", "input and gesture", "Input_Sensing", "#8fd0c8", ("жесты", "gesture", "text entry", "multitouch")),
    ("xr", "Виртуальная и дополненная реальность", "VR / AR", "XR_VR_AR", "#9b9be8", ("виртуальная реальность", "дополненная реальность", "virtual reality", "augmented reality", "mixed reality")),
    ("vis", "Визуализация", "visualization", "Visualization", "#d4c078", ("визуализация", "information visualization", "data visualization")),
    ("methods", "Методы", "methods", "HCI_Education", "#a8c47a", ("usability", "юзабилити", "design methods", "этнография")),
    ("justice", "HCI для развития и феминизм", "HCI4D", "Ethics_Responsible_AI", "#e090b0", ("ict4d", "феминизм", "decolonizing", "hci4d")),
    ("making", "Изготовление и инструменты", "making", "Creative_Media", "#d4a574", ("fabrication", "diy", "3d print", "прототипирование")),
    ("learning", "Обучение", "learning", "HCI_Education", "#7ec4d4", ("education", "обучение", "classroom")),
    ("foundations", "Основания HCI", "HCI foundations", "Interaction_Design", "#9aa3b0", ("human-computer interaction", "человеко-компьютерное взаимодействие", "hci", "взаимодействие")),
)


def fold(text: str | None) -> str:
    raw = unicodedata.normalize("NFKD", text or "")
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return raw.lower().replace("ё", "е")


def catalog() -> list[dict]:
    items = []
    for cid, ru, en, tag, color, extra in _ROWS:
        aliases = []
        seen = set()
        for phrase in (ru, en, *extra):
            key = fold(phrase)
            if key and key not in seen:
                seen.add(key)
                aliases.append(phrase)
        items.append(
            {
                "id": f"sighci:{cid}",
                "cluster": cid,
                "ru": ru,
                "en": en,
                "tag": tag,
                "color": color,
                "aliases": aliases,
            }
        )
    return items


def match_topics(query: str, topics: list[dict] | None = None) -> list[dict]:
    """Topics whose Russian name, English name, or alias matches the query."""
    topics = topics if topics is not None else catalog()
    folded = fold(query)
    if not folded:
        return topics
    hits = []
    for topic in topics:
        phrases = [topic.get("ru") or "", topic.get("en") or "", *(topic.get("aliases") or [])]
        blob = fold(" ".join(phrases))
        if folded in blob or any(folded in fold(phrase) or (len(folded) >= 4 and fold(phrase).startswith(folded)) for phrase in phrases):
            hits.append(topic)
    return hits
