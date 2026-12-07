"""Ipak Yo'li (Silk Road) dvigateli — sof va deterministik qoidalar: kirish/chiqish faqat ma'lumot.

    apply_action(state, action, rng) -> (yangi_holat, hodisalar)        # sof: kirish holati o'zgarmaydi
    step(state, action, rng) -> hodisalar                               # shu qoidalar, joyida (simulyatsiya uchun)
    new_game(oyinchilar, savollar, sozlamalar, rng) -> (holat, hodisalar)

Vaqt, tarmoq, ma'lumotlar bazasi yo'q: dvigatel faqat "holat + amal -> yangi holat". Har bir vaqtli bosqichda holatda
``timer = {kind, secs}`` turadi (qancha vaqt berilishi); taymerni qo'yish va tugaganda ``timeout`` yuborish — hub (app/silkroad.py)
ishi. Tasodif — faqat `rng` orqali (ishlab chiqarishda random.SystemRandom, testlarda urug'li random.Random), shuning uchun
o'yinlar urug' bo'yicha qayta o'ynaladi. Holat JSON ga o'tadi (diskka yoziladi, serverni qayta ishga tushirishda tiklanadi).

NAVBAT (qoidalar tartibi):
  question  — faol o'yinchiga savol (qolganlar matnni faqat ko'radi). To'g'ri javob -> roll; xato yoki vaqt tugashi ->
              reveal (to'g'ri javob ko'rsatiladi) -> keyingi navbat. Zindonda: to'g'ri -> ozod va darhol roll.
  roll      — zar FAQAT shu bosqichda tashlanadi (savolga to'g'ri javobdan keyin): ikki marta yoki javobsiz tashlash mumkin emas.
  buy / rent / info / manage — katakni hal qilish (sotib olish, ijara va «ijara savoli», omad/fakt kartasi, yaxshilash).
  reveal    — savol natijasi (to'g'ri javob, tushuntirish; zindondan chiqarishda 3 ta javob) bir necha soniya.
  over      — o'yin tugadi: result (o'rinlar, sof boylik, o'quv hisoboti uchun statistika).

Amallar: o'yinchi (``seat`` — faqat faol o'yinchi): answer{choice} hint roll buy decline pay challenge upgrade{tile} end_turn
continue; tizim (``sys: True`` — faqat hub qo'shadi, mijoz xabaridan olinmaydi): timeout skip_turn leave{seat}.
Noqonuniy amal EngineError beradi va holatni o'zgartirmaydi (tekshiruv o'zgartirishdan oldin).
"""
from __future__ import annotations

import random
from typing import Any

from . import silkroad_data as D

STATE_VERSION = 1
PLAYER_ACTIONS = frozenset({"answer", "hint", "roll", "buy", "decline", "pay", "challenge", "upgrade", "end_turn", "continue"})
SYSTEM_ACTIONS = frozenset({"timeout", "skip_turn", "leave"})
PHASES = ("question", "reveal", "roll", "buy", "rent", "manage", "info", "over")
MAX_OPTIONS = 4          # savol tugmalari: ko'pi bilan 4 ta (ko'p variantli savol: to'g'ri + tasodifiy 3 ta noto'g'ri)
MAX_DEPTH = 2            # karta orqali ko'chish: ketma-ket ko'pi bilan shuncha marta katakni qayta hal qilish
REQUIRED_SETTINGS = (
    "rounds", "max_rounds", "coins", "salary", "streak_step", "streak_cap", "mercy_after", "hints", "jail_fails",
    "jail_release", "jail_fine", "sell_ratio", "afk_leave", "upgrades_per_turn", "q_secs", "decision_secs", "reveal_secs",
    "study_secs", "roll_secs", "manage_secs", "info_secs", "seat_bonus",
)


class EngineError(Exception):
    """Noqonuniy amal. code — qisqa kod (mijozga ham yuboriladi), holat o'zgarmaydi."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class RiggedRng:
    """SINOV UCHUN: zar qiymatlarini oldindan belgilash (dice ro'yxati navbat bilan olinadi); boshqa tasodif — asosiy rng
    dan. Ishlab chiqarishda faqat TD_SILKROAD_TEST_HOOKS=1 bo'lganda (brauzer E2E) ishlatiladi."""

    def __init__(self, base: random.Random):
        self._base = base
        self.dice: list[int] = []

    def randint(self, a: int, b: int) -> int:
        if self.dice and (a, b) == (1, 6):
            return self.dice.pop(0)
        return self._base.randint(a, b)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._base, name)


# ================================================================ yordamchilar
def _copy(x: Any) -> Any:
    """Tez chuqur nusxa (faqat dict/list/oddiy qiymatlar). Savollar banki o'zgarmaydi — nusxalanmaydi."""
    t = type(x)
    if t is dict:
        return {k: _copy(v) for k, v in x.items()}
    if t is list:
        return [_copy(v) for v in x]
    return x


def check_settings(settings: dict) -> None:
    missing = [k for k in REQUIRED_SETTINGS if k not in settings]
    if missing:
        raise EngineError("settings", f"sozlamalar yetishmaydi: {missing}")
    if settings["jail_release"] not in ("study", "fine"):
        raise EngineError("settings", "jail_release: study yoki fine")


