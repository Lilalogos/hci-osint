"""Geocode lab cities (Russian labels) with hardcoded coords + Nominatim cache."""

from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

CACHE_PATH = Path(__file__).resolve().parent.parent / "data" / "geocode_cache.json"

# English country names for Nominatim
COUNTRY_EN: dict[str, str] = {
    "США": "USA",
    "Германия": "Germany",
    "Япония": "Japan",
    "Великобритания": "United Kingdom",
    "Канада": "Canada",
    "Республика Корея": "South Korea",
    "Китай": "China",
    "Австралия": "Australia",
    "Швеция": "Sweden",
    "Дания": "Denmark",
    "Швейцария": "Switzerland",
    "Франция": "France",
    "Финляндия": "Finland",
    "Нидерланды": "Netherlands",
    "Италия": "Italy",
    "Испания": "Spain",
    "Австрия": "Austria",
    "Португалия": "Portugal",
    "Индия": "India",
    "Бразилия": "Brazil",
    "Россия": "Russia",
    "Гонконг (Китай)": "Hong Kong",
    "Сингапур": "Singapore",
    "Греция": "Greece",
    "Бельгия": "Belgium",
    "Тайвань": "Taiwan",
    "Польша": "Poland",
    "Норвегия": "Norway",
    "Малайзия": "Malaysia",
    "Израиль": "Israel",
    "Турция": "Turkey",
    "Новая Зеландия": "New Zealand",
    "Ирландия": "Ireland",
    "ЮАР": "South Africa",
    "Чили": "Chile",
    "Чехия": "Czech Republic",
    "Мексика": "Mexico",
    "Индонезия": "Indonesia",
    "Бангладеш": "Bangladesh",
    "Эстония": "Estonia",
    "Эквадор": "Ecuador",
    "Шри-Ланка": "Sri Lanka",
    "Хорватия": "Croatia",
    "Таиланд": "Thailand",
    "Румыния": "Romania",
    "ОАЭ": "United Arab Emirates",
    "Колумбия": "Colombia",
    "Кипр": "Cyprus",
    "Казахстан": "Kazakhstan",
    "Филиппины": "Philippines",
    "Словения": "Slovenia",
    "Словакия": "Slovakia",
    "Саудовская Аравия": "Saudi Arabia",
    "Руанда": "Rwanda",
    "Перу": "Peru",
    "Панама": "Panama",
    "Пакистан": "Pakistan",
    "Нигерия": "Nigeria",
    "Намибия": "Namibia",
    "Люксембург": "Luxembourg",
    "Кувейт": "Kuwait",
    "Катар": "Qatar",
    "Иран": "Iran",
    "Египет": "Egypt",
    "Вьетнам": "Vietnam",
    "Венгрия": "Hungary",
    "Беларусь": "Belarus",
    "Аргентина": "Argentina",
    "Азербайджан": "Azerbaijan",
}

# Rough country centroids — LAST resort only
COUNTRY_COORDS: dict[str, tuple[float, float]] = {
    "США": (39.8, -98.5),
    "Германия": (51.2, 10.4),
    "Япония": (36.2, 138.3),
    "Великобритания": (54.0, -2.5),
    "Канада": (56.1, -106.3),
    "Республика Корея": (36.5, 127.9),
    "Китай": (35.9, 104.2),
    "Австралия": (-25.3, 133.8),
    "Швеция": (62.2, 16.0),
    "Дания": (56.3, 9.5),
    "Швейцария": (46.8, 8.2),
    "Франция": (46.2, 2.2),
    "Финляндия": (64.0, 26.0),
    "Нидерланды": (52.1, 5.3),
    "Италия": (41.9, 12.6),
    "Испания": (40.5, -3.7),
    "Австрия": (47.5, 14.5),
    "Португалия": (39.4, -8.2),
    "Индия": (22.0, 79.0),
    "Бразилия": (-14.2, -51.9),
    "Россия": (55.75, 37.62),  # Moscow, not Siberia!
    "Гонконг (Китай)": (22.3, 114.2),
    "Сингапур": (1.35, 103.8),
    "Греция": (39.1, 21.8),
    "Бельгия": (50.5, 4.5),
    "Тайвань": (23.7, 121.0),
    "Польша": (52.1, 19.4),
    "Норвегия": (60.5, 8.5),
    "Малайзия": (4.2, 101.9),
    "Израиль": (31.5, 34.8),
    "Турция": (39.0, 35.2),
    "Новая Зеландия": (-41.0, 174.0),
    "Ирландия": (53.1, -8.0),
    "ЮАР": (-29.0, 24.0),
    "Чили": (-35.7, -71.5),
    "Чехия": (49.8, 15.5),
    "Мексика": (23.6, -102.5),
    "Индонезия": (-2.5, 118.0),
    "Бангладеш": (23.7, 90.4),
    "Эстония": (58.6, 25.0),
    "ОАЭ": (23.4, 53.8),
    "Казахстан": (48.0, 68.0),
    "Беларусь": (53.7, 27.9),
    "Венгрия": (47.2, 19.5),
    "Люксембург": (49.8, 6.1),
}

