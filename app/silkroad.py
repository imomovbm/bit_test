"""Ipak Yo'li (Silk Road) xonalari: WebSocket hub, vaqt, ulanish va saqlash. Qoidalar — app/silkroad_engine.py (sof dvigatel).

Xona: kutish (``lobby``) -> o'yin (``playing``) -> tugadi (``ended``). Xonani istalgan foydalanuvchi yaratadi, qolganlar kod,
havola yoki QR bilan qo'shiladi (2–4 o'yinchi, har kim o'z qurilmasida, ro'yxatdan o'tgan hisob bilan). O'rin (seat) —
foydalanuvchi id si: bir foydalanuvchi istalgan qurilmadan shu o'ringa qaytadi, eng yangi ulanish g'olib (eskisi 4001 bilan yopiladi).

Hub sinxron va tashqi dunyo bilan faqat ``conn.send(type, data)``, ``conn.close(reason, code)`` va
``clock.call_later(delay, fn, *args)`` orqali bog'lanadi — soxta soat bilan testlanadi (tests/test_silkroad_hub.py).
Dvigatelda vaqt yo'q: u holatda ``timer = {kind, secs}`` qoldiradi, hub taymer qo'yadi va tugaganda ``timeout`` amalini yuboradi.

WebSocket /ws/silkroad xabarlari — JSON ``{"t": tur, "d": ma'lumot}``, protokol versiyasi PROTOCOL_VERSION:
  mijoz -> server: join {v, code, av?} | watch {v, code} | leave | av {i} | settings {…} | start | kick {id}
                   | act {v, seq, a: amal, choice?, tile?} | rooms:sub | rooms:unsub | sync {c} | ping
  server -> mijoz: s {holat} | e {c: kod, m: matn} | k {r: sabab} | rooms [...] | sync {c, s} | reload {v}
Holat ``s``: v, code, seq (o'yin qadami: har bir qabul qilingan amal bilan +1), rev (kutish xonasi/ulanish o'zgarishlari), status,
host, settings, topics, seats [{id, nick, av, on, away}], you {id, seat, host, spec}, now (server soati, ms), end (bosqich tugashi, ms),
game (dvigatel ko'rinishi: faqat ochiq ma'lumot), ev (oxirgi amal hodisalari), board/qr/joinUrl (faqat birinchi holatda).
To'g'ri javob, savollar navbati, kartalar tartibi va zar (tashlanmaguncha) hech qachon yuborilmaydi.

Amallar ``act`` ichida: seq — mijoz ko'rgan oxirgi qadam. U serverdagi qadamga teng bo'lmasa amal e'tiborsiz qoldiriladi va
mijozga joriy holat qayta yuboriladi (ikki marta bosish va ikki oyna bir amalni ikki marta bajarmaydi). O'rin hamma vaqt
ulanishdan olinadi (mijoz xabaridagi "seat"/"player" maydonlari e'tiborsiz).
"""
from __future__ import annotations

import logging
import random
import re
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from . import config
from . import silkroad_data as D
from . import silkroad_engine as E
from . import silkroad_settings as S
from .observability import ERRORS, METRICS
from .octagon import AVATARS
from .qr import qr_path
from .roles import is_teacher
from .security import RateLimiter

log = logging.getLogger("testduel.silkroad")

PROTOCOL_VERSION = 1            # o'zgarsa, eski ochiq oynalar "sahifani yangilang" xabarini oladi
SNAPSHOT_VERSION = 1
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # 31 belgi: O/0, I/1/L aralashmasin (6 belgi ≈ 887 mln kod)
CODE_LEN = 6
CODE_RE = re.compile(rf"^[{CODE_ALPHABET}]{{{CODE_LEN}}}$")
MIN_QUESTIONS = 8               # xonaga tanlangan mavzularda eng kami (aks holda savollar tez-tez takrorlanadi)
HANDSHAKES = ("join", "watch")  # protokol versiyasi tekshiriladigan xabarlar
CLIENT_TYPES = ("join", "watch", "leave", "av", "settings", "start", "kick", "act", "rooms:sub", "rooms:unsub", "sync", "ping", "dev")
MAX_SOCKETS_PER_USER = 6
SWEEP_EVERY = 60.0
LIST_FLUSH = 1.0                # ochiq xonalar ro'yxati yangilanishi: obunachilarga ko'pi bilan sekundiga bir marta
SKIP_DELAY = 0.4                # AFK o'yinchining navbati shuncha vaqtdan keyin o'tkaziladi (ketma-ket o'tkazishlar bir zumda emas)
ACT_FIELDS = {"answer": ("choice",), "upgrade": ("tile",)}   # amalga ruxsat etilgan qo'shimcha maydonlar (boshqalari tashlanadi)

