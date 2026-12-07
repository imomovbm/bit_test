"""Ipak Yo'li hub (app/silkroad.py): xona, qo'shilish, vaqt, qayta ulanish, AFK, saqlash/tiklash, tomoshabin va tamper — soxta soat
va soxta ulanishlar bilan (tarmoqsiz). Dvigatel qoidalari — tests/test_silkroad_engine.py da.

Tekshiriladi: kod bilan qo'shilish va noto'g'ri kodlar cheklovi, 2–4 o'yinchi, kutish sozlamalari, faqat egaga ruxsat berilgan amallar,
navbat/bosqich/qadam (seq) tekshiruvi (navbatsiz, javobsiz zar, takroriy va soxta xabarlar), taymerlar, eng yangi ulanish g'olibligi,
60 soniyalik muhlat va AFK, server qayta ishga tushishi, tugash va natijalarni saqlash, yopilish/tozalash, va to'g'ri javob
yoki zar hech qachon erta yuborilmasligi.
"""
import json
import random

import pytest

from app import config, silkroad
from app import silkroad_settings as S
from app import silkroad_engine as E
from app.db import Database
from test_octagon import FakeClock, FakeConn

QUESTIONS = [{"text": f"Savol matni {i}?", "options": [f"Javob A{i}", f"Javob B{i}", f"Javob C{i}", f"Javob D{i}"], "correct": i % 4}
             for i in range(14)]
V = silkroad.PROTOCOL_VERSION
SECRET_KEYS = {"qi", "queue", "deck", "bank", "qpos", "dpos"}


class Env:
    def __init__(self, tmp_path, seed=5):
        self.db = Database(tmp_path / "sr.db")
        self.clock = FakeClock()
        self.hub = silkroad.SilkRoadHub(self.db, self.clock, random.Random(seed))
        self.owner = self.user("ustoz", teacher=True)
        self.topic = self.db.create_topic("Mavzu", QUESTIONS, False, None, self.owner["id"])
        self.users: dict[str, dict] = {}

    def user(self, login, teacher=False):
        uid = self.db.create_user(login, "x", False, teacher)
        return self.db.user_by_id(uid)

    def player(self, login):
        u = self.users.get(login) or self.user(login)
        self.users[login] = u
        return u

    def room(self, host="ali", **settings):
        data = {"topics": [self.topic], **settings}
        return self.hub.create_room(self.player(host), data, "http://192.168.1.5:8080")

    def conn(self, user, room, ip="10.0.0.1", av=None, watch=False):
        c = FakeConn(ip)
        c.user = user
        self.hub.handle(c, "watch" if watch else "join", {"v": V, "code": room.code, **({"av": av} if av is not None else {})}, user)
        return c

    def lobby(self, n, host="ali", guests=("vali", "olim", "bek"), **settings):
        """n o'yinchili kutish xonasi: [(room, [(user, conn)...])]."""
        room = self.room(host, **settings)
        pairs = []
        for i, name in enumerate([host, *guests][:n]):
            u = self.player(name)
            pairs.append((u, self.conn(u, room, ip=f"10.0.0.{i + 1}")))
        return room, pairs

    def started(self, n=3, **settings):
        room, pairs = self.lobby(n, **settings)
        self.hub.handle(pairs[0][1], "start", {}, pairs[0][0])
        assert room.status == "playing"
        return room, dict((u["id"], (u, c)) for u, c in pairs)

    # --- o'yin yordamchilari
    def active(self, room, players):
        uid = room.state["players"][room.state["turn"]]["id"]
        return players[uid]

    def act(self, room, players, a, who=None, seq=None, **kw):
        u, c = who or self.active(room, players)
        seq = room.state["step"] if seq is None else seq
        self.hub.handle(c, "act", {"v": V, "seq": seq, "a": a, **kw}, u)

    def answer(self, room, players, ok=True):
        q = room.state["q"]
        choice = q["correct"] if ok else next(i for i in range(len(q["opts"])) if i != q["correct"] and i not in q["gone"])
        self.act(room, players, "answer", choice=choice)

    def pass_turn(self, room, players):
        self.answer(room, players, ok=False)
        if room.state["phase"] == "reveal":
            self.act(room, players, "continue")

    def advance(self, secs):
        self.clock.advance(secs)

    def errors(self, conn):
        return [d["c"] for t, d in conn.msgs if t == "e"]


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.db.close()