def _player(info: dict, st: dict, seat: int) -> dict:
    return {
        "id": info["id"], "nick": info["nick"], "av": info.get("av", 0),
        "coins": st["coins"] + seat * st["seat_bonus"], "pos": D.START, "jail": False, "jfails": 0, "jqs": [],
        "streak": 0, "best": 0, "correct": 0, "wrong": 0, "wrong_row": 0, "hints": st["hints"],
        "missed": [], "fixed": 0, "alive": True, "out": None, "idle": 0,
    }


def new_game(players: list[dict], bank: list[dict], settings: dict, rng: random.Random) -> tuple[dict, list[dict]]:
    """players: [{id, nick, av}], 2–4 ta (o'tirish tartibi tasodifiy aralashtiriladi); bank: [{id, text, options, correct,
    expl?}] — savollar (kamida 1 ta, har birida 2+ variant)."""
    if not 2 <= len(players) <= 4:
        raise EngineError("players", "2–4 o'yinchi kerak")
    if not bank or any(len(q["options"]) < 2 or not 0 <= q["correct"] < len(q["options"]) for q in bank):
        raise EngineError("bank", "savollar noto'g'ri")
    check_settings(settings)
    st = dict(settings)
    seats = list(players)
    rng.shuffle(seats)
    s: dict = {
        "v": STATE_VERSION, "settings": st, "players": [_player(p, st, i) for i, p in enumerate(seats)],
        "turn": 0, "round": 1, "turn_no": 0, "phase": "question", "timer": None, "step": 0,
        "owner": [None] * D.NTILES, "level": [0] * D.NTILES,
        "bank": bank, "queue": [], "qpos": 0, "deck": [], "dpos": 0,
        "q": None, "reveal": None, "ctx": {}, "result": None, "elim": [],
    }
    _reshuffle_queue(s, rng)
    _reshuffle_deck(s, rng)
    ev: list[dict] = [{"e": "start"}]
    _begin_turn(s, rng, ev)
    return s, ev


def apply_action(state: dict, action: dict, rng: random.Random) -> tuple[dict, list[dict]]:
    """Sof: `state` o'zgarmaydi, yangi holat va hodisalar qaytadi. Noqonuniy amal — EngineError."""
    s = {k: (v if k == "bank" else _copy(v)) for k, v in state.items()}
    return s, step(s, action, rng)


def step(s: dict, action: dict, rng: random.Random) -> list[dict]:
    """Amalni joyida qo'llaydi (simulyatsiya: nusxalash yo'q). Tekshiruvlar o'zgartirishdan oldin bajariladi."""
    ev: list[dict] = []
    _dispatch(s, action, rng, ev)
    s["step"] += 1
    return ev


# ================================================================ holat tuzilishi
def _set_phase(s: dict, phase: str, kind: str | None = None, secs: float | None = None) -> None:
    s["phase"] = phase
    s["timer"] = None if kind is None else {"kind": kind, "secs": secs}


def _active(s: dict) -> dict:
    return s["players"][s["turn"]]


def _alive(s: dict) -> list[int]:
    return [i for i, p in enumerate(s["players"]) if p["alive"]]


def _coins(ev: list, seat: int, n: int, why: str) -> None:
    """Hisob-kitob izi: har bir tanga o'zgarishi hodisada (testlar buni holat bilan solishtiradi)."""
    if n:
        ev.append({"e": "coins", "p": seat, "n": n, "why": why})


def _credit(s: dict, seat: int, n: int, why: str, ev: list) -> None:
    s["players"][seat]["coins"] += n
    _coins(ev, seat, n, why)


def net_worth(s: dict, seat: int) -> int:
    """Sof boylik = tanga + mulk narxi + yaxshilashlarga sarflangan summa."""
    total = s["players"][seat]["coins"]
    for i in D.PROPERTIES:
        if s["owner"][i] == seat:
            t = D.TILES[i]
            total += t["price"] + (s["level"][i] * t["upg"] if t["k"] == "city" else 0)
    return total


def rent_of(s: dict, tile: int) -> int:
    """Katak ijarasi (ega — owner): shahar: asosiy × daraja koeffitsiyenti (hudud to'liq bir egada bo'lsa × 2), bekat —
    ega bo'lingan bekatlar soniga qarab."""
    t = D.TILES[tile]
    owner = s["owner"][tile]
    if owner is None:
        return 0
    if t["k"] == "station":
        return D.STATION_RENT[sum(1 for i in D.STATIONS if s["owner"][i] == owner) - 1]
    base = t["rent"]
    if all(s["owner"][i] == owner for i in D.REGION_TILES[t["region"]]):
        base *= D.MONOPOLY_MULT
    return base * D.RENT_MULT[s["level"][tile]]


def upgradable(s: dict, seat: int) -> list[int]:
    """Yaxshilash mumkin bo'lgan shaharlar: o'zimniki, eng yuqori daraja emas, tanga yetadi."""
    p = s["players"][seat]
    return [i for i in D.CITIES if s["owner"][i] == seat and s["level"][i] < D.MAX_LEVEL and p["coins"] >= D.TILES[i]["upg"]]