TEXT = {   # xato kodi -> o'zbekcha matn (mijoz T jadvalidagisini afzal ko'radi)
    "version": "Sayt yangilandi — davom etish uchun sahifani yangilang",
    "code": "Xona topilmadi — kodni tekshiring",
    "full": "Xonada joy qolmadi",
    "started": "Oʻyin allaqachon boshlangan",
    "busy": "Siz boshqa xonadasiz — avval undan chiqing",
    "limit": "Sizda tugallanmagan xonalar juda koʻp",
    "full_server": "Serverda xonalar juda koʻp. Birozdan keyin qayta urinib koʻring",
    "rate": "Juda koʻp urinish — birozdan keyin qayta urinib koʻring",
    "host": "Bu amal faqat xona egasi uchun",
    "phase": "Hozir bu amal mumkin emas",
    "turn": "Navbat sizniki emas",
    "choice": "Variant notoʻgʻri",
    "no_hint": "Maslahat mumkin emas",
    "roll": "Avval savolga toʻgʻri javob bering",
    "upgrade": "Bu shaharni yaxshilab boʻlmaydi",
    "bad": "Notoʻgʻri soʻrov",
    "settings": "Sozlamalar notoʻgʻri",
    "players": "Boshlash uchun kamida 2 oʻyinchi kerak",
    "topics": "Mavzu topilmadi yoki unda savollar yetarli emas",
    "avatar": "Bu avatar band — boshqasini tanlang",
    "forbidden": "Ruxsat yoʻq",
    "gone": "Oʻyinda emassiz",
    "over": "Oʻyin tugagan",
}


class SilkRoadError(Exception):
    def __init__(self, code: str, message: str | None = None, status: int = 400):
        super().__init__(message or TEXT.get(code, code))
        self.code = code
        self.message = message or TEXT.get(code, code)
        self.status = status

    def payload(self) -> dict:
        return {"c": self.code, "m": self.message}


def _cancel(handle) -> None:
    if handle is not None:
        handle.cancel()


def board_payload() -> dict:
    """Taxta tavsifi (o'zgarmas): mijoz birinchi holatda oladi — raqamlar server bilan hech qachon farq qilmaydi."""
    tiles = []
    for i, t in enumerate(D.TILES):
        item: dict[str, Any] = {"k": t["k"]}
        for key in ("id", "region", "prov", "ll", "price", "rent", "upg", "n"):
            if key in t:
                item[key] = list(t[key]) if isinstance(t[key], tuple) else t[key]
        if t["k"] == "city":
            item["group"] = list(D.REGION_TILES[t["region"]])
        tiles.append(item)
    return {"tiles": tiles, "regions": {r: v["color"] for r, v in D.REGIONS.items()}, "rentMult": list(D.RENT_MULT),
            "stationRent": list(D.STATION_RENT), "monopolyMult": D.MONOPOLY_MULT, "maxLevel": D.MAX_LEVEL}


# ================================================================ holatlar
@dataclass
class Seat:
    uid: int
    login: str
    av: int
    conn: Any = None
    away: bool = False             # aloqasi uzilganiga AFK_GRACE o'tdi: navbatlari o'tkaziladi
    left: bool = False             # o'yindan ketgan (o'zi chiqdi yoki dvigatel chiqardi): qayta ulana olmaydi
    grace: Any = None


@dataclass
class Room:
    code: str
    host_id: int
    host_login: str
    settings: dict
    topics: list[str]
    join_base: str
    created_ms: int
    rng: Any
    qr: dict | None = None
    status: str = "lobby"
    seats: list[Seat] = field(default_factory=list)
    spectators: set = field(default_factory=set)
    state: dict | None = None
    bank: list | None = None
    seat_of: dict = field(default_factory=dict)        # uid -> dvigatel o'rni (o'yin boshlangach)
    timer: Any = None
    deadline: float | None = None                       # joriy bosqich tugashi (monoton soat)
    rev: int = 0
    activity: float = 0.0
    started_ms: int | None = None
    ended_at: float | None = None
    report: dict = field(default_factory=dict)          # uid -> {"missed": [...]} (tugagandan keyin)
    remove_timer: Any = None

    @property
    def join_url(self) -> str:
        return f"{self.join_base}/#/silkroad/{self.code}"

    def seat(self, uid: int) -> Seat | None:
        return next((s for s in self.seats if s.uid == uid), None)

    def conns(self) -> list:
        return [s.conn for s in self.seats if s.conn is not None] + list(self.spectators)