# Exact city coords for Russian labels used in HCI_centers_world.xlsx
# key: "city|country" lowercase
CITY_COORDS: dict[str, tuple[float, float]] = {
    # Russia
    "москва|россия": (55.7558, 37.6173),
    "санкт-петербург|россия": (59.9311, 30.3609),
    "екатеринбург|россия": (56.8389, 60.6057),
    # USA
    "сиэтл|сша": (47.6062, -122.3321),
    "кембридж (массачусетс)|сша": (42.3736, -71.1097),
    "кембридж|сша": (42.3736, -71.1097),
    "питтсбург|сша": (40.4406, -79.9959),
    "атланта|сша": (33.7490, -84.3880),
    "блэксберг|сша": (37.2296, -80.4139),
    "чикаго|сша": (41.8781, -87.6298),
    "бостон|сша": (42.3601, -71.0589),
    "эванстон|сша": (42.0451, -87.6877),
    "юниверсити-парк|сша": (40.7934, -77.8600),
    "нью-йорк|сша": (40.7128, -74.0060),
    "боулдер|сша": (40.0150, -105.2705),
    "санта-крус|сша": (36.9741, -122.0308),
    "лос-анджелес|сша": (34.0522, -118.2437),
    "клемсон|сша": (34.6834, -82.8374),
    "стэнфорд|сша": (37.4419, -122.1430),
    "балтимор|сша": (39.2904, -76.6122),
    "сан-диего|сша": (32.7157, -117.1611),
    "филадельфия|сша": (39.9526, -75.1652),
    "шампейн|сша": (40.1164, -88.2434),
    "урбана-шампейн|сша": (40.1106, -88.2073),
    "урбана|сша": (40.1106, -88.2073),
    "сан-франциско|сша": (37.7749, -122.4194),
    "беркли|сша": (37.8715, -122.2730),
    "пало-альто|сша": (37.4419, -122.1430),
    "рединг|сша": (40.3356, -75.9269),
    "итка|сша": (42.4440, -76.5019),
    "итака|сша": (42.4440, -76.5019),
    "энн-арбор|сша": (42.2808, -83.7430),
    "мэдисон|сша": (43.0731, -89.4012),
    "остин|сша": (30.2672, -97.7431),
    "хьюстон|сша": (29.7604, -95.3698),
    "даллас|сша": (32.7767, -96.7970),
    "сиракьюс|сша": (43.0481, -76.1474),
    "провиденс|сша": (41.8240, -71.4128),
    "нью-хейвен|сша": (41.3083, -72.9279),
    "принстон|сша": (40.3573, -74.6672),
    "корнелл|сша": (42.4534, -76.4735),
    "гейтерсберг|сша": (39.1434, -77.2014),
    "редмонд|сша": (47.6740, -122.1215),
    "майами|сша": (25.7617, -80.1918),
    "вашингтон|сша": (38.9072, -77.0369),
    "миннеаполис|сша": (44.9778, -93.2650),
    "портленд|сша": (45.5152, -122.6784),
    "денвер|сша": (39.7392, -104.9903),
    "финикс|сша": (33.4484, -112.0740),
    "солт-лейк-сити|сша": (40.7608, -111.8910),
    "роли|сша": (35.7796, -78.6382),
    "дарэм|сша": (35.9940, -78.8986),
    "чампейн|сша": (40.1164, -88.2434),
    "гаинесвилл|сша": (29.6516, -82.3248),
    "тэймп|сша": (28.1120, -82.4570),
    "тампа|сша": (27.9506, -82.4572),
    "орландо|сша": (28.5383, -81.3792),
    "колледж-парк|сша": (38.9897, -76.9378),
    "колледж-стейшн|сша": (30.6280, -96.3344),
    "амхерст|сша": (42.3732, -72.5199),
    "хантерсвилл|сша": (35.4107, -80.8429),
    "питсбург|сша": (40.4406, -79.9959),
    "уэст-лафайет|сша": (40.4259, -86.9081),
    "уэст-лафейетт|сша": (40.4259, -86.9081),
    "стоуни-брук|сша": (40.9257, -73.1409),
    "ист-лансинг|сша": (42.7369, -84.4839),
    "чапел-хилл|сша": (35.9132, -79.0558),
    "нью-брансуик|сша": (40.4862, -74.4518),
    "ньюарк (делавэр)|сша": (39.6837, -75.7497),
    "купертино|сша": (37.3230, -122.0322),
    "сан-франциско / торонто|сша": (37.7749, -122.4194),
    "окленд / беркли|сша": (37.8044, -122.2712),
    "атенс (огайо)|сша": (39.3292, -82.1013),
    "беркли / ричмонд (калифорния)|сша": (37.8715, -122.2730),
    "старквилл (миссисипи)|сша": (33.4504, -88.8184),
    "оберн (алабама)|сша": (32.6099, -85.4808),
    "йорктаун-хайтс / кембридж|сша": (41.2709, -73.7776),
    "мерсед|сша": (37.3022, -120.4830),
    "форт-коллинс|сша": (40.5853, -105.0844),
    "нотр-дам|сша": (41.7000, -86.2400),
    "нотр-дам (индиана)|сша": (41.7000, -86.2400),
    "санта-моника / сиэтл|сша": (34.0195, -118.4912),
    "уэлсли|сша": (42.2968, -71.2924),
    "беркли|сша": (37.8715, -122.2730),
    "сан-франциско|сша": (37.7749, -122.4194),
    "окленд|сша": (37.8044, -122.2712),
    "санта-моника|сша": (34.0195, -118.4912),
    # Japan
    "токио|япония": (35.6762, 139.6503),
    "номи (исикава)|япония": (36.4500, 136.5500),
    "ибараки (преф. осака)|япония": (34.8164, 135.5685),
    "цукуба|япония": (36.0835, 140.0764),
    "киото|япония": (35.0116, 135.7681),
    "осака|япония": (34.6937, 135.5023),
    "нагоя|япония": (35.1815, 136.9066),
    "йокогама|япония": (35.4437, 139.6380),
    "саппоро|япония": (43.0618, 141.3545),
    "фукуока|япония": (33.5904, 130.4017),
    "сендай|япония": (38.2682, 140.8694),
    # Korea
    "тэджон|республика корея": (36.3504, 127.3845),
    "сеул|республика корея": (37.5665, 126.9780),
    "пусан|республика корея": (35.1796, 129.0756),
    "инчхон|республика корея": (37.4563, 126.7052),
    # Europe
    "копенгаген|дания": (55.6761, 12.5683),
    "лондон|великобритания": (51.5074, -0.1278),
    "стокгольм|швеция": (59.3293, 18.0686),
    "эспоо|финляндия": (60.2055, 24.6559),
    "тампере|финляндия": (61.4978, 23.7610),
    "хельсинки|финляндия": (60.1699, 24.9384),
    "глазго|великобритания": (55.8642, -4.2518),
    "цюрих|швейцария": (47.3769, 8.5417),
    "берлин|германия": (52.5200, 13.4050),
    "мюнхен|германия": (48.1351, 11.5820),
    "гамбург|германия": (53.5511, 9.9937),
    "аachen|германия": (50.7753, 6.0839),
    "аахен|германия": (50.7753, 6.0839),
    "штутгарт|германия": (48.7758, 9.1829),
    "кёльн|германия": (50.9375, 6.9603),
    "париж|франция": (48.8566, 2.3522),
    "амстердам|нидерланды": (52.3676, 4.9041),
    "утрехт|нидерланды": (52.0907, 5.1214),
    "делфт|нидерланды": (52.0116, 4.3571),
    "эйндховен|нидерланды": (51.4416, 5.4697),
    "вена|австрия": (48.2082, 16.3738),
    "рим|италия": (41.9028, 12.4964),
    "милан|италия": (45.4642, 9.1900),
    "мадрид|испания": (40.4168, -3.7038),
    "барселона|испания": (41.3874, 2.1686),
    "лиссабон|португалия": (38.7223, -9.1393),
    "авейру|португалия": (40.6405, -8.6538),
    "осло|норвегия": (59.9139, 10.7522),
    "берген|норвегия": (60.3913, 5.3221),
    "брюссель|бельгия": (50.8503, 4.3517),
    "лёвен|бельгия": (50.8798, 4.7005),
    "гент|бельгия": (51.0543, 3.7174),
    "варшава|польша": (52.2297, 21.0122),
    "краков|польша": (50.0647, 19.9450),
    "прага|чехия": (50.0755, 14.4378),
    "будапешт|венгрия": (47.4979, 19.0402),
    "афины|греция": (37.9838, 23.7275),
    "дублин|ирландия": (53.3498, -6.2603),
    "эдинбург|великобритания": (55.9533, -3.1883),
    "оксфорд|великобритания": (51.7520, -1.2577),
    "кембридж|великобритания": (52.2053, 0.1218),
    "манчестер|великобритания": (53.4808, -2.2426),
    "санкт-галлен|швейцария": (47.4245, 9.3767),
    "санкт-августин|германия": (50.7697, 7.1868),
    "гётеборг|швеция": (57.7089, 11.9746),
    "лунд|швеция": (55.7047, 13.1910),
    "уппсала|швеция": (59.8586, 17.6389),
    "орхус|дания": (56.1629, 10.2039),
    "одденсе|дания": (55.4038, 10.4024),
    # Canada / Australia / etc
    "торонто|канада": (43.6532, -79.3832),
    "калгари|канада": (51.0447, -114.0719),
    "суррей (ванкувер)|канада": (49.1913, -122.8490),
    "ванкувер|канада": (49.2827, -123.1207),
    "монреаль|канада": (45.5017, -73.5673),
    "оттава|канада": (45.4215, -75.6972),
    "уотерлу|канада": (43.4643, -80.5204),
    "мельбурн|австралия": (-37.8136, 144.9631),
    "сидней|австралия": (-33.8688, 151.2093),
    "брисбен|австралия": (-27.4698, 153.0251),
    "канберра|австралия": (-35.2809, 149.1300),
    "окленд|новая зеландия": (-36.8509, 174.7645),
    "веллингтон|новая зеландия": (-41.2865, 174.7762),
    "сингапур|сингапур": (1.3521, 103.8198),
    "гонконг|гонконг (китай)": (22.3193, 114.1694),
    "пекин|китай": (39.9042, 116.4074),
    "шанхай|китай": (31.2304, 121.4737),
    "шаньчжэнь|китай": (22.5431, 114.0579),
    "шэньчжэнь|китай": (22.5431, 114.0579),
    "тайбэй|тайвань": (25.0330, 121.5654),
    "бангалор|индия": (12.9716, 77.5946),
    "мумбаи|индия": (19.0760, 72.8777),
    "дели|индия": (28.7041, 77.1025),
    "тель-авив|израиль": (32.0853, 34.7818),
    "хайфа|израиль": (32.7940, 34.9896),
    "дубай|оаэ": (25.2048, 55.2708),
    "абу-даби|оаэ": (24.4539, 54.3773),
}