# ================================================================ savollar va karta
def _reshuffle_queue(s: dict, rng: random.Random) -> None:
    order = list(range(len(s["bank"])))
    rng.shuffle(order)
    if s["queue"] and len(order) > 1 and order[0] == s["queue"][-1]:   # navbat almashganda ketma-ket takror bo'lmasin
        order[0], order[1] = order[1], order[0]
    s["queue"], s["qpos"] = order, 0


def _next_q(s: dict, rng: random.Random) -> int:
    """Keyingi savol: havzadagi hamma savol bir marta berilmaguncha takrorlanmaydi."""
    if s["qpos"] >= len(s["queue"]):
        _reshuffle_queue(s, rng)
    qi = s["queue"][s["qpos"]]
    s["qpos"] += 1
    return qi


def _reshuffle_deck(s: dict, rng: random.Random) -> None:
    deck = [c["id"] for c in D.CARDS]
    rng.shuffle(deck)
    s["deck"], s["dpos"] = deck, 0


def _draw_card(s: dict, rng: random.Random) -> dict:
    if s["dpos"] >= len(s["deck"]):
        _reshuffle_deck(s, rng)
    cid = s["deck"][s["dpos"]]
    s["dpos"] += 1
    return next(c for c in D.CARDS if c["id"] == cid)


def _pick_wrong(rng: random.Random, opts: list, correct: int, gone: list, k: int) -> list[int]:
    pool = [i for i in range(len(opts)) if i != correct and i not in gone]
    return sorted(rng.sample(pool, min(k, len(pool))))


def _ask(s: dict, rng: random.Random, ev: list, purpose: str, qi: int | None = None, **extra: Any) -> None:
    """Faol o'yinchiga savol qo'yadi. Variantlar har safar aralashtiriladi (4 tadan ko'pi qisqartiriladi). Rahm qoidasi:
    ketma-ket `mercy_after` ta xatodan keyingi savolda ikkita noto'g'ri variant olib tashlanadi (50/50)."""
    p = _active(s)
    st = s["settings"]
    if qi is None:
        qi = _next_q(s, rng)
    q = s["bank"][qi]
    idx = list(range(len(q["options"])))
    if len(idx) > MAX_OPTIONS:
        idx = [q["correct"], *rng.sample([i for i in idx if i != q["correct"]], MAX_OPTIONS - 1)]
    rng.shuffle(idx)
    opts = [q["options"][i] for i in idx]
    correct = idx.index(q["correct"])
    mercy = p["wrong_row"] >= st["mercy_after"] and len(opts) > 2
    gone = _pick_wrong(rng, opts, correct, [], 2) if mercy else []
    s["q"] = {"qi": qi, "purpose": purpose, "text": q["text"], "opts": opts, "correct": correct, "gone": gone,
              "mercy": mercy, "hinted": False, **extra}
    s["reveal"] = None
    _set_phase(s, "question", "question", st["q_secs"])
    ev.append({"e": "ask", "p": s["turn"], "purpose": purpose, "mercy": mercy})


def _record(s: dict, p: dict, qi: int, ok: bool) -> None:
    if ok:
        p["correct"] += 1
        p["streak"] += 1
        p["best"] = max(p["best"], p["streak"])
        p["wrong_row"] = 0
        if qi in p["missed"]:           # xato qilingan savolga («Takrorlash» katagi) endi to'g'ri javob berdi
            p["missed"].remove(qi)
            p["fixed"] += 1
    else:
        p["wrong"] += 1
        p["streak"] = 0
        p["wrong_row"] += 1
        if qi not in p["missed"]:
            p["missed"].append(qi)


# ================================================================ navbat
def _begin_turn(s: dict, rng: random.Random, ev: list) -> None:
    p = _active(s)
    s["ctx"] = {"input": False, "depth": 0, "upgrades_left": s["settings"]["upgrades_per_turn"]}
    ev.append({"e": "turn", "p": s["turn"], "r": s["round"]})
    _ask(s, rng, ev, "jail" if p["jail"] else "turn")


def _end_turn(s: dict, rng: random.Random, ev: list) -> None:
    seat = s["turn"]
    p = s["players"][seat]
    s["q"] = None
    if p["alive"]:
        if s["ctx"].get("input"):
            p["idle"] = 0
        else:                                   # navbat davomida hech qanday amal qilmadi (AFK)
            p["idle"] += 1
            if p["idle"] >= s["settings"]["afk_leave"]:
                _eliminate(s, seat, "left", ev)
    if _check_last(s, ev):
        return
    alive = _alive(s)
    nxt = next((i for i in alive if i > seat), alive[0])
    if nxt <= seat:                              # aylanma yopildi: yangi raund
        s["round"] += 1
    st = s["settings"]
    limit = st["rounds"] or st["max_rounds"]
    if s["round"] > limit:
        _finish(s, "rounds" if st["rounds"] else "limit", ev)
        return
    s["turn"] = nxt
    s["turn_no"] += 1
    _begin_turn(s, rng, ev)


