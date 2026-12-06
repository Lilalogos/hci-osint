# HCI OSINT

Конвейер проверки базы `HCI_centers_world.xlsx` по архитектуре [Flowsint](https://github.com/reconurge/flowsint): сущности, энричеры, граф, лента публикаций. Результат смотрится в браузере (`serve`) и может быть загружен в настоящий Flowsint.

## Быстрый старт

```bash
cd "/Applications/Поиск"
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# готовая база (релиз; hci.db ~1.7 ГБ, в git не влезает)
mkdir -p data && cd data
curl -L -o hci.db.xz https://github.com/Lilalogos/hci-osint/releases/download/data-2026-11-23/hci.db.xz
xz -dk hci.db.xz
cd ..

# веб-интерфейс
.venv/bin/python -m hci_osint serve --open
```

Откроется http://127.0.0.1:8765 — вкладки Граф, Лента, Сайты, Руководители, Дубли, Сводка.

## GitHub Pages

Статический снимок того же интерфейса (без энричеров: они ходят в сеть и пишут в базу).

```bash
.venv/bin/python -m hci_osint export-pages --out docs
```

В репозитории: **Settings → Pages → Build and deployment → Deploy from a branch → `main` / `docs`**.
Сайт: https://lilalogos.github.io/hci-osint/

Локальная проверка снимка: `python3 -m http.server 8766 -d docs` и открыть http://127.0.0.1:8766/

Снимок данных: [Release data-2026-11-23](https://github.com/Lilalogos/hci-osint/releases/tag/data-2026-11-23) (`hci.db.xz`, `flowsint_graph.json`).

Либо прогон с нуля:

```bash
.venv/bin/python -m hci_osint run --limit 50 --enrichers links,openalex,coauthors,dupes,pubs
```

## Команды

| Команда | Назначение |
|---------|------------|
| `load` | Только загрузка xlsx в SQLite |
| `run` | Загрузка + энричеры |
| `serve` | Веб-UI |
| `feed` | Обновить ленту публикаций |
| `xlsx` | Записать обогащённую копию xlsx |
| `export-flowsint` | JSON для импорта в Flowsint |
| `push-flowsint` | Загрузить граф в запущенный Flowsint |

Примеры:

```bash
.venv/bin/python -m hci_osint run --country Австралия --enrichers links,openalex,pubs
.venv/bin/python -m hci_osint run --enrichers pubs --arxiv   # + arXiv (медленно)
.venv/bin/python -m hci_osint xlsx
.venv/bin/python -m hci_osint export-flowsint --out data/flowsint_graph.json --country Австралия
.venv/bin/python -m hci_osint push-flowsint --email you@example.com --password secret --split-by-country
```

## Flowsint

```bash
git clone https://github.com/reconurge/flowsint vendor/flowsint
cd vendor/flowsint && make prod
# затем register на http://localhost:5173 и push-flowsint
```

## Режим OSINT (`--osint`)

Полный разведывательный набор по образцу Flowsint (без академических ограничений):

```bash
.venv/bin/python -m hci_osint run --limit 50 --osint
# или явно:
.venv/bin/python -m hci_osint run --enrichers links,osint
```

Включает:
- `osint_contacts` — email / телефон / соцссылки со страниц лабораторий
- `osint_socials` — проба юзернеймов на GitHub, X, Instagram… (+ `maigret`/`sherlock`, если установлены в PATH)
- `osint_gravatar` — профиль Gravatar по email
- `osint_whois` — WHOIS доменов
- `osint_hudsonrock` — Infostealer OSINT (публичный API Hudson Rock)
- `osint_breaches` — HaveIBeenPwned / Dehashed (нужны ключи `HIBP_API_KEY`, `DEHASHED_API_KEY`)

В веб-UI вкладка **OSINT** и кнопки энричеров на узлах Email / Username / Domain / Individual.

Рекомендуется ключ OpenAlex (иначе общий IP-бюджет и частые 429):

```bash
export OPENALEX_API_KEY=...   # https://openalex.org/settings/api
```
