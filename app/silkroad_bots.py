"""Ipak Yo'li botlari va simulyatsiya: dvigatelni (app/silkroad_engine.py) minglab o'yinda sinash va iqtisodiy
muvozanatni sozlash uchun. Ishlab chiqarish kodi bularni ishlatmaydi (tests/test_silkroad_sim.py, scripts/silkroad_sim.py).

Bot dvigatelning TO'LIQ holatini ko'radi (savolning to'g'ri javobini ham): u faqat `accuracy` ehtimoli bilan to'g'ri javob
beradi — bu inson o'yinchining bilim darajasini modellashtiradi. Strategiyalar faqat iqtisodiy qarorlarda farq qiladi.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from . import silkroad_data as D
from . import silkroad_engine as E
from . import silkroad_settings as S

# strategiya: (sotib olgandan keyin saqlanadigan tanga, nimalarni sotib oladi, yaxshilash uchun zaxira | None — yaxshilamaydi)
STRATEGIES: dict[str, dict] = {
    "tycoon": {"reserve": 0, "buys": "all", "upg_reserve": 0},           # hamma narsani sotib oladi va yaxshilaydi
    "careful": {"reserve": 400, "buys": "all", "upg_reserve": 600},      # zaxira saqlaydi
    "cities": {"reserve": 150, "buys": "cities", "upg_reserve": 150},    # faqat shaharlar
    "collector": {"reserve": 100, "buys": "all", "upg_reserve": None},   # sotib oladi, yaxshilamaydi
    "passive": {"reserve": 0, "buys": "none", "upg_reserve": None},      # hech narsa sotib olmaydi (nazorat)
}

# Inson tezligi modeli (soniya): o'yin davomiyligini daqiqalarda baholash uchun (amal -> o'rtacha vaqt)
TIME_MODEL = {"answer": 12.0, "hint": 3.0, "roll": 5.0, "buy": 6.0, "decline": 4.0, "pay": 3.0, "challenge": 2.0, "upgrade": 4.0,
              "end_turn": 3.0, "continue": 5.0, "timeout": 0.0}
TURN_OVERHEAD = 1.5          # navbat almashganda kamera/ism ko'rsatish


@dataclass
class Bot:
    accuracy: float
    strategy: str = "careful"
    params: dict = field(init=False)

    def __post_init__(self) -> None:
        self.params = STRATEGIES[self.strategy]

    def choose(self, s: dict, rng: random.Random) -> dict:
        seat = s["turn"]
        phase = s["phase"]
        a: dict = {"seat": seat}
        if phase == "question":
            q = s["q"]
            p = s["players"][seat]
            if p["hints"] > 0 and not q["gone"] and len(q["opts"]) > 2 and self.accuracy < 0.7 and rng.random() < 0.5:
                return {**a, "type": "hint"}
            # Bilim modeli: bot javobni `know` ehtimoli bilan biladi, bilmasa qolgan variantlardan tasodifiy tanlaydi — shunda
            # oddiy savolda to'g'ri javob ehtimoli aynan `accuracy`, 50/50 savolda (rahm/maslahat) esa yuqoriroq bo'ladi.
            left = [i for i in range(len(q["opts"])) if i not in q["gone"]]
            n = len(q["opts"])
            know = max(0.0, (self.accuracy - 1 / n) / (1 - 1 / n))
            choice = q["correct"] if rng.random() < know else rng.choice(left)
            return {**a, "type": "answer", "choice": choice}
        if phase == "roll":
            return {**a, "type": "roll"}
        if phase == "buy":
            offer = s["ctx"]["offer"]
            coins = s["players"][seat]["coins"]
            kind = D.TILES[offer["tile"]]["k"]
            wants = self.params["buys"] == "all" or (self.params["buys"] == "cities" and kind == "city")
            return {**a, "type": "buy" if wants and coins - offer["price"] >= self.params["reserve"] else "decline"}
        if phase == "rent":
            return {**a, "type": "challenge"}               # xatosi qimmatga tushmaydi: har doim urinib ko'rish foydali
        if phase == "manage":
            reserve = self.params["upg_reserve"]
            if reserve is not None:
                coins = s["players"][seat]["coins"]
                options = [t for t in E.upgradable(s, seat) if coins - D.TILES[t]["upg"] >= reserve]
                if options:
                    # to'liq hududdagi va eng qimmat shaharni afzal ko'radi
                    tile = max(options, key=lambda t: (all(s["owner"][i] == seat for i in D.REGION_TILES[D.TILES[t]["region"]]),
                                                       D.TILES[t]["price"]))
                    return {**a, "type": "upgrade", "tile": tile}
            return {**a, "type": "end_turn"}
        return {**a, "type": "continue"}


# ================================================================ invariantlar
class InvariantError(AssertionError):
    pass


def check_state(s: dict, ev: list, totals: list[int]) -> None:
    """Har bir amaldan keyin: hisob-kitob izchil, mulk to'g'ri, faza mantiqli. Buzilsa — InvariantError."""
    for e in ev:
        if e["e"] == "coins":
            totals[e["p"]] += e["n"]
    n = len(s["players"])
    for i, p in enumerate(s["players"]):
        if p["coins"] < 0:
            raise InvariantError(f"manfiy tanga: o'yinchi {i}: {p['coins']}")
        if p["coins"] != totals[i]:
            raise InvariantError(f"tanga hisobi mos emas: o'yinchi {i}: holatda {p['coins']}, hodisalarda {totals[i]}")
        if not 0 <= p["pos"] < D.NTILES or (p["jail"] and p["pos"] != D.JAIL):
            raise InvariantError(f"o'yinchi {i} o'rni noto'g'ri: {p['pos']} jail={p['jail']}")
        if not p["alive"] and (p["coins"] or p["out"] is None):
            raise InvariantError(f"chiqib ketgan o'yinchi {i} holati noto'g'ri")
    for t in range(D.NTILES):
        owner, level = s["owner"][t], s["level"][t]
        kind = D.TILES[t]["k"]
        if owner is not None and (kind not in ("city", "station") or not 0 <= owner < n or not s["players"][owner]["alive"]):
            raise InvariantError(f"katak {t} egasi noto'g'ri: {owner}")
        if level and (kind != "city" or owner is None or not 0 < level <= D.MAX_LEVEL):
            raise InvariantError(f"katak {t} darajasi noto'g'ri: {level}")
    if s["phase"] == "over":
        if s["result"] is None or s["q"] is not None:
            raise InvariantError("tugagan o'yinda natija yo'q")
        return
    if (s["phase"] == "question") != (s["q"] is not None):
        raise InvariantError(f"savol va faza mos emas: {s['phase']}")
    if not s["players"][s["turn"]]["alive"]:
        raise InvariantError("navbat tirik bo'lmagan o'yinchida")
    if sum(p["alive"] for p in s["players"]) < 2:
        raise InvariantError("bitta o'yinchi qolgan, lekin o'yin tugamagan")
    if s["phase"] not in E.PHASES:
        raise InvariantError(f"noma'lum faza {s['phase']}")


# ================================================================ o'yin
@dataclass
class Played:
    seed: int
    players: int
    reason: str
    rounds: int
    turns: int
    actions: int
    seconds: float                    # inson tezligi modeli bo'yicha taxminiy davomiylik
    winner: int                       # bot indeksi (o'yinchi id)
    seat_of_winner: int
    places: list[int]                 # bot indeksi bo'yicha o'rin (1 — g'olib)
    bankrupt: int
    final_nw: list[int]               # bot indeksi bo'yicha
    started: int                      # birinchi yurgan bot indeksi


def make_bank(n: int = 60) -> list[dict]:
    return [{"id": i + 1, "text": f"Savol {i}?", "options": [f"A{i}", f"B{i}", f"C{i}", f"D{i}"], "correct": (i * 7) % 4}
            for i in range(n)]


def play_game(seed: int, bots: list[Bot], settings: dict | None = None, bank: list[dict] | None = None, check: bool = True,
              max_actions: int = 6000) -> Played:
    """Bitta o'yinni oxirigacha o'ynaydi (urug' bo'yicha qayta o'ynaladi). Bot indeksi — o'yinchi id."""
    rng = random.Random(seed)
    st = settings or sim_settings(players=len(bots))
    s, ev = E.new_game([{"id": i, "nick": f"bot{i}", "av": i} for i in range(len(bots))], bank or make_bank(), st, rng)
    totals = [p["coins"] for p in s["players"]]       # o'rin (seat) bo'yicha; check_state hodisalardan yig'adi
    actions = 0
    seconds = 0.0
    while s["phase"] != "over":
        if actions >= max_actions:
            raise InvariantError(f"o'yin qotib qoldi (> {max_actions} amal), faza {s['phase']}")
        action = bots[s["players"][s["turn"]]["id"]].choose(s, rng)
        seconds += _human_seconds(s, action)
        ev = E.step(s, action, rng)
        actions += 1
        seconds += TURN_OVERHEAD * sum(1 for e in ev if e["e"] == "turn")
        if check:
            check_state(s, ev, totals)
    res = s["result"]
    by_bot = {p["id"]: p for p in res["players"]}
    n = len(bots)
    return Played(
        seed=seed, players=n, reason=res["reason"], rounds=res["rounds"], turns=s["turn_no"] + 1, actions=actions, seconds=seconds,
        winner=s["players"][res["winner"]]["id"], seat_of_winner=res["winner"],
        places=[by_bot[i]["place"] for i in range(n)], bankrupt=sum(1 for p in s["players"] if p["out"] == "bankrupt"),
        final_nw=[by_bot[i]["nw"] for i in range(n)], started=s["players"][0]["id"])


def _human_seconds(s: dict, action: dict) -> float:
    """Inson tezligi modeli: «continue» — ko'rsatish bosqichining ~80 % i (odam ko'pincha kutib turadi); har navbatga +TURN_OVERHEAD."""
    if action["type"] == "continue" and s["timer"]:
        return 0.8 * s["timer"]["secs"]
    return TIME_MODEL.get(action["type"], 3.0)


def sim_settings(players: int = S.MAX_PLAYERS, **over) -> dict:
    """Dvigatel sozlamalari (config standartlari, «auto» raundlar `players` kishi uchun) + o'zgartirishlar."""
    st = S.engine_settings({**S.room_defaults(), "topics": [1]}, players)
    st.update(over)
    return st