def _eliminate(s: dict, seat: int, how: str, ev: list) -> None:
    """O'yinchi o'yindan chiqadi (bankrot yoki tark etdi): mulki bankka qaytadi, tangalari yo'qoladi."""
    p = s["players"][seat]
    p["alive"], p["out"] = False, how
    if p["coins"]:
        _coins(ev, seat, -p["coins"], how)
        p["coins"] = 0
    for i in D.PROPERTIES:
        if s["owner"][i] == seat:
            s["owner"][i], s["level"][i] = None, 0
    s["elim"].append(seat)
    ev.append({"e": "out", "p": seat, "how": how})


def _check_last(s: dict, ev: list) -> bool:
    if len(_alive(s)) <= 1:
        _finish(s, "last", ev)
        return True
    return False


def _ranking(s: dict) -> list[int]:
    """O'rinlar: tirik o'yinchilar sof boylik, to'g'ri javoblar (ko'p), xatolar (kam), tanga, o'tirish tartibi bo'yicha;
    keyin chiqib ketganlar — kechroq chiqqani yuqori."""
    alive = sorted(_alive(s), key=lambda i: (-net_worth(s, i), -s["players"][i]["correct"], s["players"][i]["wrong"],
                                             -s["players"][i]["coins"], i))
    return alive + list(reversed(s["elim"]))


def _finish(s: dict, reason: str, ev: list) -> None:
    ranking = _ranking(s)
    players = []
    for i, p in enumerate(s["players"]):
        asked = p["correct"] + p["wrong"]
        players.append({
            "seat": i, "id": p["id"], "nw": net_worth(s, i) if p["alive"] else 0, "coins": p["coins"],
            "props": sum(1 for t in D.PROPERTIES if s["owner"][t] == i), "correct": p["correct"], "wrong": p["wrong"],
            "best": p["best"], "acc": round(100 * p["correct"] / asked) if asked else 0, "missed": list(p["missed"]),
            "fixed": p["fixed"], "out": p["out"], "place": ranking.index(i) + 1,
        })
    played = s["round"] - 1 if reason in ("rounds", "limit") else s["round"]        # raund chegarasi: oxirgisi to'liq o'ynalgan
    s["result"] = {"reason": reason, "ranking": ranking, "winner": ranking[0], "rounds": played, "players": players}
    s["q"], s["ctx"] = None, {}
    _set_phase(s, "over")
    ev.append({"e": "over", "reason": reason, "winner": ranking[0]})


# ================================================================ to'lov va bankrotlik
def _sell_upgrades(s: dict, seat: int, need: int, ev: list) -> None:
    """Yetmagan summa uchun yaxshilashlar bankka yarim narxda (sell_ratio) qaytariladi — kerak bo'lgancha, eng yuqori
    darajadan boshlab."""
    p = s["players"][seat]
    ratio = s["settings"]["sell_ratio"]
    while p["coins"] < need:
        owned = [i for i in D.CITIES if s["owner"][i] == seat and s["level"][i] > 0]
        if not owned:
            return
        i = min(owned, key=lambda t: (-s["level"][t], t))
        s["level"][i] -= 1
        refund = int(D.TILES[i]["upg"] * ratio)
        p["coins"] += refund
        _coins(ev, seat, refund, "sell")
        ev.append({"e": "sold", "p": seat, "tile": i, "n": refund})


def _pay(s: dict, seat: int, amount: int, to: int | None, why: str, ev: list) -> bool:
    """`amount` to'lash (to — boshqa o'yinchi yoki bank). Yetmasa: yaxshilashlar sotiladi; baribir yetmasa — bankrot
    (qolgan tangalar `to` ga, mulk bankka). True — o'yinchi o'yinda qoldi."""
    if amount <= 0:
        return True
    p = s["players"][seat]
    if p["coins"] < amount:
        _sell_upgrades(s, seat, amount, ev)
    if p["coins"] >= amount:
        p["coins"] -= amount
        _coins(ev, seat, -amount, why)
        if to is not None:
            _credit(s, to, amount, why, ev)
        return True
    paid = p["coins"]
    p["coins"] = 0
    _coins(ev, seat, -paid, why)
    if to is not None:
        _credit(s, to, paid, why, ev)
    _eliminate(s, seat, "bankrupt", ev)
    return False


# ================================================================ katakni hal qilish
def _send_to_jail(s: dict, p: dict, ev: list) -> None:
    p["pos"], p["jail"], p["jfails"], p["jqs"] = D.JAIL, True, 0, []
    ev.append({"e": "jail", "p": s["turn"]})


def _after_land(s: dict, rng: random.Random, ev: list) -> None:
    """Katak hal bo'ldi: o'yinchi tirik va zindonda bo'lmasa — yaxshilash imkoniyati, aks holda navbat tugaydi."""
    p = _active(s)
    if not p["alive"] or p["jail"]:
        _end_turn(s, rng, ev)
    else:
        _to_manage(s, rng, ev)