class SilkRoadHub:
    def __init__(self, db, clock, rng: random.Random | None = None):
        self.db = db
        self.clock = clock
        self.rooms: dict[str, Room] = {}
        self.conn_info: dict[Any, dict] = {}              # ulanish -> {code, uid, spec, full}
        self.user_room: dict[int, str] = {}               # foydalanuvchi -> faol (kutish/o'yin) xonasi
        self.list_subs: set = set()
        self.sockets: dict[int, int] = {}                 # foydalanuvchi -> ochiq ulanishlar soni
        self.failed = RateLimiter(limit=config.SILKROAD_FAIL_LIMIT, window=config.SILKROAD_FAIL_WINDOW)   # noto'g'ri kodlar (IP)
        self.creates = RateLimiter(limit=config.SILKROAD_CREATE_LIMIT, window=600.0)                   # xona yaratish (foydalanuvchi)
        self.rng = rng or random.SystemRandom()            # zar va savollar tartibi: CSPRNG (urug'siz)
        self.hooks = config.SILKROAD_TEST_HOOKS
        self._epoch0: float | None = None
        self._sweep_timer = None
        self._list_timer = None
        self._board = board_payload()

    # ============================================================== vaqt
    def wall_ms(self, mono: float | None = None) -> int:
        now = self.clock.now()
        if self._epoch0 is None:
            self._epoch0 = time.time() * 1000 - now * 1000
        return round(self._epoch0 + (now if mono is None else mono) * 1000)

    def _later(self, delay: float, fn, *args):
        return self.clock.call_later(delay, self._guarded, fn, args)

    @staticmethod
    def _guarded(fn, args) -> None:
        try:
            fn(*args)
        except Exception:
            ERRORS.report("silkroad_timer", f"Silk Road taymerida xato: {getattr(fn, '__name__', fn)}", exc=True)

    def _touch(self, room: Room) -> None:
        room.activity = self.clock.now()

    # ============================================================== xonalar (REST)
    def _new_code(self) -> str:
        for _ in range(1000):
            code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
            if code not in self.rooms:
                return code
        raise SilkRoadError("full_server", status=503)

    def create_room(self, user: dict, data: dict, join_base: str, public: bool | None = None) -> Room:
        uid = user["id"]
        if self.creates.blocked(str(uid)):
            raise SilkRoadError("rate", status=429)
        if uid in self.user_room:
            raise SilkRoadError("busy", status=409)
        mine = [r for r in self.rooms.values() if r.host_id == uid and r.status != "ended"]
        if len(mine) >= config.SILKROAD_MAX_ROOMS_PER_USER:
            raise SilkRoadError("limit", status=409)
        if len(self.rooms) >= config.SILKROAD_MAX_ROOMS:
            ended = sorted((r for r in self.rooms.values() if r.status == "ended"), key=lambda r: r.ended_at or 0)
            if not ended:
                raise SilkRoadError("full_server", status=503)
            self.close_room(ended[0].code, "expired")
        try:
            settings = S.clean_room_settings(data)
        except S.SettingsError as e:
            raise SilkRoadError("settings", str(e))
        if public is not None:
            settings["public"] = public
        topics = self._check_topics(settings["topics"])
        self.creates.hit(str(uid))
        code = self._new_code()
        room = Room(code=code, host_id=uid, host_login=user["login"], settings=settings, topics=topics,
                    join_base=join_base.rstrip("/"), created_ms=self.wall_ms(), rng=self.rng, activity=self.clock.now())
        room.qr = qr_path(room.join_url)
        room.seats.append(Seat(uid, user["login"], self._free_avatar(room, uid)))
        self.rooms[code] = room
        self.user_room[uid] = code
        self._ensure_sweep()
        self._rooms_changed()
        METRICS.inc("silkroad_rooms_created_total")
        log.info("Silk Road %s yaratildi: %d mavzu, %d o'yinchi, egasi #%s", code, len(topics), settings["players"], uid)
        return room

    def _check_topics(self, ids: list[int]) -> list[str]:
        names = []
        count = 0
        for tid in ids:
            t = self.db.get_topic(tid)
            if not t or not t["active"] or t["question_count"] < 1:
                raise SilkRoadError("topics")
            names.append(t["name"])
            count += t["question_count"]
        if count < MIN_QUESTIONS:
            raise SilkRoadError("topics")
        return names

    def _free_avatar(self, room: Room, uid: int, want: Any = None) -> int:
        taken = {s.av for s in room.seats}
        if isinstance(want, int) and not isinstance(want, bool) and 0 <= want < len(AVATARS) and want not in taken:
            return want
        start = uid % len(AVATARS)
        return next(a for a in ((start + k) % len(AVATARS) for k in range(len(AVATARS))) if a not in taken)

    def room_for(self, code) -> Room | None:
        return self.rooms.get(self.norm_code(code) or "")

    @staticmethod
    def norm_code(value) -> str | None:
        code = re.sub(r"[\s-]+", "", str(value or "")).upper()[:12]
        return code if CODE_RE.fullmatch(code) else None

    def my_room(self, uid: int) -> Room | None:
        return self.rooms.get(self.user_room.get(uid, ""))

    def open_rooms(self, exclude_uid: int | None = None) -> list[dict]:
        out = []
        for r in self.rooms.values():
            if r.status == "lobby" and r.settings["public"] and len(r.seats) < r.settings["players"] and r.seat(exclude_uid or -1) is None:
                out.append({"code": r.code, "host": r.host_login, "topics": r.topics, "players": len(r.seats),
                            "max": r.settings["players"], "qSecs": r.settings["q_secs"], "rounds": r.settings["rounds"],
                            "coins": r.settings["coins"], "created": r.created_ms})
        return sorted(out, key=lambda x: x["created"])

    def quick(self, user: dict, topic_id: int | None, join_base: str) -> Room:
        """Tezkor qo'shilish: mavzuga mos eng eski ochiq xonaga; bo'lmasa — shu mavzu bilan yangi ochiq xona."""
        uid = user["id"]
        if uid in self.user_room:
            raise SilkRoadError("busy", status=409)
        for r in sorted((r for r in self.rooms.values() if r.status == "lobby" and r.settings["public"]), key=lambda r: r.created_ms):
            if len(r.seats) < r.settings["players"] and (topic_id is None or topic_id in r.settings["topics"]):
                self._add_seat(r, user, None)
                return r
        if topic_id is None:
            raise SilkRoadError("topics")
        return self.create_room(user, {"topics": [topic_id]}, join_base, public=True)

    def summary(self, room: Room) -> dict:
        return {"code": room.code, "status": room.status, "host": room.host_login, "topics": room.topics, "players": len(room.seats),
                "max": room.settings["players"], "joinUrl": room.join_url, "settings": room.settings}

    # ============================================================== ulanishlar
    def socket_opened(self, uid: int) -> bool:
        """Bitta foydalanuvchi ko'pi bilan MAX_SOCKETS_PER_USER ta ochiq ulanishga ega (bir nechta oyna/qurilma uchun yetarli)."""
        if self.sockets.get(uid, 0) >= MAX_SOCKETS_PER_USER:
            return False
        self.sockets[uid] = self.sockets.get(uid, 0) + 1
        return True

    def socket_closed(self, uid: int) -> None:
        n = self.sockets.get(uid, 0) - 1
        if n > 0:
            self.sockets[uid] = n
        else:
            self.sockets.pop(uid, None)

    def handle(self, conn, msg_type: str, data: dict, user: dict | None) -> None:
        if msg_type == "ping":
            return
        if msg_type == "sync":
            c = data.get("c")
            if isinstance(c, (int, float)) and not isinstance(c, bool):
                conn.send("sync", {"c": c, "s": self.wall_ms()})
            return
        if not user:
            conn.close("unauthorized", 4401)
            return
        try:
            if msg_type in HANDSHAKES:
                self._handshake(conn, msg_type, data, user)
            elif msg_type == "rooms:sub":
                self.list_subs.add(conn)
                conn.send("rooms", self.open_rooms(user["id"]))
            elif msg_type == "rooms:unsub":
                self.list_subs.discard(conn)
            else:
                info = self.conn_info.get(conn)
                room = self.rooms.get(info["code"]) if info else None
                if not info or not room or info["uid"] != user["id"]:
                    raise SilkRoadError("gone", status=404)
                self._room_message(conn, info, room, msg_type, data, user)
        except SilkRoadError as e:
            conn.send("e", e.payload())
            self._resync(conn)
        except E.EngineError as e:
            conn.send("e", {"c": e.code, "m": TEXT.get(e.code, str(e))})
            self._resync(conn)

    def _handshake(self, conn, msg_type: str, data: dict, user: dict) -> None:
        if data.get("v") != PROTOCOL_VERSION:
            conn.send("reload", {"v": PROTOCOL_VERSION})
            conn.send("e", {"c": "version", "m": TEXT["version"]})
            return
        ip = getattr(conn, "ip", "?")
        if self.failed.blocked(ip):                         # kod taxmin qilish: noto'g'ri urinishlar IP bo'yicha cheklangan
            raise SilkRoadError("rate", status=429)
        code = self.norm_code(data.get("code"))
        room = self.rooms.get(code or "")
        if not room:
            self.failed.hit(ip)
            raise SilkRoadError("code", status=404)
        uid = user["id"]
        seat = room.seat(uid)
        spectate = msg_type == "watch"
        if spectate:
            if not is_teacher(user):
                raise SilkRoadError("forbidden", status=403)
        elif seat is None:
            if room.status != "lobby":
                raise SilkRoadError("started", status=409)
            seat = self._add_seat(room, user, data.get("av"))
        elif seat.left:
            raise SilkRoadError("gone", status=410)
        self._bind(conn, room, user, spectate)

    def _add_seat(self, room: Room, user: dict, want_av: Any) -> Seat:
        uid = user["id"]
        if uid in self.user_room and self.user_room[uid] != room.code:
            raise SilkRoadError("busy", status=409)
        if len(room.seats) >= room.settings["players"]:
            raise SilkRoadError("full", status=409)
        seat = Seat(uid, user["login"], self._free_avatar(room, uid, want_av))
        room.seats.append(seat)
        self.user_room[uid] = room.code
        room.rev += 1
        self._touch(room)
        self._rooms_changed()
        return seat

    def _bind(self, conn, room: Room, user: dict, spectate: bool) -> None:
        uid = user["id"]
        old = self.conn_info.pop(conn, None)
        if old:                                            # shu ulanish boshqa xonaga o'tadi
            self._detach(conn, old)
        if spectate:
            room.spectators.add(conn)
        else:
            seat = room.seat(uid)
            if seat.conn is not None and seat.conn is not conn:     # eng yangi ulanish g'olib
                prev = seat.conn
                self.conn_info.pop(prev, None)
                prev.send("k", {"r": "replaced"})
                prev.close("replaced", 4001)
            seat.conn = conn
            if seat.grace is not None:
                _cancel(seat.grace)
                seat.grace = None
            if seat.away:
                seat.away = False
            room.rev += 1
        self.conn_info[conn] = {"code": room.code, "uid": uid, "spec": spectate, "full": False}
        self._touch(room)
        self._broadcast(room, only=conn)
        self._broadcast(room, skip=conn)                 # boshqalarga: yangi ulangan (onlayn) belgisi

    def disconnect(self, conn) -> None:
        self.list_subs.discard(conn)
        info = self.conn_info.pop(conn, None)
        if info:
            self._detach(conn, info)

    def _detach(self, conn, info: dict) -> None:
        room = self.rooms.get(info["code"])
        if not room:
            return
        if info["spec"]:
            room.spectators.discard(conn)
            return
        seat = room.seat(info["uid"])
        if seat is None or seat.conn is not conn:
            return
        seat.conn = None
        room.rev += 1
        if room.status == "playing" and not seat.left:
            seat.grace = self._later(config.SILKROAD_AFK_GRACE, self._grace_over, room.code, seat.uid)
        self._broadcast(room)

    def _grace_over(self, code: str, uid: int) -> None:
        room = self.rooms.get(code)
        seat = room.seat(uid) if room else None
        if not room or not seat or seat.conn is not None or room.status != "playing":
            return
        seat.grace, seat.away = None, True
        room.rev += 1
        self._broadcast(room)
        self._maybe_skip(room)

    # ============================================================== xona ichidagi xabarlar
    def _room_message(self, conn, info: dict, room: Room, t: str, data: dict, user: dict) -> None:
        if info["spec"]:
            if t == "leave":
                self._detach(conn, info)
                self.conn_info.pop(conn, None)
                return
            raise SilkRoadError("forbidden", status=403)
        uid = user["id"]
        if t == "act":
            self._act(room, uid, data, conn)
        elif t == "leave":
            self._leave(room, uid, conn, info)
        elif t == "av":
            self._set_avatar(room, uid, data.get("i"))
        elif t == "settings":
            self._update_settings(room, uid, data)
        elif t == "start":
            self._start(room, uid)
        elif t == "kick":
            self._kick(room, uid, data.get("id"))
        elif t == "dev" and self.hooks and uid == room.host_id:
            self._dev(room, data)
        else:
            raise SilkRoadError("bad")

    def _only_host(self, room: Room, uid: int) -> None:
        if uid != room.host_id:
            raise SilkRoadError("host", status=403)

    def _set_avatar(self, room: Room, uid: int, i) -> None:
        if room.status != "lobby":
            raise SilkRoadError("phase", status=409)
        if isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < len(AVATARS):
            raise SilkRoadError("bad")
        if any(s.av == i and s.uid != uid for s in room.seats):
            raise SilkRoadError("avatar", status=409)
        room.seat(uid).av = i
        room.rev += 1
        self._touch(room)
        self._broadcast(room)

    def _update_settings(self, room: Room, uid: int, data: dict) -> None:
        self._only_host(room, uid)
        if room.status != "lobby":
            raise SilkRoadError("phase", status=409)
        try:
            new = S.clean_room_settings(data, room.settings)
        except S.SettingsError as e:
            raise SilkRoadError("settings", str(e))
        if new["players"] < len(room.seats):
            raise SilkRoadError("settings", "Xonada o'yinchilar bundan ko'p")
        if "topics" in data and new["topics"] != room.settings["topics"]:
            room.topics = self._check_topics(new["topics"])
        room.settings = new
        room.rev += 1
        self._touch(room)
        self._rooms_changed()
        self._broadcast(room)

    def _kick(self, room: Room, uid: int, target) -> None:
        self._only_host(room, uid)
        if room.status != "lobby":
            raise SilkRoadError("phase", status=409)
        seat = room.seat(target) if isinstance(target, int) and not isinstance(target, bool) else None
        if seat is None or seat.uid == room.host_id:
            raise SilkRoadError("bad")
        self._remove_seat(room, seat, "kicked")

    def _leave(self, room: Room, uid: int, conn, info: dict) -> None:
        seat = room.seat(uid)
        if room.status == "lobby":
            self._remove_seat(room, seat, "left")
        elif room.status == "playing" and seat and not seat.left:
            self._leave_game(room, seat)
        else:                                              # tugagan xona: hisobotni yopish — shunchaki ulanishni uzish
            self._detach(conn, info)
            self.conn_info.pop(conn, None)

    def _remove_seat(self, room: Room, seat: Seat, reason: str) -> None:
        """Kutish xonasidan chiqish yoki chiqarish."""
        room.seats.remove(seat)
        self.user_room.pop(seat.uid, None)
        conn = seat.conn
        seat.conn = None
        if conn is not None:
            self.conn_info.pop(conn, None)
            conn.send("k", {"r": reason})
            conn.close(reason, 4002 if reason == "kicked" else 4000)
        if not room.seats:
            self.close_room(room.code, "empty")
            return
        if seat.uid == room.host_id:                       # ega chiqdi: keyingi o'yinchi ega bo'ladi
            room.host_id, room.host_login = room.seats[0].uid, room.seats[0].login
        room.rev += 1
        self._touch(room)
        self._rooms_changed()
        self._broadcast(room)

    def _leave_game(self, room: Room, seat: Seat) -> None:
        """O'yin davomida chiqish: mulk bankka qaytadi; bitta o'yinchi qolsa — u g'olib. Allaqachon chiqarilgan (bankrot yoki
        AFK) o'yinchi shunchaki xonani tark etadi."""
        idx = room.seat_of[seat.uid]
        conn, seat.conn, seat.left = seat.conn, None, True
        _cancel(seat.grace)
        seat.grace = None
        if self.user_room.get(seat.uid) == room.code:
            self.user_room.pop(seat.uid)
        if room.state["players"][idx]["alive"]:
            self._apply(room, {"type": "leave", "sys": True, "seat": idx})
        else:
            room.rev += 1
            self._broadcast(room)
        if conn is not None:
            self.conn_info.pop(conn, None)
            conn.send("k", {"r": "left"})
            conn.close("left", 4000)

    # ============================================================== o'yin
    def _start(self, room: Room, uid: int) -> None:
        self._only_host(room, uid)
        if room.status != "lobby":
            raise SilkRoadError("started", status=409)
        if len(room.seats) < S.MIN_PLAYERS:
            raise SilkRoadError("players", status=409)
        bank = self.db.silkroad_bank(room.settings["topics"], config.SILKROAD_BANK_MAX, self.rng)
        if len(bank) < MIN_QUESTIONS:
            raise SilkRoadError("topics")
        players = [{"id": s.uid, "nick": s.login, "av": s.av} for s in room.seats]
        state, ev = E.new_game(players, bank, S.engine_settings(room.settings, len(players)), self.rng)
        room.state, room.bank, room.status = state, bank, "playing"
        room.seat_of = {p["id"]: i for i, p in enumerate(state["players"])}
        room.started_ms = self.wall_ms()
        room.rev += 1
        self._touch(room)
        self._rooms_changed()
        METRICS.inc("silkroad_games_started_total")
        self._persist(room, with_bank=True)
        self._after(room, ev)

    def _act(self, room: Room, uid: int, data: dict, conn) -> None:
        if data.get("v") != PROTOCOL_VERSION:
            raise SilkRoadError("version")
        if room.status != "playing" or room.state is None:
            raise SilkRoadError("phase", status=409)
        name = data.get("a")
        if not isinstance(name, str) or name not in E.PLAYER_ACTIONS:      # ro'yxat/lug'at kabi tiplar to'plamda xato bermasin
            raise SilkRoadError("bad")
        seat = room.seat_of.get(uid)
        if seat is None or not room.state["players"][seat]["alive"]:
            raise SilkRoadError("gone", status=410)
        seq = data.get("seq")
        if isinstance(seq, bool) or seq != room.state["step"]:
            self._resync(conn)                             # eskirgan: bir xil amal ikki marta bajarilmaydi, mijoz yangi holatni oladi
            return
        action: dict[str, Any] = {"type": name, "seat": seat}
        for key in ACT_FIELDS.get(name, ()):
            action[key] = data.get(key)
        self._apply(room, action)

    def _apply(self, room: Room, action: dict) -> None:
        state, ev = E.apply_action(room.state, action, room.rng)
        room.state = state
        self._touch(room)
        METRICS.inc("silkroad_actions_total", type=str(action["type"]))
        self._after(room, ev)

    def _after(self, room: Room, ev: list) -> None:
        """Har bir qabul qilingan amaldan keyin: taymer, saqlash, o'yin tugashi, tarqatish."""
        st = room.state
        _cancel(room.timer)
        room.timer, room.deadline = None, None
        if st["phase"] == "over":
            self._finish(room, ev)
            return
        if st["timer"]:
            room.deadline = self.clock.now() + st["timer"]["secs"]
            room.timer = self._later(st["timer"]["secs"], self._on_timer, room.code, st["step"])
        if any(e["e"] == "turn" for e in ev):              # yangi navbat boshi — saqlanadi (qayta ishga tushsa shundan davom)
            self._persist(room)
        self._broadcast(room, ev=ev)
        self._maybe_skip(room)

    def _on_timer(self, code: str, step: int) -> None:
        room = self.rooms.get(code)
        if not room or room.status != "playing" or room.state["step"] != step:
            return                                         # eskirgan taymer
        self._apply(room, {"type": "timeout", "sys": True})

    def _maybe_skip(self, room: Room) -> None:
        """Aloqasi uzilgan (AFK_GRACE o'tgan) o'yinchining navbati boshida savol kutmasdan o'tkaziladi."""
        st = room.state
        if room.status != "playing" or st["phase"] != "question" or st["q"]["purpose"] not in ("turn", "jail"):
            return
        uid = st["players"][st["turn"]]["id"]
        seat = room.seat(uid)
        if seat is not None and (seat.away or seat.left):
            _cancel(room.timer)
            room.deadline = self.clock.now() + SKIP_DELAY
            room.timer = self._later(SKIP_DELAY, self._on_skip, room.code, st["step"])

    def _on_skip(self, code: str, step: int) -> None:
        room = self.rooms.get(code)
        if not room or room.status != "playing" or room.state["step"] != step:
            return
        self._apply(room, {"type": "skip_turn", "sys": True})

    def _dev(self, room: Room, data: dict) -> None:
        """FAQAT SINOV (TD_SILKROAD_TEST_HOOKS=1): keyingi zar qiymatlarini belgilash — brauzer E2E ni deterministik qiladi."""
        dice = data.get("dice")
        if not isinstance(dice, list) or not all(isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 6 for x in dice):
            raise SilkRoadError("bad")
        if not isinstance(room.rng, E.RiggedRng):
            room.rng = E.RiggedRng(room.rng)
        room.rng.dice += dice

    # ============================================================== tugash va hisobot
    def _finish(self, room: Room, ev: list) -> None:
        st = room.state
        res = st["result"]
        room.status, room.ended_at = "ended", self.clock.now()
        for s in room.seats:
            self.user_room.pop(s.uid, None)
            _cancel(s.grace)
            s.grace = None
        bank = room.bank or []
        results = []
        for r in res["players"]:
            p = st["players"][r["seat"]]
            room.report[p["id"]] = {"missed": [self._study_item(bank[qi]) for qi in r["missed"] if qi < len(bank)]}
            results.append({"user_id": p["id"], "place": r["place"], "nw": r["nw"], "correct": r["correct"], "wrong": r["wrong"],
                            "best": r["best"], "missed": [bank[qi]["id"] for qi in r["missed"] if qi < len(bank)],
                            "how": {"bankrupt": "bankrupt", "left": "left"}.get(r["out"])})
        try:
            self.db.silkroad_record(
                code=room.code, host_id=room.host_id, topic_ids=room.settings["topics"], topic_names=room.topics,
                players=len(st["players"]), rounds=res["rounds"], reason=res["reason"],
                started_at=room.started_ms or self.wall_ms(), ended_at=self.wall_ms(), results=results)
        except Exception:
            ERRORS.report("silkroad_record", "O'yin natijasini saqlab bo'lmadi", exc=True)
        try:
            self.db.silkroad_delete(room.code)
        except Exception:
            ERRORS.report("silkroad_record", "Xona suratini o'chirib bo'lmadi", exc=True)
        room.rev += 1
        METRICS.inc("silkroad_games_finished_total", reason=res["reason"])
        self._rooms_changed()
        self._broadcast(room, ev=ev)
        room.remove_timer = self._later(config.SILKROAD_ENDED_KEEP, self._expire_ended, room.code)

    @staticmethod
    def _study_item(q: dict) -> dict:
        item = {"text": q["text"], "ans": q["options"][q["correct"]]}
        if q.get("expl"):
            item["expl"] = q["expl"]
        return item

    def _expire_ended(self, code: str) -> None:
        room = self.rooms.get(code)
        if room and room.status == "ended":
            self.close_room(code, "expired")

    def close_room(self, code: str, reason: str = "closed") -> None:
        room = self.rooms.pop(code, None)
        if not room:
            return
        _cancel(room.timer)
        _cancel(room.remove_timer)
        for s in room.seats:
            _cancel(s.grace)
            if self.user_room.get(s.uid) == code:
                self.user_room.pop(s.uid)
            if s.conn is not None:
                self.conn_info.pop(s.conn, None)
                s.conn.send("k", {"r": reason})
                s.conn.close(reason, 4003)
        for c in list(room.spectators):
            self.conn_info.pop(c, None)
            c.send("k", {"r": reason})
            c.close(reason, 4003)
        room.spectators.clear()
        if room.status != "ended":
            try:
                self.db.silkroad_delete(code)
            except Exception:
                ERRORS.report("silkroad_record", "Xona suratini o'chirib bo'lmadi", exc=True)
        self._rooms_changed()
        log.info("Silk Road %s yopildi (%s)", code, reason)

    # ============================================================== tarqatish
    def _public(self, room: Room, info: dict | None, ev: list | None) -> dict:
        d: dict[str, Any] = {
            "v": PROTOCOL_VERSION, "code": room.code, "rev": room.rev, "status": room.status, "host": room.host_id,
            "settings": room.settings, "topics": room.topics, "now": self.wall_ms(),
            "seats": [{"id": s.uid, "nick": s.login, "av": s.av, "on": s.conn is not None, "away": s.away, "left": s.left}
                      for s in room.seats],
        }
        uid = info["uid"] if info else None
        seat = room.seat_of.get(uid) if uid is not None and not (info and info["spec"]) else None
        d["you"] = {"id": uid, "seat": seat, "host": uid == room.host_id, "spec": bool(info and info["spec"])}
        if room.state is not None:
            d["seq"] = room.state["step"]
            d["game"] = E.view(room.state, seat)
            if room.deadline is not None:
                d["end"] = self.wall_ms(room.deadline)
            if room.status == "ended" and uid in room.report:
                d["report"] = room.report[uid]
        if ev:
            d["ev"] = ev
        return d

    def _send(self, conn, room: Room, ev: list | None = None) -> None:
        info = self.conn_info.get(conn)
        d = self._public(room, info, ev)
        if info is not None and not info["full"]:         # o'zgarmas ma'lumot (taxta, QR) bir marta
            info["full"] = True
            d["board"], d["qr"], d["joinUrl"] = self._board, room.qr, room.join_url
        conn.send("s", d)

    def _broadcast(self, room: Room, ev: list | None = None, only=None, skip=None) -> None:
        for conn in room.conns():
            if (only is None or conn is only) and conn is not skip:
                self._send(conn, room, ev)

    def _resync(self, conn) -> None:
        info = self.conn_info.get(conn)
        room = self.rooms.get(info["code"]) if info else None
        if room:
            self._send(conn, room)

    # ============================================================== ochiq xonalar ro'yxati (lobbi)
    def _rooms_changed(self) -> None:
        if self.list_subs and self._list_timer is None:
            self._list_timer = self._later(LIST_FLUSH, self._flush_list)

    def _flush_list(self) -> None:
        self._list_timer = None
        for conn in list(self.list_subs):
            info = self.conn_info.get(conn)
            conn.send("rooms", self.open_rooms(info["uid"] if info else None))

    # ============================================================== saqlash va tiklash
    def _meta(self, room: Room) -> dict:
        remaining = None if room.deadline is None else max(0.0, room.deadline - self.clock.now())
        return {"v": SNAPSHOT_VERSION, "host": room.host_login, "settings": room.settings, "topics": room.topics,
                "join_base": room.join_base, "created": room.created_ms, "started": room.started_ms,
                "seats": [{"uid": s.uid, "login": s.login, "av": s.av, "left": s.left} for s in room.seats],
                "remaining": remaining}

    def _persist(self, room: Room, with_bank: bool = False) -> None:
        """Xona surati: har bir navbat boshida (qayta ishga tushsa o'yin shu navbatdan davom etadi) va to'xtashda."""
        if room.status == "ended":
            return
        state = None if room.state is None else {k: v for k, v in room.state.items() if k != "bank"}
        try:
            self.db.silkroad_save(room.code, room.status, room.host_id, self._meta(room), state, room.bank if with_bank else None)
        except Exception:
            ERRORS.report("silkroad_persist", "Xona suratini yozib bo'lmadi", exc=True)

    def shutdown(self, code: int = 1012) -> int:
        """Server to'xtamoqda: hamma faol xona aniq holatda saqlanadi, ulanishlar 1012 bilan yopiladi (mijozlar qayta ulanadi)."""
        saved = 0
        for room in list(self.rooms.values()):
            _cancel(room.timer)
            room.timer = None
            if room.status in ("lobby", "playing"):
                self._persist(room, with_bank=room.status == "playing")
                saved += 1
            for conn in room.conns():
                conn.send("k", {"r": "restart"})
                conn.close("restart", code)
        _cancel(self._sweep_timer)
        _cancel(self._list_timer)
        return saved

    def restore(self) -> int:
        """Ishga tushganda: saqlangan xonalar tiklanadi. Hamma o'yinchi aloqasiz (AFK_GRACE ichida qaytadi); to'xtab turgan vaqt
        savol vaqtidan olinmaydi (qolgan vaqt saqlangan)."""
        restored = 0
        for row in self.db.silkroad_load():
            try:
                room = self._load(row)
            except Exception:
                ERRORS.report("silkroad_restore", "Saqlangan xonani tiklab bo'lmadi", exc=True)
                self.db.silkroad_delete(row["code"])
                continue
            if room.code in self.rooms:
                continue
            self.rooms[room.code] = room
            for s in room.seats:
                if not s.left:
                    self.user_room[s.uid] = room.code
            if room.status == "playing":
                for s in room.seats:
                    if not s.left:
                        s.grace = self._later(config.SILKROAD_AFK_GRACE, self._grace_over, room.code, s.uid)
                self._rearm(room, row["meta"].get("remaining"))
            restored += 1
        if restored:
            self._ensure_sweep()
            log.info("Silk Road: %d ta xona tiklandi", restored)
        return restored

    def _load(self, row: dict) -> Room:
        meta = row["meta"]
        if meta.get("v") != SNAPSHOT_VERSION:
            raise ValueError("noma'lum surat versiyasi")
        settings = S.clean_room_settings(meta["settings"], S.room_defaults())
        host = next((s for s in meta["seats"] if s["uid"] == row["host_id"]), None)
        room = Room(code=row["code"], host_id=row["host_id"], host_login=host["login"] if host else meta.get("host", "?"),
                    settings=settings, topics=list(meta["topics"]), join_base=meta["join_base"], created_ms=meta["created"],
                    rng=self.rng, activity=self.clock.now(), started_ms=meta.get("started"))
        room.qr = qr_path(room.join_url)
        room.seats = [Seat(s["uid"], s["login"], s["av"], left=bool(s.get("left"))) for s in meta["seats"]]
        if row["status"] == "playing":
            if not row["state"] or not row["bank"]:
                raise ValueError("o'yin holati yo'q")
            room.status, room.bank = "playing", row["bank"]
            room.state = {**row["state"], "bank": room.bank}
            room.seat_of = {p["id"]: i for i, p in enumerate(room.state["players"])}
        return room

    def _rearm(self, room: Room, remaining: float | None) -> None:
        st = room.state
        if st["phase"] == "over" or not st["timer"]:
            return
        secs = st["timer"]["secs"] if remaining is None else max(0.5, min(remaining, st["timer"]["secs"]))
        room.deadline = self.clock.now() + secs
        room.timer = self._later(secs, self._on_timer, room.code, st["step"])

    # ============================================================== tozalash
    def _ensure_sweep(self) -> None:
        if self._sweep_timer is None and self.rooms:
            self._sweep_timer = self._later(SWEEP_EVERY, self._sweep)

    def _sweep(self) -> None:
        self._sweep_timer = None
        now = self.clock.now()
        for room in list(self.rooms.values()):
            idle = now - room.activity
            if room.status == "lobby" and idle > config.SILKROAD_LOBBY_TTL:
                self.close_room(room.code, "expired")
            elif room.status == "playing" and idle > config.SILKROAD_PLAY_TTL:
                self.close_room(room.code, "expired")
        self._ensure_sweep()

    def end_rooms_of(self, uid: int, reason: str = "ended") -> None:
        """Foydalanuvchi bloklansa yoki o'chirilsa — uning xonalari yopiladi (o'yinda bo'lsa chiqariladi)."""
        for room in [r for r in self.rooms.values() if r.host_id == uid and r.status == "lobby"]:
            self.close_room(room.code, reason)
        room = self.my_room(uid)
        if room and room.status == "playing":
            seat = room.seat(uid)
            if seat and not seat.left:
                self._leave_game(room, seat)

    # ============================================================== sinov va kuzatuv
    def stats(self) -> dict:
        return {"rooms": len(self.rooms), "playing": sum(1 for r in self.rooms.values() if r.status == "playing"),
                "players": sum(len(r.seats) for r in self.rooms.values()),
                "connected": sum(1 for r in self.rooms.values() for s in r.seats if s.conn is not None)}
