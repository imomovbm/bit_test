"""Ipak Yo'li (Silk Road) taxtasi — YAGONA ma'lumot fayli: kataklar, hududlar, omad kartalari, narxlar va ijara.

Bu yerda faqat raqamlar va identifikatorlar. Ko'rinadigan matnlar (shahar nomlari, karta matnlari) mijozda —
static/js/silkroad/text.js dagi `T` jadvalida shu idlar bo'yicha (tests/test_silkroad_i18n.py har bir id uchun matn borligini
tekshiradi). Qoidalar dvigatelda (app/silkroad_engine.py), umumiy sozlamalar (maosh, kafolat, vaqtlar) — app/config.py da.

YANGI KATAK / HUDUD / KARTA QO'SHISH:
  * shahar:  TILES dagi biror oddiy katak (luck/fact/tax/rest/review) o'rniga `_city(id, region, viloyatlar, (boylam, kenglik),
    narx, ijara, yaxshilash narxi)` qo'ying — kataklar soni va burchaklar o'zgarmaydi — va T.tiles ga nom qo'shing. Kataklar
    SONINI o'zgartirish (28 -> 32 …) taxta geometriyasini ham o'zgartirishni talab qiladi: burchaklar (START/JAIL/REST/GOJAIL)
    bu yerda, `tileRect` va `NTILES` — static/js/silkroad/board.js va rules.js da (hozir har tomonda 6 ta oraliq katak);
  * hudud:   REGIONS ga id qo'shing (rangi — color 0…6; yangi rang kerak bo'lsa static/css/silkroad.css da --sr-r7);
  * karta:   CARDS ga {id, fx, n} qo'shing, T.cards ga matn qo'shing. fx turlari: coins, station, start, back, jail, hint,
    upgrade (dvigatelda _apply_card).
Raqamlarni o'zgartirgach `python3 scripts/silkroad_sim.py` bilan muvozanatni qayta tekshiring.
"""
from __future__ import annotations

# ------------------------------------------------------------------ hududlar (rang guruhlari)
# Bir hududning barcha shaharlariga ega bo'lish — shu shaharlarning asosiy ijarasini ikki baravar qiladi.
REGIONS: dict[str, dict] = {
    "karakalpak": {"color": 0},
    "khorezm": {"color": 1},
    "bukhara": {"color": 2},
    "samarkand": {"color": 3},
    "fergana": {"color": 4},
    "surkhandarya": {"color": 5},
    "tashkent": {"color": 6},
}

# Ijara: asosiy ijara × RENT_MULT[daraja]; daraja 0 — yaxshilanmagan, 1–3 — «karvonsaroy» darajalari.
RENT_MULT = (1, 3, 7, 12)
MAX_LEVEL = len(RENT_MULT) - 1
# Bekatlar: ega bo'lingan bekatlar soniga qarab ijara (1, 2, 3, 4 ta)
STATION_RENT = (20, 40, 80, 160)
MONOPOLY_MULT = 2          # butun hudud bir egada: asosiy ijara × 2


def _city(id: str, region: str, provinces: tuple[str, ...], ll: tuple[float, float], price: int, rent: int, upg: int) -> dict:
    """ll — (boylam, kenglik): xaritadagi nuqta (taxminiy joy)."""
    return {"k": "city", "id": id, "region": region, "prov": provinces, "ll": ll, "price": price, "rent": rent, "upg": upg}


def _station(id: str, provinces: tuple[str, ...], ll: tuple[float, float], price: int) -> dict:
    return {"k": "station", "id": id, "prov": provinces, "ll": ll, "price": price}


# 28 katak, soat strelkasi bo'yicha: 0 — Boshlanish; burchaklar: 0 Boshlanish, 7 Zindon, 14 Choyxona, 21 Zindonga!
TILES: tuple[dict, ...] = (
    {"k": "start"},                                                                                      # 0
    _city("moynoq", "karakalpak", ("qr",), (59.03, 43.77), 50, 15, 40),                                    # 1
    {"k": "luck"},                                                                                      # 2
    _city("nukus", "karakalpak", ("qr",), (59.61, 42.46), 60, 20, 60),                                     # 3
    _station("rabot_malik", ("nw",), (65.2, 40.2), 120),                                                  # 4
    _city("urganch", "khorezm", ("xo",), (60.63, 41.55), 80, 25, 70),                                    # 5
    _city("xiva", "khorezm", ("xo",), (60.36, 41.38), 100, 30, 90),                                       # 6
    {"k": "jail"},                                                                                      # 7
    _city("gijduvon", "bukhara", ("bu",), (64.68, 40.10), 110, 35, 100),                                   # 8
    _city("buxoro", "bukhara", ("bu",), (64.42, 39.77), 130, 40, 120),                                     # 9
    {"k": "review", "n": 60},                                                                           # 10
    _station("axsikent", ("ng",), (71.4, 40.97), 120),                                                    # 11
    _city("shahrisabz", "samarkand", ("qa",), (66.83, 39.06), 140, 45, 130),                               # 12
    _city("samarqand", "samarkand", ("sa",), (66.96, 39.65), 160, 50, 150),                               # 13
    {"k": "rest", "n": 40},                                                                             # 14
    _city("margilon", "fergana", ("fa",), (71.72, 40.47), 180, 55, 160),                                  # 15
    {"k": "luck"},                                                                                      # 16
    _city("qoqon", "fergana", ("fa",), (70.94, 40.53), 190, 60, 170),                                     # 17
    _station("temir_darvoza", ("su",), (67.3, 38.2), 120),                                                # 18
    _city("denov", "surkhandarya", ("su",), (67.90, 38.27), 210, 65, 190),                                # 19
    _city("termiz", "surkhandarya", ("su",), (67.28, 37.22), 220, 70, 200),                               # 20
    {"k": "gojail"},                                                                                    # 21
    {"k": "fact", "n": 30},                                                                             # 22
    _city("chimyon", "tashkent", ("to",), (70.00, 41.55), 260, 80, 240),                                  # 23
    {"k": "luck"},                                                                                      # 24
    _station("zomin", ("ji",), (68.4, 39.95), 120),                                                       # 25
    {"k": "tax", "n": 150},                                                                             # 26
    _city("toshkent", "tashkent", ("tk", "to"), (69.24, 41.30), 320, 100, 300),                            # 27
)