def _to_manage(s: dict, rng: random.Random, ev: list) -> None:
    if s["ctx"]["upgrades_left"] > 0 and upgradable(s, s["turn"]):
        _set_phase(s, "manage", "manage", s["settings"]["manage_secs"])
    else:
        _end_turn(s, rng, ev)


def _move_forward(s: dict, p: dict, new: int, ev: list) -> None:
    """Karta bilan oldinga yurish: Boshlanishdan o'tish yoki unga tushish — maosh (new <= hozirgi o'rin = aylanib o'tdi)."""
    passed = new <= p["pos"]
    p["pos"] = new
    if passed:
        _credit(s, s["turn"], s["settings"]["salary"], "salary", ev)
        ev.append({"e": "salary", "p": s["turn"], "n": s["settings"]["salary"]})


def _land(s: dict, rng: random.Random, ev: list) -> None:
    seat = s["turn"]
    p = s["players"][seat]
    tile = p["pos"]
    t = D.TILES[tile]
    k = t["k"]
    ev.append({"e": "land", "p": seat, "tile": tile})
    if k in ("city", "station"):
        owner = s["owner"][tile]
        if owner is None:
            if p["coins"] >= t["price"]:
                s["ctx"]["offer"] = {"tile": tile, "price": t["price"]}
                _set_phase(s, "buy", "decision", s["settings"]["decision_secs"])
            else:
                ev.append({"e": "broke", "p": seat, "tile": tile})
                _after_land(s, rng, ev)
        elif owner == seat:
            _after_land(s, rng, ev)
        else:
            amount = rent_of(s, tile)
            s["ctx"]["rent"] = {"tile": tile, "owner": owner, "amount": amount, "half": max(1, amount // 2)}
            _set_phase(s, "rent", "decision", s["settings"]["decision_secs"])
    elif k == "luck":
        _luck(s, rng, ev)
    elif k == "review":
        missed = p["missed"]
        if missed:
            _ask(s, rng, ev, "review", qi=rng.choice(missed), bonus=t["n"])
        else:
            _fact(s, rng, ev, t["n"])
    elif k == "fact":
        _fact(s, rng, ev, t["n"])
    elif k == "tax":
        ev.append({"e": "tax", "p": seat, "n": t["n"]})
        _pay(s, seat, t["n"], None, "tax", ev)
        _after_land(s, rng, ev)
    elif k == "rest":
        _credit(s, seat, t["n"], "rest", ev)
        ev.append({"e": "rest", "p": seat, "n": t["n"]})
        _after_land(s, rng, ev)
    elif k == "gojail":
        _send_to_jail(s, p, ev)
        _end_turn(s, rng, ev)
    else:                                   # start, jail (tashrif): hech narsa
        _after_land(s, rng, ev)


def _fact(s: dict, rng: random.Random, ev: list, bonus: int) -> None:
    """Fakt katagi: qisqa o'quv kartasi (mavzu savoli va to'g'ri javobi) + kichik mukofot. Savol havzadan olinadi."""
    qi = _next_q(s, rng)
    q = s["bank"][qi]
    seat = s["turn"]
    card = {"kind": "fact", "text": q["text"], "ans": q["options"][q["correct"]]}
    if q.get("expl"):
        card["expl"] = q["expl"]
    _credit(s, seat, bonus, "fact", ev)
    s["ctx"]["info"], s["ctx"]["then"] = card, "after_land"
    _set_phase(s, "info", "info", s["settings"]["info_secs"] * 2)
    ev.append({"e": "fact", "p": seat, "n": bonus})


def _luck(s: dict, rng: random.Random, ev: list) -> None:
    seat = s["turn"]
    p = s["players"][seat]
    if s["ctx"]["depth"] >= MAX_DEPTH:         # karta bilan ko'chib kelgan katakda yana karta — hech narsa
        ev.append({"e": "luck_skip", "p": seat})
        _after_land(s, rng, ev)
        return
    card = _draw_card(s, rng)
    fx = card["fx"]
    info = {"kind": "luck", "id": card["id"]}
    then = "after_land"
    if fx == "coins":
        n = card["n"]
        info["n"] = n
        if n > 0:
            _credit(s, seat, n, "card", ev)
        elif not _pay(s, seat, -n, None, "card", ev):
            then = "end_turn"
    elif fx == "station":
        ahead = [i for i in D.STATIONS if i > p["pos"]] or list(D.STATIONS)
        _move_forward(s, p, ahead[0], ev)
        then = "land"
    elif fx == "start":
        _move_forward(s, p, D.START, ev)
        then = "land"
    elif fx == "back":
        p["pos"] = (p["pos"] - card["n"]) % D.NTILES
        then = "land"
    elif fx == "jail":
        _send_to_jail(s, p, ev)
        then = "end_turn"
    elif fx == "hint":
        p["hints"] += card["n"]
        info["n"] = card["n"]
    elif fx == "upgrade":
        mine = [i for i in D.CITIES if s["owner"][i] == seat and s["level"][i] < D.MAX_LEVEL]
        if mine:
            best = max(mine, key=lambda i: (D.TILES[i]["price"], -i))
            s["level"][best] += 1
            info["tile"] = best
            ev.append({"e": "upgraded", "p": seat, "tile": best, "free": True})
        else:
            _credit(s, seat, 40, "card", ev)
            info["n"] = 40
    ev.append({"e": "card", "p": seat, "card": card["id"]})
    if not p["alive"]:                 # karta bilan bankrot bo'ldi: o'lik o'yinchi navbatni ushlab turmaydi (karta hodisada)
        _end_turn(s, rng, ev)
        return
    s["ctx"]["info"], s["ctx"]["then"] = info, then
    _set_phase(s, "info", "info", s["settings"]["info_secs"])


def _after_info(s: dict, rng: random.Random, ev: list) -> None:
    then = s["ctx"].get("then")
    s["ctx"]["info"] = None
    _proceed(s, rng, ev, then or "after_land")


def _proceed(s: dict, rng: random.Random, ev: list, what: str) -> None:
    if what == "end_turn":
        _end_turn(s, rng, ev)
    elif what == "land":
        s["ctx"]["depth"] += 1
        _land(s, rng, ev)
    elif what == "manage":
        _to_manage(s, rng, ev)
    else:
        _after_land(s, rng, ev)


# ================================================================ amallar
def _dispatch(s: dict, action: dict, rng: random.Random, ev: list) -> None:
    t = action.get("type")
    if not isinstance(t, str):
        raise EngineError("bad", "noma'lum amal")
    if s["phase"] == "over":
        raise EngineError("over", "o'yin tugagan")
    if t in SYSTEM_ACTIONS:
        if action.get("sys") is not True:
            raise EngineError("forbidden", "tizim amali")
        _system(s, t, action, rng, ev)
        return
    if t not in PLAYER_ACTIONS:
        raise EngineError("bad", "noma'lum amal")
    if action.get("seat") != s["turn"]:
        raise EngineError("turn", "navbat sizniki emas")
    phase = s["phase"]
    if t == "answer" and phase == "question":
        _answer(s, action, rng, ev)
    elif t == "hint" and phase == "question":
        _hint(s, rng, ev)
    elif t == "roll" and phase == "roll":
        s["ctx"]["input"] = True
        _roll(s, rng, ev)
    elif t in ("buy", "decline") and phase == "buy":
        s["ctx"]["input"] = True
        _buy(s, rng, ev, t == "buy")
    elif t in ("pay", "challenge") and phase == "rent":
        s["ctx"]["input"] = True
        _rent(s, rng, ev, t == "challenge")
    elif t == "upgrade" and phase == "manage":
        s["ctx"]["input"] = True
        _upgrade(s, action, rng, ev)
    elif t == "end_turn" and phase == "manage":
        s["ctx"]["input"] = True
        _end_turn(s, rng, ev)
    elif t == "continue" and phase in ("reveal", "info"):
        s["ctx"]["input"] = True
        _continue(s, rng, ev)
    else:
        raise EngineError("phase", f"{t} amali {phase} bosqichida mumkin emas")


def _system(s: dict, t: str, action: dict, rng: random.Random, ev: list) -> None:
    phase = s["phase"]
    if t == "leave":
        seat = action.get("seat")
        if not isinstance(seat, int) or not 0 <= seat < len(s["players"]) or not s["players"][seat]["alive"]:
            raise EngineError("gone", "o'yinchi o'yinda yo'q")
        _eliminate(s, seat, "left", ev)
        if seat == s["turn"]:
            _end_turn(s, rng, ev)
        else:
            _check_last(s, ev)
        return
    if t == "skip_turn":                      # AFK: navbat boshida (savoldan oldin) o'tkazib yuboriladi
        if phase != "question" or s["q"]["purpose"] not in ("turn", "jail"):
            raise EngineError("phase", "navbatni faqat boshida o'tkazib yuborish mumkin")
        s["qpos"] = max(0, s["qpos"] - 1)     # berilmagan savol havzaga qaytadi
        ev.append({"e": "skip", "p": s["turn"]})
        _end_turn(s, rng, ev)
        return
    # timeout: bosqichning odatiy yakuni
    if phase == "question":
        _resolve_answer(s, None, rng, ev)
    elif phase == "reveal":
        _continue(s, rng, ev)
    elif phase == "roll":
        _roll(s, rng, ev)                     # savolga to'g'ri javob bergan edi: avto-tashlash
    elif phase == "buy":
        _buy(s, rng, ev, False)
    elif phase == "rent":
        _rent(s, rng, ev, False)
    elif phase == "manage":
        _end_turn(s, rng, ev)
    elif phase == "info":
        _continue(s, rng, ev)


def _continue(s: dict, rng: random.Random, ev: list) -> None:
    if s["phase"] == "info":
        _after_info(s, rng, ev)
    else:                                      # reveal
        _proceed(s, rng, ev, s["ctx"].get("next", "end_turn"))


def _answer(s: dict, action: dict, rng: random.Random, ev: list) -> None:
    q = s["q"]
    choice = action.get("choice")
    if isinstance(choice, bool) or not isinstance(choice, int) or not 0 <= choice < len(q["opts"]) or choice in q["gone"]:
        raise EngineError("choice", "variant noto'g'ri")
    s["ctx"]["input"] = True
    _resolve_answer(s, choice, rng, ev)


def _hint(s: dict, rng: random.Random, ev: list) -> None:
    q, p = s["q"], _active(s)
    remaining = len(q["opts"]) - len(q["gone"])
    if p["hints"] <= 0 or remaining <= 2:
        raise EngineError("no_hint", "maslahat mumkin emas")
    q["gone"] = sorted(q["gone"] + _pick_wrong(rng, q["opts"], q["correct"], q["gone"], min(2, remaining - 2)))
    q["hinted"] = True
    p["hints"] -= 1
    s["ctx"]["input"] = True
    ev.append({"e": "hint", "p": s["turn"]})


def _resolve_answer(s: dict, choice: int | None, rng: random.Random, ev: list) -> None:
    """Javob (yoki vaqt tugashi: choice=None) — maqsadga qarab davomi."""
    seat = s["turn"]
    p = s["players"][seat]
    q = s["q"]
    st = s["settings"]
    purpose = q["purpose"]
    ok = choice is not None and choice == q["correct"]
    _record(s, p, q["qi"], ok)
    reveal = {"text": q["text"], "opts": q["opts"], "correct": q["correct"], "picked": choice, "ok": ok,
              "to": choice is None, "purpose": purpose}
    expl = s["bank"][q["qi"]].get("expl")
    if expl:
        reveal["expl"] = expl
    s["reveal"], s["q"] = reveal, None
    ev.append({"e": "answer", "p": seat, "ok": ok, "to": choice is None, "purpose": purpose})
    ctx = s["ctx"]
    if purpose in ("turn", "jail"):
        if ok:
            if purpose == "jail":
                p["jail"], p["jfails"], p["jqs"] = False, 0, []
                ev.append({"e": "freed", "p": seat})
            if p["streak"] >= 2:
                bonus = min(st["streak_cap"], (p["streak"] - 1) * st["streak_step"])
                if bonus:
                    _credit(s, seat, bonus, "streak", ev)
                    ev.append({"e": "streak", "p": seat, "n": p["streak"], "bonus": bonus})
            ctx["can_roll"] = True
            _set_phase(s, "roll", "roll", st["roll_secs"])
            return
        ctx["next"] = "end_turn"
        if purpose == "jail":
            p["jfails"] += 1
            p["jqs"].append(q["qi"])
            if p["jfails"] >= st["jail_fails"]:               # o'quv lahzasi: 3 ta to'g'ri javob ko'rsatiladi, so'ng ozod
                reveal["study"] = [{"text": s["bank"][i]["text"], "ans": s["bank"][i]["options"][s["bank"][i]["correct"]]}
                                   for i in p["jqs"]]
                p["jail"], p["jfails"], p["jqs"] = False, 0, []
                ev.append({"e": "released", "p": seat})
                if st["jail_release"] == "fine" and st["jail_fine"] > 0 and p["coins"] >= st["jail_fine"]:
                    _pay(s, seat, st["jail_fine"], None, "fine", ev)
                _set_phase(s, "reveal", "study", st["study_secs"])
                return
    elif purpose == "rent":
        rent = ctx["rent"]
        due = rent["half"] if ok else rent["amount"]
        if s["owner"][rent["tile"]] != rent["owner"] or not s["players"][rent["owner"]]["alive"]:
            due = 0                                           # ega o'yindan chiqib ketgan: ijara yo'q
        ev.append({"e": "rent", "p": seat, "to": rent["owner"], "tile": rent["tile"], "n": due, "half": ok})
        alive = _pay(s, seat, due, rent["owner"], "rent", ev) if due else True
        if not alive:
            _end_turn(s, rng, ev)
            return
        ctx["next"] = "after_land"
        if ok:
            _after_land(s, rng, ev)
            return
    elif purpose == "upgrade":
        tile = q["tile"]
        cost = D.TILES[tile]["upg"]
        ctx["next"] = "manage"
        if ok and p["coins"] >= cost and s["owner"][tile] == seat and s["level"][tile] < D.MAX_LEVEL:
            p["coins"] -= cost
            _coins(ev, seat, -cost, "upgrade")
            s["level"][tile] += 1
            ev.append({"e": "upgraded", "p": seat, "tile": tile, "free": False})
            _to_manage(s, rng, ev)
            return
    elif purpose == "review":
        ctx["next"] = "after_land"
        if ok:
            _credit(s, seat, q["bonus"], "review", ev)
            ev.append({"e": "review", "p": seat, "n": q["bonus"]})
            _after_land(s, rng, ev)
            return
    _set_phase(s, "reveal", "reveal", st["reveal_secs"])         # xato javobdan keyin to'g'ri javob ko'rsatiladi


def _roll(s: dict, rng: random.Random, ev: list) -> None:
    seat = s["turn"]
    p = s["players"][seat]
    if not s["ctx"].get("can_roll"):
        raise EngineError("roll", "avval savolga to'g'ri javob bering")
    s["ctx"]["can_roll"] = False                  # ikkinchi marta tashlab bo'lmaydi
    d1, d2 = rng.randint(1, 6), rng.randint(1, 6)
    s["ctx"]["dice"] = [d1, d2]
    old = p["pos"]
    new = (old + d1 + d2) % D.NTILES
    ev.append({"e": "roll", "p": seat, "dice": [d1, d2], "from": old, "to": new})
    p["pos"] = new
    if old + d1 + d2 >= D.NTILES:                 # Boshlanishdan o'tdi yoki unga tushdi
        _credit(s, seat, s["settings"]["salary"], "salary", ev)
        ev.append({"e": "salary", "p": seat, "n": s["settings"]["salary"]})
    _land(s, rng, ev)


def _buy(s: dict, rng: random.Random, ev: list, yes: bool) -> None:
    seat = s["turn"]
    p = s["players"][seat]
    offer = s["ctx"].pop("offer")
    if yes and p["coins"] >= offer["price"] and s["owner"][offer["tile"]] is None:
        p["coins"] -= offer["price"]
        _coins(ev, seat, -offer["price"], "buy")
        s["owner"][offer["tile"]] = seat
        ev.append({"e": "bought", "p": seat, "tile": offer["tile"], "n": offer["price"]})
    else:
        ev.append({"e": "declined", "p": seat, "tile": offer["tile"]})
    _after_land(s, rng, ev)


def _rent(s: dict, rng: random.Random, ev: list, challenge: bool) -> None:
    rent = s["ctx"]["rent"]
    seat = s["turn"]
    if s["owner"][rent["tile"]] != rent["owner"] or not s["players"][rent["owner"]]["alive"]:
        ev.append({"e": "rent", "p": seat, "to": rent["owner"], "tile": rent["tile"], "n": 0, "half": False})
        _after_land(s, rng, ev)
        return
    if challenge:
        _ask(s, rng, ev, "rent", tile=rent["tile"])
        return
    ev.append({"e": "rent", "p": seat, "to": rent["owner"], "tile": rent["tile"], "n": rent["amount"], "half": False})
    if _pay(s, seat, rent["amount"], rent["owner"], "rent", ev):
        _after_land(s, rng, ev)
    else:
        _end_turn(s, rng, ev)


def _upgrade(s: dict, action: dict, rng: random.Random, ev: list) -> None:
    tile = action.get("tile")
    if isinstance(tile, bool) or not isinstance(tile, int) or tile not in upgradable(s, s["turn"]) or s["ctx"]["upgrades_left"] <= 0:
        raise EngineError("upgrade", "bu shaharni yaxshilab bo'lmaydi")
    s["ctx"]["upgrades_left"] -= 1
    _ask(s, rng, ev, "upgrade", tile=tile)


# ================================================================ ko'rinish (mijozlarga)
def public_q(s: dict) -> dict | None:
    """Joriy savol — to'g'ri javobsiz."""
    q = s["q"]
    if q is None:
        return None
    out = {"text": q["text"], "opts": q["opts"], "gone": q["gone"], "purpose": q["purpose"], "mercy": q["mercy"],
           "hinted": q["hinted"]}
    if "tile" in q:
        out["tile"] = q["tile"]
    if "bonus" in q:
        out["bonus"] = q["bonus"]
    return out


def view(s: dict, seat: int | None) -> dict:
    """Holatning ommaviy ko'rinishi: to'g'ri javob (savol hal bo'lgunga qadar), savollar navbati, kartalar tartibi va zar
    (tashlanmagan) YO'Q. `seat` — ko'ruvchining o'rni (tomoshabin: None)."""
    ctx = s["ctx"]
    pub_ctx: dict = {}
    for key in ("dice", "offer", "rent", "info", "can_roll", "upgrades_left"):
        if key in ctx and ctx[key] is not None:
            pub_ctx[key] = ctx[key]
    if s["phase"] == "manage":
        pub_ctx["upgradable"] = upgradable(s, s["turn"])
    if s["phase"] in ("reveal",) and "next" in ctx:
        pub_ctx["next"] = ctx["next"]
    v = {
        "round": s["round"], "rounds": s["settings"]["rounds"], "turn": s["turn"], "phase": s["phase"], "step": s["step"],
        "timer": s["timer"],
        "players": [{k: p[k] for k in ("id", "nick", "av", "coins", "pos", "jail", "jfails", "streak", "best", "correct",
                                      "wrong", "hints", "alive", "out")} | {"nw": net_worth(s, i)}
                    for i, p in enumerate(s["players"])],
        "owner": s["owner"], "level": s["level"], "q": public_q(s), "reveal": s["reveal"], "ctx": pub_ctx,
    }
    if seat is not None and 0 <= seat < len(s["players"]):
        v["you"] = seat
    if s["result"]:      # xato qilingan savollar ro'yxati — faqat o'zining (boshqalarniki hub orqali ham yuborilmaydi)
        v["result"] = {**s["result"], "players": [{k: x for k, x in r.items() if k != "missed" or r["seat"] == seat}
                                                  for r in s["result"]["players"]]}
    return v