def walk(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from walk(v)
    elif isinstance(x, list):
        for v in x:
            yield from walk(v)


# ============================================================== xona va qo'shilish
def test_room_code_is_six_unambiguous_characters_and_unique(env):
    codes = set()
    for i in range(60):
        env.hub.rooms.clear()
        env.hub.user_room.clear()
        codes.add(env.room(host=f"u{i}").code)
    assert all(len(c) == 6 and set(c) <= set(silkroad.CODE_ALPHABET) for c in codes) and len(codes) == 60
    assert not set("O0I1L") & set(silkroad.CODE_ALPHABET)


def test_create_room_defaults_and_validation(env):
    room = env.room()
    s = room.settings
    assert (s["players"], s["q_secs"], s["coins"], s["rounds"], s["jail_fails"], s["jail_release"], s["public"]) == (
        4, config.SILKROAD_QTIME, config.SILKROAD_COINS, "auto", 3, "study", True)
    assert s["topics"] == [env.topic] and room.topics == ["Mavzu"] and room.seat(room.host_id) is not None
    for bad in ({"topics": []}, {"topics": [9999]}, {"topics": [env.topic], "players": 5}, {"topics": [env.topic], "players": 1},
                {"topics": [env.topic], "q_secs": 5}, {"topics": [env.topic], "q_secs": 61}, {"topics": [env.topic], "coins": 50},
                {"topics": [env.topic], "rounds": -1}, {"topics": [env.topic], "jail_release": "x"}, {"topics": [env.topic], "public": "ha"},
                {"topics": [env.topic, env.topic]}, {"topics": [True]}, {}):
        with pytest.raises(silkroad.SilkRoadError):
            env.hub.create_room(env.player(f"x{random.random()}"), bad, "http://h")


def test_auto_rounds_follow_the_players_seated_at_start_not_the_room_size(env):
    """«auto»: 4 o'rinli xona 2 kishi bilan boshlansa ham 2 kishilik uzunlik (raundda har o'yinchiga bitta navbat)."""
    for n, want in ((2, config.SILKROAD_ROUNDS_2P), (3, config.SILKROAD_ROUNDS), (4, config.SILKROAD_ROUNDS)):
        room, _ = env.started(n, host=f"h{n}", guests=(f"a{n}", f"b{n}", f"c{n}"))
        assert room.settings["players"] == 4 and room.settings["rounds"] == "auto"
        assert room.state["settings"]["rounds"] == want
    room, _ = env.started(2, host="fix", guests=("fix2",), rounds=15)          # qo'lda tanlangan son o'zgarmaydi
    assert room.state["settings"]["rounds"] == 15
    room, _ = env.started(2, host="last", guests=("last2",), rounds=0)          # «oxirgi qolguncha» ham
    assert room.state["settings"]["rounds"] == 0
    room = env.room("back", rounds=15)
    env.hub.handle(env.conn(env.users["back"], room), "settings", {"rounds": "auto"}, env.users["back"])
    assert room.settings["rounds"] == "auto"
    assert S.limits()["autoRounds"] == {"2": config.SILKROAD_ROUNDS_2P, "3": config.SILKROAD_ROUNDS, "4": config.SILKROAD_ROUNDS}
    with pytest.raises(S.SettingsError):
        S.clean_room_settings({"rounds": "Auto"})


def test_topic_with_too_few_questions_is_rejected(env):
    tid = env.db.create_topic("Kichik", QUESTIONS[:3], False, None, env.owner["id"])
    with pytest.raises(silkroad.SilkRoadError) as e:
        env.hub.create_room(env.player("kichik"), {"topics": [tid]}, "http://h")
    assert e.value.code == "topics"


def test_a_user_cannot_sit_in_two_rooms_or_host_a_second_one(env):
    u = env.player("ali")
    env.hub.create_room(u, {"topics": [env.topic]}, "http://h")
    with pytest.raises(silkroad.SilkRoadError) as e:           # egasi o'z xonasida o'tiradi: ikkinchisini ocholmaydi
        env.hub.create_room(u, {"topics": [env.topic]}, "http://h")
    assert e.value.code == "busy"
    with pytest.raises(silkroad.SilkRoadError) as e:           # tezkor qo'shilish ham mumkin emas
        env.hub.quick(u, None, "http://h")
    assert e.value.code == "busy"
    other = env.room("vali")
    c = env.conn(u, other)                                     # boshqa xonaga qo'shilish ham
    assert env.errors(c) == ["busy"] and other.seat(u["id"]) is None


def test_open_room_limit_per_user_counts_unfinished_rooms(env, monkeypatch):
    monkeypatch.setattr(config, "SILKROAD_MAX_ROOMS_PER_USER", 1)
    u = env.player("ali")
    env.hub.create_room(u, {"topics": [env.topic]}, "http://h")
    env.hub.user_room.pop(u["id"])                           # (egasi o'z xonasidan chiqib, ammo xona tirik turgan holat)
    with pytest.raises(silkroad.SilkRoadError) as e:
        env.hub.create_room(u, {"topics": [env.topic]}, "http://h")
    assert e.value.code == "limit"


def test_creating_rooms_is_rate_limited_per_user(env, monkeypatch):
    monkeypatch.setattr(env.hub, "creates", silkroad.RateLimiter(limit=2, window=600))
    u = env.player("ali")
    for _ in range(2):
        r = env.hub.create_room(u, {"topics": [env.topic]}, "http://h")
        env.hub.close_room(r.code)
    with pytest.raises(silkroad.SilkRoadError) as e:
        env.hub.create_room(u, {"topics": [env.topic]}, "http://h")
    assert e.value.code == "rate"


def test_join_by_code_is_case_insensitive_and_players_get_unique_avatars(env):
    room = env.room()
    ali, vali = env.player("ali"), env.player("vali")
    c1 = env.conn(ali, room)
    c2 = FakeConn("10.0.0.2")
    code = room.code.lower()[:3] + " - " + room.code.lower()[3:]
    env.hub.handle(c2, "join", {"v": V, "code": code, "av": room.seat(ali["id"]).av}, vali)     # band avatar so'raldi
    s = c2.last("s")
    assert s["code"] == room.code and [x["nick"] for x in s["seats"]] == ["ali", "vali"]
    avatars = [x["av"] for x in s["seats"]]
    assert len(set(avatars)) == 2 and s["you"] == {"id": vali["id"], "seat": None, "host": False, "spec": False}
    assert c1.last("s")["seats"][1]["nick"] == "vali" and c1.last("s")["seats"][1]["on"] is True   # egasi yangi o'yinchini ko'radi


def test_first_state_has_the_board_and_qr_later_ones_do_not(env):
    room = env.room()
    c = env.conn(env.player("ali"), room)
    first = c.last("s")
    assert len(first["board"]["tiles"]) == 28 and first["qr"]["size"] > 20 and first["joinUrl"] == room.join_url
    assert first["board"]["rentMult"] and first["board"]["stationRent"] and first["board"]["tiles"][1]["k"] == "city"
    env.hub.handle(c, "av", {"i": 7}, env.player("ali"))
    second = c.last("s")
    assert "board" not in second and "qr" not in second


def test_full_room_started_room_and_unknown_codes(env):
    room, pairs = env.lobby(2, players=2)
    extra = env.conn(env.player("olim"), room, ip="10.0.0.9")
    assert env.errors(extra) == ["full"]
    bad = FakeConn("10.0.0.50")
    env.hub.handle(bad, "join", {"v": V, "code": "ZZZZZZ"}, env.player("bek"))
    assert env.errors(bad) == ["code"]
    env.hub.handle(pairs[0][1], "start", {}, pairs[0][0])
    late = env.conn(env.player("tolib"), room, ip="10.0.0.10")
    assert env.errors(late) == ["started"]


def test_wrong_codes_are_rate_limited_per_ip(env, monkeypatch):
    monkeypatch.setattr(env.hub, "failed", silkroad.RateLimiter(limit=3, window=300))
    u = env.player("ali")
    c = FakeConn("10.1.1.1")
    for _ in range(3):
        env.hub.handle(c, "join", {"v": V, "code": "AAAAAA"}, u)
    env.hub.handle(c, "join", {"v": V, "code": "AAAAAA"}, u)
    assert env.errors(c)[-1] == "rate"
    other = FakeConn("10.2.2.2")                                  # boshqa IP ta'sirlanmaydi
    env.hub.handle(other, "join", {"v": V, "code": "AAAAAA"}, u)
    assert env.errors(other) == ["code"]


def test_protocol_version_mismatch_gets_reload_and_anonymous_users_are_closed(env):
    room = env.room()
    c = FakeConn()
    env.hub.handle(c, "join", {"v": V + 1, "code": room.code}, env.player("ali"))
    assert [t for t, _ in c.msgs][:2] == ["reload", "e"] and c.msgs[0][1] == {"v": V}
    anon = FakeConn()
    env.hub.handle(anon, "join", {"v": V, "code": room.code}, None)
    assert anon.closed == (4401, "unauthorized")


def test_sync_and_ping_work_without_a_room(env):
    c = FakeConn()
    env.hub.handle(c, "sync", {"c": 123}, env.player("ali"))
    assert c.last("sync")["c"] == 123 and isinstance(c.last("sync")["s"], int)
    env.hub.handle(c, "ping", {}, env.player("ali"))
    env.hub.handle(c, "av", {"i": 1}, env.player("ali"))             # xonasiz xabar
    assert env.errors(c) == ["gone"]


# ============================================================== kutish xonasi
def test_only_the_host_can_change_settings_start_and_kick(env):
    room, pairs = env.lobby(3)
    (ali, c_ali), (vali, c_vali), (olim, c_olim) = pairs
    env.hub.handle(c_vali, "settings", {"rounds": 5}, vali)
    env.hub.handle(c_vali, "start", {}, vali)
    env.hub.handle(c_vali, "kick", {"id": olim["id"]}, vali)
    assert env.errors(c_vali) == ["host", "host", "host"] and room.settings["rounds"] == "auto" and room.status == "lobby"
    env.hub.handle(c_ali, "settings", {"rounds": 5, "q_secs": 30, "players": 3, "jail_fails": 2, "jail_release": "fine", "public": False}, ali)
    assert (room.settings["rounds"], room.settings["q_secs"], room.settings["jail_fails"], room.settings["jail_release"],
            room.settings["public"]) == (5, 30, 2, "fine", False)
    assert c_olim.last("s")["settings"]["rounds"] == 5                    # hammaga yetib boradi
    env.hub.handle(c_ali, "settings", {"players": 2}, ali)                # o'tirganlardan kam bo'lmaydi
    assert env.errors(c_ali)[-1] == "settings" and room.settings["players"] == 3
    env.hub.handle(c_ali, "settings", {"rounds": 9999}, ali)
    assert env.errors(c_ali)[-1] == "settings"
    env.hub.handle(c_ali, "kick", {"id": olim["id"]}, ali)
    assert c_olim.closed == (4002, "kicked") and room.seat(olim["id"]) is None and olim["id"] not in env.hub.user_room


def test_cannot_start_with_one_player_and_topics_can_be_changed_by_the_host(env):
    room, pairs = env.lobby(1)
    env.hub.handle(pairs[0][1], "start", {}, pairs[0][0])
    assert env.errors(pairs[0][1]) == ["players"]
    t2 = env.db.create_topic("Ikkinchi", QUESTIONS[:9], False, None, env.owner["id"])
    env.hub.handle(pairs[0][1], "settings", {"topics": [env.topic, t2]}, pairs[0][0])
    assert room.topics == ["Mavzu", "Ikkinchi"] and room.settings["topics"] == [env.topic, t2]
    env.hub.handle(pairs[0][1], "settings", {"topics": [12345]}, pairs[0][0])
    assert env.errors(pairs[0][1])[-1] == "topics"


def test_avatar_change_in_the_lobby_must_be_free(env):
    room, pairs = env.lobby(2)
    (ali, c1), (vali, c2) = pairs
    taken = room.seat(ali["id"]).av
    env.hub.handle(c2, "av", {"i": taken}, vali)
    assert env.errors(c2) == ["avatar"]
    for bad in (-1, 99, True, "3", None):
        env.hub.handle(c2, "av", {"i": bad}, vali)
    assert env.errors(c2).count("bad") == 5
    free = next(i for i in range(30) if i not in {s.av for s in room.seats})
    env.hub.handle(c2, "av", {"i": free}, vali)
    assert room.seat(vali["id"]).av == free and c1.last("s")["seats"][1]["av"] == free


def test_leaving_the_lobby_frees_the_seat_and_passes_the_host_role_on(env):
    room, pairs = env.lobby(3)
    (ali, c1), (vali, c2), (olim, c3) = pairs
    env.hub.handle(c1, "leave", {}, ali)
    assert c1.closed == (4000, "left") and room.host_id == vali["id"] and [s.login for s in room.seats] == ["vali", "olim"]
    assert c2.last("s")["host"] == vali["id"] and c2.last("s")["you"]["host"] is True and ali["id"] not in env.hub.user_room
    env.hub.handle(c2, "leave", {}, vali)
    env.hub.handle(c3, "leave", {}, olim)
    assert room.code not in env.hub.rooms and env.hub.user_room == {}


# ============================================================== o'yin: boshlash va sirlar
def test_game_starts_with_shuffled_seats_and_everyone_sees_the_same_question_without_the_answer(env):
    room, players = env.started(3)
    s = [c.last("s") for _, c in players.values()]
    assert {x["game"]["phase"] for x in s} == {"question"} and {x["seq"] for x in s} == {0}
    assert sorted(x["you"]["seat"] for x in s) == [0, 1, 2]
    texts = {x["game"]["q"]["text"] for x in s}
    assert len(texts) == 1 and all("correct" not in x["game"]["q"] for x in s)
    first = room.state["players"][0]["id"]
    assert [x["you"]["seat"] for x in s if x["you"]["id"] == first] == [0]
    assert all(x["end"] > x["now"] for x in s)                              # bosqich tugashi (server vaqti)


def test_the_correct_answer_queue_deck_and_dice_never_travel_before_they_are_due(env):
    room, players = env.started(3)
    env.hub.handle(env.active(room, players)[1], "sync", {"c": 1}, env.active(room, players)[0])
    for _ in range(4):                                       # bir necha navbat: javoblar, zar, kartalar
        env.answer(room, players, ok=True)
        assert room.state["phase"] == "roll"
        for u, c in players.values():                        # zar tashlanmaguncha hech kimda yo'q
            g = c.last("s")["game"]
            assert "dice" not in g["ctx"] and g["q"] is None
        env.act(room, players, "roll")
        env.act(room, players, "continue") if room.state["phase"] in ("info", "reveal") else None
        guard = 0
        while room.state["phase"] != "question" and guard < 10:
            ph = room.state["phase"]
            env.act(room, players, {"buy": "decline", "rent": "pay", "manage": "end_turn"}.get(ph, "continue"))
            guard += 1
    for u, c in players.values():
        for t, d in c.msgs:
            if t != "s":
                continue
            assert not SECRET_KEYS & set(walk(d)), d
            g = d.get("game")
            if g is None:                                   # kutish xonasi holati: o'yin yo'q
                continue
            if g["phase"] == "question":
                assert "correct" not in set(walk(g["q"]))
                assert g["reveal"] is None or g["reveal"]["correct"] in range(4) and g["q"]["text"] != g["reveal"]["text"]


def test_wrong_answer_reveal_shows_the_answer_to_everyone_and_the_next_question_hides_it_again(env):
    room, players = env.started(3)
    env.answer(room, players, ok=False)
    assert room.state["phase"] == "reveal"
    shown = [c.last("s")["game"]["reveal"] for _, c in players.values()]
    assert all(r["correct"] == shown[0]["correct"] and r["ok"] is False for r in shown)
    env.act(room, players, "continue")
    for _, c in players.values():
        g = c.last("s")["game"]
        assert g["phase"] == "question" and g["reveal"] is None and "correct" not in g["q"]


# ============================================================== amallarni tekshirish va tamper
def test_acting_out_of_turn_or_before_answering_or_twice_changes_nothing(env):
    room, players = env.started(3)
    uids = list(players)
    active_uid = room.state["players"][room.state["turn"]]["id"]
    other = next(players[u] for u in uids if u != active_uid)
    step = room.state["step"]
    env.act(room, players, "answer", who=other, choice=0)                  # navbatsiz
    env.act(room, players, "roll")                                          # javobsiz zar
    assert room.state["step"] == step and env.errors(other[1]) == ["turn"] and env.errors(players[active_uid][1]) == ["phase"]
    env.answer(room, players, ok=True)
    assert room.state["phase"] == "roll"
    env.act(room, players, "roll")
    pos = [p["pos"] for p in room.state["players"]]
    step2 = room.state["step"]
    env.act(room, players, "roll", seq=step2 - 1)                            # eski seq bilan takroriy yuborish (replay)
    env.act(room, players, "roll")                                          # yangi seq bilan ikkinchi zar
    assert [p["pos"] for p in room.state["players"]] == pos and room.state["step"] == step2


def test_forged_player_seat_and_system_actions_in_client_messages_are_ignored(env):
    room, players = env.started(3)
    uids = list(players)
    active_uid = room.state["players"][room.state["turn"]]["id"]
    other = next(players[u] for u in uids if u != active_uid)
    step = room.state["step"]
    env.hub.handle(other[1], "act", {"v": V, "seq": step, "a": "answer", "choice": 0, "seat": room.state["turn"], "player": active_uid, "uid": active_uid}, other[0])
    assert room.state["step"] == step and env.errors(other[1]) == ["turn"]
    for sys_action in ("timeout", "skip_turn", "leave", "teleport", 5, None, ["roll"]):
        env.hub.handle(players[active_uid][1], "act", {"v": V, "seq": step, "a": sys_action, "sys": True, "seat": 0}, players[active_uid][0])
    assert room.state["step"] == step and set(env.errors(players[active_uid][1])) == {"bad"}
    for bad in ({"a": "answer", "seq": step, "choice": "0"}, {"a": "answer", "seq": step, "choice": True}, {"a": "answer", "seq": step, "choice": 99},
                {"a": "answer", "seq": step}):
        env.hub.handle(players[active_uid][1], "act", {"v": V, **bad}, players[active_uid][0])
    assert room.state["step"] == step and env.errors(players[active_uid][1])[-4:] == ["choice"] * 4


def test_an_unknown_room_and_foreign_room_actions_are_rejected(env):
    room, players = env.started(2)
    stranger = env.player("begona")
    c = FakeConn("10.9.9.9")
    env.hub.handle(c, "act", {"v": V, "seq": 0, "a": "roll"}, stranger)       # xonaga qo'shilmagan
    assert env.errors(c) == ["gone"]
    other_room = env.room(host="tolib")
    c2 = env.conn(env.player("tolib"), other_room, ip="10.8.8.8")
    step = room.state["step"]
    env.hub.handle(c2, "act", {"v": V, "seq": step, "a": "answer", "choice": 0, "code": room.code}, env.player("tolib"))   # boshqa xonadan
    assert room.state["step"] == step


def test_a_stale_seq_is_a_silent_noop_that_resyncs_only_the_sender(env):
    room, players = env.started(2)
    u, c = env.active(room, players)
    other = next(v for k, v in players.items() if k != u["id"])
    before_c, before_o = len(c.msgs), len(other[1].msgs)
    env.hub.handle(c, "act", {"v": V, "seq": room.state["step"] + 5, "a": "hint"}, u)
    assert room.state["step"] == 0 and len(c.msgs) == before_c + 1 and c.last("s")["seq"] == 0 and len(other[1].msgs) == before_o


def test_two_clients_sending_the_same_action_at_once_apply_it_once(env):
    room, players = env.started(2)
    u, c = env.active(room, players)
    q = room.state["q"]
    c2 = FakeConn("10.7.7.7")
    env.hub.handle(c2, "join", {"v": V, "code": room.code}, u)               # ikkinchi qurilma (birinchisi uziladi)
    msg = {"v": V, "seq": 0, "a": "answer", "choice": q["correct"]}
    env.hub.handle(c2, "act", msg, u)
    env.hub.handle(c, "act", msg, u)                                         # eski ulanish — uzilgan, hech narsa qilmaydi
    env.hub.handle(c2, "act", msg, u)                                         # takror (seq eskirgan)
    assert room.state["step"] == 1 and room.state["players"][room.state["turn"]]["id"] == u["id"] and room.state["phase"] == "roll"
    assert room.state["players"][room.state["turn"]]["correct"] == 1


def test_wrong_protocol_version_in_an_action_is_refused(env):
    room, players = env.started(2)
    u, c = env.active(room, players)
    env.hub.handle(c, "act", {"v": V + 1, "seq": 0, "a": "answer", "choice": 0}, u)
    assert env.errors(c) == ["version"] and room.state["step"] == 0


def test_hint_and_extra_fields_are_filtered(env):
    room, players = env.started(2)
    u, c = env.active(room, players)
    env.hub.handle(c, "act", {"v": V, "seq": 0, "a": "hint", "choice": 3, "tile": 4, "junk": "x"}, u)
    assert room.state["step"] == 1 and len(room.state["q"]["gone"]) == 2


# ============================================================== taymerlar
def test_question_timeout_reveals_the_answer_then_the_next_players_turn_starts(env):
    room, players = env.started(3, q_secs=20)
    first = room.state["turn"]
    env.advance(19.9)
    assert room.state["phase"] == "question"
    env.advance(0.2)
    assert room.state["phase"] == "reveal" and room.state["reveal"]["to"] is True
    env.advance(config.SILKROAD_REVEAL_SECS + 0.1)
    assert room.state["phase"] == "question" and room.state["turn"] != first


def test_roll_buy_and_manage_timeouts_play_on_by_themselves(env):
    room, players = env.started(2)
    env.answer(room, players, ok=True)
    assert room.state["phase"] == "roll"
    env.advance(config.SILKROAD_ROLL_SECS + 0.1)                              # avto-tashlash
    assert room.state["players"][0]["pos"] != 0 or room.state["players"][1]["pos"] != 0
    guard = 0
    while room.state["phase"] != "question" and guard < 20:
        env.advance(40)
        guard += 1
    assert room.state["phase"] == "question" and guard < 20


def test_the_deadline_sent_to_clients_matches_the_timer(env):
    room, players = env.started(2, q_secs=30)
    u, c = env.active(room, players)
    s = c.last("s")
    assert abs((s["end"] - s["now"]) - 30_000) < 5
    env.advance(10)
    env.hub.handle(c, "av", {"i": 3}, u)          # holat qayta yuboriladi (kutish xonasi emas — xato), so'ng yangilanadi
    assert abs((c.last("s")["end"] - c.last("s")["now"]) - 20_000) < 5


def test_a_stale_timer_does_nothing_after_the_state_moved_on(env):
    room, players = env.started(2)
    env.advance(15)
    env.answer(room, players, ok=True)                                         # savol hal bo'ldi (roll bosqichi)
    step = room.state["step"]
    env.hub._on_timer(room.code, 0)                                            # eski (0-qadam) taymer
    assert room.state["step"] == step and room.state["phase"] == "roll"


# ============================================================== qayta ulanish
def test_the_newest_connection_wins_and_gets_the_full_state_at_the_same_seat(env):
    room, players = env.started(2)
    u, old = env.active(room, players)
    q_text = room.state["q"]["text"]
    fresh = FakeConn("10.5.5.5")
    env.hub.handle(fresh, "join", {"v": V, "code": room.code}, u)
    assert old.closed == (4001, "replaced") and old.last("k") == {"r": "replaced"}
    s = fresh.last("s")
    assert s["you"]["seat"] == room.seat_of[u["id"]] and s["game"]["q"]["text"] == q_text and len(s["board"]["tiles"]) == 28
    assert room.seat(u["id"]).conn is fresh and sum(1 for x in room.seats if x.conn is not None) == 2
    env.hub.disconnect(old)                                                    # eski ulanish yopilganda yangisi tegilmaydi
    assert room.seat(u["id"]).conn is fresh


def test_reconnect_in_every_phase_keeps_the_same_seat_and_state(env):
    """Har bir bosqichda (savol, zar, qaror, ko'rsatish…) yangi qurilmadan qaytish: o'sha o'rin, o'sha qadam, o'sha bosqich."""
    room, players = env.started(3)
    u, _ = env.active(room, players)
    me = room.seat_of[u["id"]]
    phases = set()
    for n in range(30):
        fresh = FakeConn(f"10.6.6.{n}")
        env.hub.handle(fresh, "join", {"v": V, "code": room.code}, u)
        players[u["id"]] = (u, fresh)
        s = fresh.last("s")
        assert s["you"]["seat"] == me and s["seq"] == room.state["step"] and s["game"]["phase"] == room.state["phase"]
        phases.add(room.state["phase"])
        if room.state["turn"] != me:
            break
        ph = room.state["phase"]
        if ph == "question":
            env.answer(room, players, ok=True)
        else:
            env.act(room, players, {"roll": "roll", "buy": "buy", "rent": "challenge", "manage": "end_turn"}.get(ph, "continue"))
    assert {"question", "roll"} <= phases and len(phases) >= 3


def test_player_presence_is_broadcast_on_disconnect_and_reconnect(env):
    room, players = env.started(3)
    (u1, c1), (u2, c2), (u3, c3) = list(players.values())
    env.hub.disconnect(c2)
    assert [x["on"] for x in c1.last("s")["seats"] if x["id"] == u2["id"]] == [False]
    env.hub.handle(FakeConn("10.4.4.4"), "join", {"v": V, "code": room.code}, u2)
    assert [x["on"] for x in c1.last("s")["seats"] if x["id"] == u2["id"]] == [True]


# ============================================================== AFK
def test_a_disconnected_player_has_60_seconds_then_their_turns_are_skipped(env):
    room, players = env.started(3, rounds=40)
    u, c = list(players.values())[1]
    idx = room.seat_of[u["id"]]
    env.hub.disconnect(c)
    seat = room.seat(u["id"])
    env.advance(59)
    assert seat.away is False
    env.advance(2)
    assert seat.away is True
    others = {k: v for k, v in players.items() if k != u["id"]}
    assert [x["away"] for x in next(iter(others.values()))[1].last("s")["seats"] if x["id"] == u["id"]] == [True]
    # navbat unga kelganda savolsiz o'tkaziladi (savol vaqti kutilmaydi)
    guard = 0
    while not (room.state["turn"] == idx and room.state["phase"] == "question") and guard < 40:
        guard += 1
        if room.state["phase"] == "question":
            env.answer(room, others, ok=False)
        else:
            env.act(room, others, {"roll": "roll", "buy": "decline", "rent": "pay", "manage": "end_turn"}.get(room.state["phase"], "continue"))
    assert room.state["turn"] == idx
    step, idle = room.state["step"], room.state["players"][idx]["idle"]    # (muhlat ichidagi navbatlar vaqt tugashi bilan o'tgan bo'lishi mumkin)
    env.advance(silkroad.SKIP_DELAY + 0.1)
    assert room.state["step"] == step + 1 and room.state["turn"] != idx and room.state["players"][idx]["idle"] == idle + 1
    seen = next(iter(others.values()))[1].last("s")
    assert {"e": "skip", "p": idx} in seen["ev"]                       # hammaga «o'tkazildi» hodisasi yetib boradi


def test_three_skipped_turns_remove_the_player_and_their_assets_return_to_the_bank(env):
    room, players = env.started(3, rounds=60)
    u, c = list(players.values())[2]
    idx = room.seat_of[u["id"]]
    room.state["owner"][3] = idx
    room.state["players"][idx]["coins"] = 321
    env.hub.disconnect(c)
    env.advance(61)
    live = {k: v for k, v in players.items() if k != u["id"]}
    guard = 0
    while room.state["players"][idx]["alive"] and guard < 400:
        guard += 1
        ph = room.state["phase"]
        who = room.state["players"][room.state["turn"]]["id"]
        if who == idx:
            env.advance(1)
            continue
        if ph == "question":
            env.answer(room, live, ok=False)
        elif ph in ("reveal", "info"):
            env.act(room, live, "continue")
        else:
            env.act(room, live, {"buy": "decline", "rent": "pay", "manage": "end_turn", "roll": "roll"}.get(ph, "continue"))
        env.advance(0.5)
    p = room.state["players"][idx]
    assert not p["alive"] and p["out"] == "left" and room.state["owner"][3] is None and p["coins"] == 0


def test_reconnecting_clears_the_away_flag(env):
    room, players = env.started(2)
    u, c = list(players.values())[0]
    env.hub.disconnect(c)
    env.advance(61)
    assert room.seat(u["id"]).away is True
    fresh = FakeConn("10.3.3.3")
    env.hub.handle(fresh, "join", {"v": V, "code": room.code}, u)
    assert room.seat(u["id"]).away is False and room.seat(u["id"]).grace is None


def test_leaving_mid_game_returns_assets_and_the_other_player_wins(env):
    room, players = env.started(2)
    (u1, c1), (u2, c2) = list(players.values())
    idx = room.seat_of[u1["id"]]
    room.state["owner"][3] = idx
    env.hub.handle(c1, "leave", {}, u1)
    assert c1.closed == (4000, "left") and room.status == "ended"
    assert room.state["result"]["winner"] == room.seat_of[u2["id"]] and room.state["result"]["reason"] == "last"
    assert c2.last("s")["game"]["phase"] == "over" and u1["id"] not in env.hub.user_room


# ============================================================== tugash va hisobot
def finish_game(env, room, players):
    """O'yinni raundlar tugaguncha xato javoblar bilan o'ynaydi."""
    guard = 0
    while room.status == "playing" and guard < 500:
        guard += 1
        if room.state["phase"] == "question":
            env.answer(room, players, ok=False)
        else:
            env.act(room, players, "continue")


def test_game_end_saves_results_builds_the_study_report_and_frees_the_players(env):
    room, players = env.started(3, rounds=2)
    finish_game(env, room, players)
    assert room.status == "ended" and room.state["phase"] == "over"
    res = room.state["result"]
    assert res["reason"] == "rounds" and res["rounds"] == 2
    for u, c in players.values():
        s = c.last("s")
        assert s["status"] == "ended" and s["game"]["result"]["winner"] == res["winner"]
        mine = s["report"]["missed"]
        assert len(mine) == 2 and all({"text", "ans"} <= set(m) for m in mine)               # o'z xatolari: savol + to'g'ri javob
        assert all(len(set(walk(p.get("missed", [])))) == 0 or p["seat"] == s["you"]["seat"] for p in s["game"]["result"]["players"])
        assert u["id"] not in env.hub.user_room
    hist = env.db.silkroad_history(players[next(iter(players))][0]["id"])
    assert len(hist) == 1 and hist[0]["players"] == 3 and hist[0]["rounds"] == 2 and sorted(r["place"] for r in hist[0]["results"]) == [1, 2, 3]
    assert all(r["wrong"] == 2 and r["correct"] == 0 and r["missed"] == 2 for r in hist[0]["results"])
    hosted = env.db.silkroad_hosted(room.host_id)
    assert len(hosted) == 1 and hosted[0]["topics"] == ["Mavzu"] and env.db.silkroad_load() == []


def test_the_saved_result_contains_only_counts_and_question_ids(env):
    room, players = env.started(2, rounds=1)
    finish_game(env, room, players)
    rows = env.db.conn.execute("SELECT * FROM silkroad_results").fetchall()
    assert len(rows) == 2
    for r in rows:
        assert set(r.keys()) == {"game_id", "user_id", "place", "nw", "correct", "wrong", "best", "missed", "how"}
        assert all(isinstance(x, int) for x in json.loads(r["missed"]))
    g = env.db.conn.execute("SELECT * FROM silkroad_games").fetchone()
    assert "text" not in json.dumps(dict(g)).lower().replace("started", "")


def test_an_ended_room_stays_for_the_report_then_goes_away(env):
    room, players = env.started(2, rounds=1)
    finish_game(env, room, players)
    env.advance(config.SILKROAD_ENDED_KEEP - 5)
    assert room.code in env.hub.rooms
    env.advance(10)
    assert room.code not in env.hub.rooms
    assert all(c.closed and c.closed[0] == 4003 for _, c in players.values())


def test_players_can_join_a_new_room_after_a_game_ends(env):
    room, players = env.started(2, rounds=1)
    finish_game(env, room, players)
    nxt = env.room(host="ali")
    assert nxt.code != room.code and env.hub.my_room(env.player("ali")["id"]) is nxt


# ============================================================== saqlash va qayta ishga tushish
def test_the_game_is_persisted_at_every_turn_start_without_the_bank(env):
    room, players = env.started(2)
    row = env.db.silkroad_load()[0]
    assert row["status"] == "playing" and row["bank"] and len(row["bank"]) == 14 and "bank" not in row["state"]
    env.answer(room, players, ok=False)
    env.act(room, players, "continue")                                          # yangi navbat boshi -> yana saqlanadi
    row2 = env.db.silkroad_load()[0]
    assert row2["state"]["step"] == room.state["step"] and row2["bank"] == row["bank"]


def restart(env, graceful=True):
    """Server qayta ishga tushadi: eski hub yo'q, bazadagi suratdan yangisi tiklanadi."""
    if graceful:
        env.hub.shutdown()
    clock = FakeClock()
    hub = silkroad.SilkRoadHub(env.db, clock, random.Random(9))
    hub.restore()
    env.hub, env.clock = hub, clock
    return hub


def test_graceful_shutdown_saves_the_exact_state_and_players_resume_where_they_were(env):
    room, players = env.started(3, q_secs=30)
    env.advance(12)
    env.answer(room, players, ok=True)                                          # roll bosqichi
    snap_state = {k: v for k, v in room.state.items() if k != "bank"}
    conns = [c for _, c in players.values()]
    saved = env.hub.shutdown()
    assert saved == 1 and all(c.closed == (1012, "restart") for c in conns)
    hub = restart(env, graceful=False)
    room2 = hub.rooms[room.code]
    assert room2.status == "playing" and {k: v for k, v in room2.state.items() if k != "bank"} == snap_state
    assert all(s.conn is None for s in room2.seats) and hub.user_room == {u["id"]: room.code for u, _ in players.values()}
    u, _ = env.active(room, players)
    fresh = FakeConn("10.0.9.9")
    hub.handle(fresh, "join", {"v": V, "code": room.code}, u)
    s = fresh.last("s")
    assert s["game"]["phase"] == "roll" and s["seq"] == snap_state["step"] and s["you"]["seat"] == room.seat_of[u["id"]]
    assert 0 < s["end"] - s["now"] <= config.SILKROAD_ROLL_SECS * 1000                      # vaqt qayta ishga tushish ichida yemirilmadi
    hub.handle(fresh, "act", {"v": V, "seq": s["seq"], "a": "roll"}, u)
    assert room2.state["step"] == snap_state["step"] + 1


def test_crash_restore_continues_from_the_last_turn_start(env):
    room, players = env.started(2)
    env.answer(room, players, ok=False)
    env.act(room, players, "continue")                                          # 2-navbat boshi saqlandi
    turn_start = {k: v for k, v in room.state.items() if k != "bank"}
    env.answer(room, players, ok=True)                                          # bu qadam saqlanmagan
    hub = restart(env, graceful=False)                                          # jarayon halok bo'ldi (shutdown chaqirilmadi)
    room2 = hub.rooms[room.code]
    assert {k: v for k, v in room2.state.items() if k != "bank"} == turn_start and room2.state["phase"] == "question"


def test_restored_timers_run_and_absent_players_get_the_grace_period(env):
    room, players = env.started(2, q_secs=20)
    hub = restart(env)
    room2 = hub.rooms[room.code]
    step = room2.state["step"]
    env.clock.advance(21)
    assert room2.state["phase"] == "reveal" and room2.state["step"] == step + 1       # savol vaqti tugadi
    assert all(not s.away for s in room2.seats)
    env.clock.advance(config.SILKROAD_AFK_GRACE + 1)
    assert all(s.away for s in room2.seats)                                         # hech kim qaytmadi: AFK


def test_lobby_rooms_survive_a_graceful_restart(env):
    room, pairs = env.lobby(2, rounds=7)
    hub = restart(env)
    room2 = hub.rooms[room.code]
    assert room2.status == "lobby" and room2.settings["rounds"] == 7 and [s.login for s in room2.seats] == ["ali", "vali"]
    c = FakeConn()
    hub.handle(c, "join", {"v": V, "code": room.code}, pairs[1][0])
    assert c.last("s")["seats"][1]["on"] is True and c.last("s")["status"] == "lobby"


def test_a_broken_snapshot_is_dropped_without_stopping_the_server(env):
    env.db.silkroad_save("BADBAD", "playing", 1, {"v": 99}, {"step": 1}, [])
    env.db.conn.execute("INSERT INTO silkroad_rooms (code, status, host_id, meta, state, bank, updated_at) VALUES ('JSONBD', 'lobby', 1, '{', NULL, NULL, 1)")
    room, players = env.started(2)
    hub = restart(env)
    assert room.code in hub.rooms and "BADBAD" not in hub.rooms and "JSONBD" not in hub.rooms
    assert [r["code"] for r in env.db.silkroad_load()] == [room.code]


# ============================================================== ochiq xonalar va tezkor qo'shilish
def test_open_rooms_list_pushes_to_subscribers_at_most_once_a_second(env):
    viewer = env.player("tomoshabin")
    c = FakeConn("10.1.0.1")
    env.hub.handle(c, "rooms:sub", {}, viewer)
    assert c.last("rooms") == []
    for i in range(3):
        env.room(host=f"host{i}")
    before = len([m for m in c.msgs if m[0] == "rooms"])
    env.advance(1.01)
    pushes = [m for m in c.msgs if m[0] == "rooms"]
    assert len(pushes) == before + 1 and [r["host"] for r in pushes[-1][1]] == ["host0", "host1", "host2"]
    env.room(host="host3")
    env.room(host="host4")
    env.advance(0.5)
    assert len([m for m in c.msgs if m[0] == "rooms"]) == before + 1                   # to'planadi, 1 s da bir marta
    env.hub.handle(c, "rooms:unsub", {}, viewer)
    env.advance(2)
    assert len([m for m in c.msgs if m[0] == "rooms"]) == before + 1


def test_open_rooms_only_list_public_waiting_rooms_with_a_free_seat(env):
    env.room(host="ochiq")
    env.room(host="yopiq", public=False)
    env.lobby(2, host="toliq", guests=("t1",), players=2)
    _, pairs = env.lobby(2, host="boshlangan", guests=("b1",))
    env.hub.handle(pairs[0][1], "start", {}, pairs[0][0])
    names = [r["host"] for r in env.hub.open_rooms()]
    assert names == ["ochiq"] and env.hub.open_rooms(env.player("ochiq")["id"]) == []       # o'z xonasi ro'yxatda ko'rinmaydi


def test_quick_join_picks_the_oldest_matching_room_or_creates_a_public_one(env):
    first = env.room(host="birinchi")
    env.advance(1)
    env.room(host="ikkinchi")
    seeker = env.player("qidiruvchi")
    room = env.hub.quick(seeker, env.topic, "http://h")
    assert room is first and room.seat(seeker["id"]) is not None and env.hub.user_room[seeker["id"]] == first.code
    other_topic = env.db.create_topic("Boshqa", QUESTIONS, False, None, env.owner["id"])
    fresh = env.hub.quick(env.player("yangi"), other_topic, "http://h")
    assert fresh.settings["public"] is True and fresh.settings["topics"] == [other_topic] and fresh not in (first,)
    assert env.hub.quick(env.player("istalgan"), None, "http://h") is not None        # mavzu ko'rsatilmasa — istalgan ochiq xona
    for code in list(env.hub.rooms):
        env.hub.close_room(code)
    with pytest.raises(silkroad.SilkRoadError):                                       # ochiq xona ham, mavzu ham yo'q
        env.hub.quick(env.player("mavzusiz"), None, "http://h")


# ============================================================== tomoshabin va sinov ilgagi
def test_a_teacher_can_watch_read_only_and_students_cannot(env):
    room, players = env.started(2)
    teacher = env.owner
    spec = env.conn(teacher, room, ip="10.2.0.1", watch=True)
    s = spec.last("s")
    assert s["you"] == {"id": teacher["id"], "seat": None, "spec": True, "host": False} and s["game"]["phase"] == "question"
    assert "correct" not in s["game"]["q"] and teacher["id"] not in env.hub.user_room
    env.hub.handle(spec, "act", {"v": V, "seq": 0, "a": "answer", "choice": 0}, teacher)
    assert env.errors(spec) == ["forbidden"] and room.state["step"] == 0
    env.answer(room, players, ok=True)
    assert spec.last("s")["game"]["phase"] == "roll" and spec.last("s")["seq"] == 1
    student = env.conn(env.player("oquvchi"), room, ip="10.2.0.2", watch=True)
    assert env.errors(student) == ["forbidden"]


def test_dev_dice_hook_is_off_by_default_and_works_when_enabled(env):
    room, players = env.started(2)
    host_u, host_c = players[room.host_id]
    env.hub.handle(host_c, "dev", {"dice": [3, 4]}, host_u)                    # standart: o'chiq
    assert env.errors(host_c) == ["bad"]
    env.hub.hooks = True
    other_u, other_c = next(v for k, v in players.items() if k != room.host_id)
    env.hub.handle(other_c, "dev", {"dice": [3, 4]}, other_u)                  # faqat xona egasi
    assert env.errors(other_c) == ["bad"]
    for bad in ({"dice": [0, 7]}, {"dice": "34"}, {"dice": [True]}):
        env.hub.handle(host_c, "dev", bad, host_u)
    assert env.errors(host_c).count("bad") == 4
    env.hub.handle(host_c, "dev", {"dice": [3, 4]}, host_u)
    me = room.seat_of[host_u["id"]]
    guard = 0
    while not (room.state["turn"] == me and room.state["phase"] == "question") and guard < 40:
        guard += 1
        if room.state["phase"] == "question":
            env.answer(room, players, ok=False)
        else:
            env.act(room, players, {"roll": "roll", "buy": "decline", "rent": "pay", "manage": "end_turn"}.get(room.state["phase"], "continue"))
    env.answer(room, players, ok=True)
    env.act(room, players, "roll")
    assert [e for e in host_c.last("s")["ev"] if e["e"] == "roll"][0]["dice"] == [3, 4]


# ============================================================== tozalash va cheklovlar
def test_idle_lobby_and_idle_game_rooms_are_closed(env):
    lobby, _ = env.lobby(2, host="kutish", guests=("k1",))
    env.advance(config.SILKROAD_LOBBY_TTL - 5)
    assert lobby.code in env.hub.rooms
    env.advance(silkroad.SWEEP_EVERY + 10)                                   # tozalash davri o'tgach yopiladi
    assert lobby.code not in env.hub.rooms and env.hub.user_room == {}
    assert all(c.closed and c.closed[0] == 4003 for _, c in _)


def test_an_idle_running_game_is_closed_after_the_play_ttl(env, monkeypatch):
    """Zaxira: taymerlar o'yinni o'ynatib turadi, lekin xona uzoq vaqt umuman faol bo'lmasa (qotib qolgan) — yopiladi."""
    monkeypatch.setattr(config, "SILKROAD_PLAY_TTL", 300.0)
    room, players = env.started(2, rounds=60)
    env.hub._sweep()
    assert room.code in env.hub.rooms
    room.activity = env.clock.now() - 301
    env.hub._sweep()
    assert room.code not in env.hub.rooms and env.db.silkroad_load() == []
    assert all(c.closed and c.closed[0] == 4003 for _, c in players.values())


def test_per_user_socket_cap(env):
    uid = env.player("ali")["id"]
    assert all(env.hub.socket_opened(uid) for _ in range(silkroad.MAX_SOCKETS_PER_USER))
    assert env.hub.socket_opened(uid) is False
    env.hub.socket_closed(uid)
    assert env.hub.socket_opened(uid) is True


def test_closing_a_room_cancels_its_timers_and_tells_everyone(env):
    room, players = env.started(2)
    conns = [c for _, c in players.values()]
    env.hub.close_room(room.code, "closed")
    assert all(c.closed == (4003, "closed") and c.last("k") == {"r": "closed"} for c in conns)
    assert room.timer is not None                                                    # tutilgan taymer bekor qilingan (soxta soat navbatida)
    env.advance(60)
    assert room.code not in env.hub.rooms and env.db.silkroad_load() == []


def test_engine_errors_never_leave_the_state_half_applied(env):
    room, players = env.started(2)
    u, c = env.active(room, players)
    snap = json.dumps({k: v for k, v in room.state.items() if k != "bank"}, sort_keys=True)
    for bad in ("buy", "decline", "pay", "challenge", "upgrade", "end_turn", "continue", "roll"):
        env.hub.handle(c, "act", {"v": V, "seq": 0, "a": bad, "tile": 3}, u)
    assert json.dumps({k: v for k, v in room.state.items() if k != "bank"}, sort_keys=True) == snap
    assert set(env.errors(c)) <= {"phase", "upgrade"}


def test_the_engine_is_given_a_cryptographic_rng_in_production(tmp_path):
    db = Database(tmp_path / "x.db")
    hub = silkroad.SilkRoadHub(db, FakeClock())
    assert isinstance(hub.rng, random.SystemRandom)
    db.close()
    assert E.RiggedRng(random.Random(1)).randint(1, 6) in range(1, 7)