NTILES = len(TILES)
START = 0
JAIL = 7
REST = 14
GOJAIL = 21
STATIONS = tuple(i for i, t in enumerate(TILES) if t["k"] == "station")
CITIES = tuple(i for i, t in enumerate(TILES) if t["k"] == "city")
REGION_TILES: dict[str, tuple[int, ...]] = {r: tuple(i for i in CITIES if TILES[i]["region"] == r) for r in REGIONS}
PROPERTIES = tuple(sorted(STATIONS + CITIES))

# ------------------------------------------------------------------ omad kartalari (16 ta, asl)
# fx: coins (n — ±tanga) | station (eng yaqin bekatga) | start (Boshlanishga: maosh) | back (n katak orqaga) |
#     jail (zindonga) | hint (n ta qo'shimcha 50/50 maslahat) | upgrade (eng qimmat shaharni bepul yaxshilash)
CARDS: tuple[dict, ...] = (
    {"id": "navruz", "fx": "coins", "n": 80},        # Navro'z bayrami — sovg'alar
    {"id": "savdo", "fx": "coins", "n": 60},         # Bozorda yaxshi savdo
    {"id": "meros", "fx": "coins", "n": 100},        # Madaniy meros granti
    {"id": "karvon", "fx": "coins", "n": 50},        # Karvon yuk bilan keldi
    {"id": "mukofot", "fx": "coins", "n": 40},       # Bilimdonlik mukofoti
    {"id": "arxeolog", "fx": "coins", "n": 120},     # Arxeologlar topilma uchun to'ladi
    {"id": "tamir", "fx": "coins", "n": -50},        # Tom ta'mirlash
    {"id": "mehmon", "fx": "coins", "n": -40},       # Mehmonlar dasturxoni
    {"id": "boron", "fx": "coins", "n": -60},        # Qum bo'roni ziyon yetkazdi
    {"id": "yol", "fx": "coins", "n": -30},          # Yo'l solig'i
    {"id": "bekat", "fx": "station"},                # Karvon yo'li: eng yaqin bekatga
    {"id": "boshlanish", "fx": "start"},             # Boshlanishga qaytish
    {"id": "orqaga", "fx": "back", "n": 3},          # Bo'ron orqaga uloqtirdi: 3 katak
    {"id": "qorovul", "fx": "jail"},                 # Qorovul to'xtatdi: zindonga
    {"id": "kutubxona", "fx": "hint", "n": 1},       # Kutubxona: +1 maslahat (50/50)
    {"id": "usta", "fx": "upgrade"},                 # Ustalar yordami: bepul yaxshilash
)


def check_board() -> list[str]:
    """Ma'lumot fayli ichki izchilligi (tests/test_silkroad_engine.py): xatolar ro'yxati (bo'sh — hammasi to'g'ri)."""
    problems: list[str] = []
    n = NTILES
    if n % 4:
        problems.append("kataklar soni 4 ga karrali bo'lishi kerak (kvadrat halqa)")
    corners = {0: "start", n // 4: "jail", n // 2: "rest", 3 * n // 4: "gojail"}
    for pos, kind in corners.items():
        if TILES[pos]["k"] != kind:
            problems.append(f"{pos}-katak {kind} bo'lishi kerak")
    if (START, JAIL, REST, GOJAIL) != tuple(corners):
        problems.append("START/JAIL/REST/GOJAIL burchaklarga mos emas")
    ids = [t["id"] for t in TILES if "id" in t]
    if len(ids) != len(set(ids)):
        problems.append("katak idlari takrorlanmasin")
    for r, tiles in REGION_TILES.items():
        if len(tiles) < 2:
            problems.append(f"{r} hududida kamida 2 shahar bo'lsin")
    if len(CARDS) != len({c["id"] for c in CARDS}):
        problems.append("karta idlari takrorlanmasin")
    for t in TILES:
        if t["k"] == "city" and (t["region"] not in REGIONS or t["price"] <= 0 or t["rent"] <= 0 or t["upg"] <= 0):
            problems.append(f"shahar ma'lumoti noto'g'ri: {t.get('id')}")
        if t["k"] == "station" and t["price"] <= 0:
            problems.append(f"bekat narxi noto'g'ri: {t['id']}")
    if len(STATION_RENT) != len(STATIONS):
        problems.append("STATION_RENT bekatlar soniga teng bo'lsin")
    return problems
