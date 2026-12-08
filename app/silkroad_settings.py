"""Ipak Yo'li xona sozlamalari: tekshirish (xona egasi lobbida o'zgartiradi) va dvigatel sozlamalariga aylantirish.

Standart qiymatlar va chegaralar — app/config.py (TD_SILKROAD_*). Xona sozlamalari: mavzular, o'yinchilar soni (2–4),
savol vaqti, boshlang'ich tanga, o'yin uzunligi («Avto», raundlar yoki oxirgi o'yinchi qolguncha), zindon qoidalari, ochiq xona.
Qolganlari (maosh, kafolat, qaror vaqtlari…) hamma xonada bir xil — config dan olinadi.
"""
from __future__ import annotations

from . import config

JAIL_RELEASE = ("study", "fine")
MAX_PLAYERS = 4
MIN_PLAYERS = 2
ROUNDS_AUTO = "auto"      # o'yin boshlanganda o'yinchilar soniga qarab: 2 kishi — SILKROAD_ROUNDS_2P, 3–4 — SILKROAD_ROUNDS


class SettingsError(ValueError):
    """Foydalanuvchiga ko'rsatiladigan xato (o'zbekcha matn)."""


def _int(value) -> int | None:
    return None if isinstance(value, bool) or not isinstance(value, int) else value


def room_defaults() -> dict:
    return {
        "topics": [], "players": MAX_PLAYERS, "q_secs": config.SILKROAD_QTIME, "coins": config.SILKROAD_COINS,
        "rounds": ROUNDS_AUTO, "jail_fails": config.SILKROAD_JAIL_FAILS,
        "jail_release": config.SILKROAD_JAIL_RELEASE, "public": True,
    }


def limits() -> dict:
    """Mijozga: sozlash shakli uchun chegaralar va standartlar."""
    return {
        "players": [MIN_PLAYERS, MAX_PLAYERS], "qSecs": [config.SILKROAD_QTIME_MIN, config.SILKROAD_QTIME_MAX],
        "coins": [config.SILKROAD_COINS_MIN, config.SILKROAD_COINS_MAX], "maxRounds": config.SILKROAD_MAX_ROUNDS,
        "topicsMax": config.SILKROAD_TOPICS_MAX, "jailFails": [1, 5], "defaults": room_defaults(),
        "autoRounds": {str(n): auto_rounds(n) for n in range(MIN_PLAYERS, MAX_PLAYERS + 1)},
    }


def clean_room_settings(data: dict, base: dict | None = None) -> dict:
    """`data` dagi maydonlarni tekshirib, `base` (yoki standart) ustiga qo'yadi. Noma'lum maydonlar e'tiborsiz."""
    out = dict(base or room_defaults())
    if "topics" in data:
        topics = data["topics"]
        if (not isinstance(topics, list) or not 1 <= len(topics) <= config.SILKROAD_TOPICS_MAX
                or any(_int(t) is None or t < 1 for t in topics) or len(set(topics)) != len(topics)):
            raise SettingsError(f"1–{config.SILKROAD_TOPICS_MAX} ta mavzu tanlang")
        out["topics"] = list(topics)
    if "players" in data:
        n = _int(data["players"])
        if n is None or not MIN_PLAYERS <= n <= MAX_PLAYERS:
            raise SettingsError(f"O'yinchilar soni {MIN_PLAYERS}–{MAX_PLAYERS} bo'lsin")
        out["players"] = n
    if "q_secs" in data:
        n = _int(data["q_secs"])
        if n is None or not config.SILKROAD_QTIME_MIN <= n <= config.SILKROAD_QTIME_MAX:
            raise SettingsError(f"Savol vaqti {config.SILKROAD_QTIME_MIN}–{config.SILKROAD_QTIME_MAX} soniya bo'lsin")
        out["q_secs"] = n
    if "coins" in data:
        n = _int(data["coins"])
        if n is None or not config.SILKROAD_COINS_MIN <= n <= config.SILKROAD_COINS_MAX:
            raise SettingsError(f"Boshlang'ich tanga {config.SILKROAD_COINS_MIN}–{config.SILKROAD_COINS_MAX} bo'lsin")
        out["coins"] = n
    if "rounds" in data:
        if data["rounds"] == ROUNDS_AUTO:
            out["rounds"] = ROUNDS_AUTO
        else:
            n = _int(data["rounds"])
            if n is None or not 0 <= n <= config.SILKROAD_MAX_ROUNDS:
                raise SettingsError(f"Raundlar soni «auto», 0 (oxirgi o'yinchi qolguncha) yoki 1–{config.SILKROAD_MAX_ROUNDS} bo'lsin")
            out["rounds"] = n
    if "jail_fails" in data:
        n = _int(data["jail_fails"])
        if n is None or not 1 <= n <= 5:
            raise SettingsError("Zindon urinishlari 1–5 bo'lsin")
        out["jail_fails"] = n
    if "jail_release" in data:
        if data["jail_release"] not in JAIL_RELEASE:
            raise SettingsError("Zindon qoidasi noto'g'ri")
        out["jail_release"] = data["jail_release"]
    if "public" in data:
        if not isinstance(data["public"], bool):
            raise SettingsError("Ochiq xona belgisi noto'g'ri")
        out["public"] = data["public"]
    return out


def auto_rounds(players: int) -> int:
    """«Avto» o'yin uzunligi: raundda har o'yinchiga bitta navbat, shuning uchun 2 kishiga ko'proq raund (~20–30 daqiqa)."""
    return config.SILKROAD_ROUNDS_2P if players <= 2 else config.SILKROAD_ROUNDS


def resolve_rounds(rounds: int | str, players: int) -> int:
    """Xona sozlamasidagi raundlar (son yoki «auto») -> dvigatel uchun son, o'yin boshlanganda o'tirgan o'yinchilar soni bilan."""
    return auto_rounds(players) if rounds == ROUNDS_AUTO else int(rounds)


def engine_settings(room: dict, players: int) -> dict:
    """Dvigatel (app/silkroad_engine.py) uchun to'liq sozlamalar: xona sozlamalari + hamma xonada umumiy qiymatlar.

    `players` — o'yin boshlanayotgan paytdagi o'yinchilar soni (xona sig'imi emas): «auto» raundlar shunga qarab tanlanadi.
    """
    return {
        "rounds": resolve_rounds(room["rounds"], players), "max_rounds": config.SILKROAD_MAX_ROUNDS, "coins": room["coins"],
        "salary": config.SILKROAD_SALARY, "streak_step": config.SILKROAD_STREAK_STEP, "streak_cap": config.SILKROAD_STREAK_CAP,
        "mercy_after": config.SILKROAD_MERCY_AFTER, "hints": config.SILKROAD_HINTS, "jail_fails": room["jail_fails"],
        "jail_release": room["jail_release"], "jail_fine": config.SILKROAD_JAIL_FINE, "sell_ratio": config.SILKROAD_SELL_RATIO,
        "afk_leave": config.SILKROAD_AFK_LEAVE, "upgrades_per_turn": config.SILKROAD_UPGRADES_PER_TURN,
        "q_secs": room["q_secs"], "decision_secs": config.SILKROAD_DECISION_SECS, "reveal_secs": config.SILKROAD_REVEAL_SECS,
        "study_secs": config.SILKROAD_STUDY_SECS, "roll_secs": config.SILKROAD_ROLL_SECS,
        "manage_secs": config.SILKROAD_MANAGE_SECS, "info_secs": config.SILKROAD_INFO_SECS,
        "seat_bonus": config.SILKROAD_SEAT_BONUS,
    }
