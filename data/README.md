# Local data

Крупные артефакты **не в git** (лимит GitHub — 100 МБ на файл). Скачай релиз:

**https://github.com/Lilalogos/hci-osint/releases/tag/data-2026-11-23**

| Файл в релизе | Назначение |
|---------------|------------|
| `hci.db.xz` (~118 МБ) | сжатый SQLite → распаковать в `hci.db` (~1.7 ГБ) |
| `flowsint_graph.json` (~15 МБ) | экспорт графа для Flowsint |

```bash
cd data
curl -L -o hci.db.xz https://github.com/Lilalogos/hci-osint/releases/download/data-2026-11-23/hci.db.xz
xz -dk hci.db.xz
curl -L -o flowsint_graph.json https://github.com/Lilalogos/hci-osint/releases/download/data-2026-11-23/flowsint_graph.json
```

Логи (`*.log`) в репозиторий не кладём — они служебные и быстро устаревают.