def cache_key(city: str, country: str) -> str:
    return f"{(city or '').strip().lower()}|{(country or '').strip().lower()}"


def _primary_country(country: str) -> str:
    """Handle 'Швеция / США' → 'Швеция'."""
    c = (country or "").strip()
    if "/" in c:
        c = c.split("/")[0].strip()
    return c


def _load_cache() -> dict:
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def lookup_hardcoded(city: str, country: str) -> Optional[dict]:
    key = cache_key(city, _primary_country(country))
    if key in CITY_COORDS:
        lat, lon = CITY_COORDS[key]
        return {
            "lat": lat,
            "lon": lon,
            "display_name": f"{city}, {country}",
            "source": "hardcoded",
        }
    # try city without parenthetical note
    base_city = (city or "").split("(")[0].strip()
    if base_city and base_city.lower() != (city or "").lower():
        key2 = cache_key(base_city, _primary_country(country))
        if key2 in CITY_COORDS:
            lat, lon = CITY_COORDS[key2]
            return {
                "lat": lat,
                "lon": lon,
                "display_name": f"{city}, {country}",
                "source": "hardcoded",
            }
    return None


def geocode_nominatim(city: str, country: str, timeout: float = 25.0) -> Optional[dict]:
    ctry = _primary_country(country)
    ctry_en = COUNTRY_EN.get(ctry, ctry)
    # Prefer English country; keep city as-is (RU names often work) + EN country
    q = ", ".join(p for p in [city, ctry_en] if p)
    if not q.strip():
        return None
    params = urllib.parse.urlencode(
        {
            "q": q,
            "format": "json",
            "limit": 1,
            "accept-language": "en,ru",
        }
    )
    url = f"https://nominatim.openstreetmap.org/search?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "HCI-OSINT/0.1 (research; mailto=hci-osint@local.research)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    if not data:
        return None
    item = data[0]
    return {
        "lat": float(item["lat"]),
        "lon": float(item["lon"]),
        "display_name": item.get("display_name") or q,
        "source": "nominatim",
    }


