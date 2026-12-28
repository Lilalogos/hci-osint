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

Сайт: https://hci-osint.pages.dev/  
Зеркало на GitHub Pages: https://lilalogos.github.io/hci-osint/  
Источник сейчас: ветка **`journal-hci-papers`**, каталог **`/docs`** (legacy branch deploy). Cloudflare Pages отдаёт ту же сборку; автодеплой из GitHub у проекта выключен, выкладка на `pages.dev` идёт вручную.

```bash
# полный пересбор снимка (осторожно: перезаписывает docs/)
.venv/bin/python -m hci_osint export-pages --out docs

# точечно обновить только UI из hci_osint/web/static → docs/
.venv/bin/python -c "from pathlib import Path; from hci_osint.export.pages import _copy_ui; _copy_ui(Path('docs'))"

# лёгкие индексы / webp-аватары для Pages
python3 scripts/build_pages_lite.py
```

Снимок данных: [Release data-2026-11-23](https://github.com/Lilalogos/hci-osint/releases/tag/data-2026-11-23) (`hci.db.xz`, `flowsint_graph.json`).

Либо прогон с нуля:

```bash
.venv/bin/python -m hci_osint run --limit 50 --enrichers links,openalex,coauthors,dupes,pubs
```

### Локально (статический снимок)

```bash
python3 -m http.server 8766 -d docs
# полный UI:     http://127.0.0.1:8766/
# Lighthouse shell: http://127.0.0.1:8766/shell.html
```

Base path на GitHub Pages — `/hci-osint/`; в `docs/` пути относительные (`static/…`, `data/…`), поэтому локальный сервер из корня `docs/` совпадает по структуре.

### CI: Lighthouse

На push/PR в `journal-hci-papers` (и `main`) workflow **Lighthouse shell** поднимает `docs/` и проверяет `shell.html`:

- Performance ≥ **0.90**
- CLS ≤ **0.1**
- вес страницы ≤ **500 КБ**

Конфиг: `lighthouserc.json`. Локально (нужен Chrome / LHCI):

```bash
python3 -m http.server 8766 -d docs &
npx --yes @lhci/cli@0.14.x autorun --config=lighthouserc.json
```

Опциональный деплой через Actions: `.github/workflows/pages-deploy.yml` (`workflow_dispatch`). Чтобы им пользоваться вместо branch deploy: **Settings → Pages → Source: GitHub Actions**.

### Cloudflare

Чтобы ускорить раздачу по миру и включить Brotli/долгий кэш:

1. В Cloudflare добавьте сайт (или Workers/Pages proxy) с origin `lilalogos.github.io`.
2. DNS: CNAME на `lilalogos.github.io` (proxied, оранжевое облако). Для project pages удобнее Custom Domain в GitHub Pages + тот же CNAME.
3. SSL/TLS: **Full** (GitHub Pages отдаёт HTTPS).
4. Speed → Optimization: **Brotli** on (по умолчанию), Early Hints по желанию.
5. Caching → Cache Rules (пример). Имена файлов в `/data/` содержат хеш содержимого (`name.<8 hex>.json`), кроме `manifest.json`:
   - URI Path contains `/hci-osint/static/vendor/` или `/hci-osint/static/` с `?v=` → Edge TTL **1 year**.
   - URI Path matches `*.[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f].json` под `/hci-osint/data/` → Edge TTL **1 year**. Содержимое по этому имени больше не меняется.
   - `manifest.json` и `index.html` → Edge TTL **2 minutes** или bypass. Страница забирает манифест как `manifest.json?t=<время сборки>`.
6. Без своего домена Cloudflare не встанет перед `*.github.io`. Длинный кэш хешированных `/data/` и `/static/vendor/` включается только на custom domain.
7. Проверка: `curl -sI https://<ваш-домен>/hci-osint/static/app.js?v=hci21 | rg -i 'cf-cache|content-encoding|age'`.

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