def resolve_coords(
    city: str,
    country: str,
    *,
    allow_network: bool = False,
    cache: Optional[dict] = None,
    refresh_weak: bool = False,
) -> Optional[dict]:
    """Return {lat, lon, source}. Priority: hardcoded → good cache → Nominatim → country."""
    own_cache = cache is None
    if cache is None:
        cache = _load_cache()
    key = cache_key(city, country)

    hard = lookup_hardcoded(city, country)
    if hard:
        cache[key] = hard
        if own_cache:
            _save_cache(cache)
        return hard

    hit = cache.get(key)
    weak = hit and hit.get("source") == "country_centroid"
    if hit and hit.get("lat") is not None and not (refresh_weak and weak):
        if hit.get("source") in ("hardcoded", "nominatim", "manual") or not refresh_weak:
            if not weak or not allow_network:
                return hit

    result = None
    if allow_network and (city or "").strip():
        result = geocode_nominatim(city, country)
        time.sleep(1.05)

    if result is None:
        ctry = _primary_country(country)
        base = COUNTRY_COORDS.get(ctry)
        if base:
            # Small jitter so labs in same country don't fully stack — but keep near capital/centroid
            h = sum(ord(c) for c in (city or ctry or "x"))
            jitter_lat = ((h % 21) - 10) * 0.08
            jitter_lon = ((h % 21) - 10) * 0.12
            result = {
                "lat": base[0] + jitter_lat,
                "lon": base[1] + jitter_lon,
                "display_name": f"{city}, {country}" if city else country,
                "source": "country_centroid",
            }

    if result:
        cache[key] = result
        if own_cache:
            _save_cache(cache)
    return result


def rebuild_cache_hardcoded(labs: list) -> dict:
    """Apply hardcoded city coords to all matching labs; drop weak centroids for those."""
    cache = _load_cache()
    n = 0
    for lab in labs:
        city = (lab.data.get("city") or "").strip()
        country = (lab.data.get("country") or "").strip()
        hard = lookup_hardcoded(city, country)
        if hard:
            cache[cache_key(city, country)] = hard
            n += 1
    _save_cache(cache)
    return {"hardcoded_applied": n, "cache_size": len(cache)}


def warm_cache_for_labs(labs: list, *, network: bool = True, limit: Optional[int] = None) -> dict:
    """Geocode unique city/country pairs. network=True refreshes country_centroid via Nominatim."""
    cache = _load_cache()
    pairs: list[tuple[str, str]] = []
    seen = set()
    for lab in labs:
        city = (lab.data.get("city") or "").strip()
        country = (lab.data.get("country") or "").strip()
        key = cache_key(city, country)
        if key in seen:
            continue
        seen.add(key)
        pairs.append((city, country))
    if limit:
        pairs = pairs[:limit]

    # First pass: hardcoded
    for city, country in pairs:
        hard = lookup_hardcoded(city, country)
        if hard:
            cache[cache_key(city, country)] = hard
    _save_cache(cache)

    done = 0
    for city, country in pairs:
        key = cache_key(city, country)
        hit = cache.get(key)
        if hit and hit.get("source") in ("hardcoded", "nominatim", "manual"):
            continue
        resolve_coords(
            city,
            country,
            allow_network=network,
            cache=cache,
            refresh_weak=True,
        )
        done += 1
        if done % 20 == 0:
            _save_cache(cache)
    _save_cache(cache)
    sources = {}
    for v in cache.values():
        s = v.get("source") or "?"
        sources[s] = sources.get(s, 0) + 1
    return {"pairs": len(pairs), "geocoded_now": done, "cache_size": len(cache), "sources": sources}
