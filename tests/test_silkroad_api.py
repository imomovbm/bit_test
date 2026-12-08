"""Ipak Yo'li: REST + haqiqiy WebSocket (aiohttp serveri bilan): rollar (talaba, o'qituvchi, mehmon), xona yaratish va kod bilan
qo'shilish, 3 o'yinchili o'yin, qayta ulanish, tomoshabin, tarmoq trafigida to'g'ri javob va zar erta yuborilmasligi, sessiya
tekshiruvi (bloklangan/chiqqan foydalanuvchi), boshqa saytdan ulanish, xabar hajmi va tezligi chegarasi, tarix, serverni
qayta ishga tushirish (xona va o'yin davom etadi).
"""
import asyncio
import json
import re

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app import config, silkroad
from app.keys import SILKROAD
from app.server import create_app

V = silkroad.PROTOCOL_VERSION
QUESTIONS = "\n++++\n".join(
    f"Savol matni {i}?\n====\n{'#' if i % 4 == 0 else ''}Variant A {i}\n====\n{'#' if i % 4 == 1 else ''}Variant B {i}\n"
    f"====\n{'#' if i % 4 == 2 else ''}Variant C {i}\n====\n{'#' if i % 4 == 3 else ''}Variant D {i}"
    for i in range(12)
)
SECRET = {"qi", "queue", "deck", "bank", "qpos", "dpos"}


def right(text: str) -> str:
    """Savol matnidan to'g'ri variant matnini topadi (sinov mavzusi qoidasi: savol i — 'ABCD'[i % 4])."""
    i = int(re.search(r"Savol matni (\d+)", text).group(1))
    return f"Variant {'ABCD'[i % 4]} {i}"


async def call(client, method, path, body=None):
    r = await client.request(method, path, json=body)
    try:
        data = await r.json()
    except Exception:
        data = None
    return r.status, data


class Player:
    """Bitta foydalanuvchi: HTTP mijoz + WebSocket; barcha kelgan kadrlar (xom) yig'iladi."""

    def __init__(self, client, login):
        self.client, self.login = client, login
        self.ws = None
        self.frames: list[str] = []
        self.state: dict = {}
        self.uid = None

    async def connect(self, code=None, watch=False, av=None):
        self.ws = await self.client.ws_connect("/ws/silkroad")
        if code:
            await self.send("watch" if watch else "join", v=V, code=code, **({"av": av} if av is not None else {}))
            await self.pump(lambda m: m["t"] in ("s", "e"))

    async def send(self, t, **d):
        await self.ws.send_str(json.dumps({"t": t, "d": d}))

    async def pump(self, until=None, timeout=5.0):
        """Kelgan xabarlarni o'qiydi: `until(msg)` rost bo'lguncha (yoki bo'sh navbat)."""
        async def inner():
            while True:
                msg = await self.ws.receive()
                if msg.type != aiohttp.WSMsgType.TEXT:
                    return {"t": "closed", "d": {"code": self.ws.close_code}}
                self.frames.append(msg.data)
                m = json.loads(msg.data)
                if m["t"] == "s":
                    self.state = m["d"]
                if until is None or until(m):
                    return m
        return await asyncio.wait_for(inner(), timeout)

    async def act(self, a, **kw):
        await self.send("act", v=V, seq=self.state["seq"], a=a, **kw)

    async def settle(self, pred, timeout=5.0):
        end = asyncio.get_event_loop().time() + timeout
        while not pred(self.state):
            await self.pump(lambda m: m["t"] == "s", timeout=max(0.05, end - asyncio.get_event_loop().time()))

    async def close(self):
        if self.ws is not None and not self.ws.closed:
            await self.ws.close()


async def boot(tmp_path, n=3, lan="http://192.168.1.20:8080", db="a.db"):
    server = TestServer(create_app(db_path=tmp_path / db, lan_url=lan))
    await server.start_server()
    owner = TestClient(server)
    await owner.start_server()
    assert (await call(owner, "POST", "/api/auth/register", {"login": "admin", "password": "1234"}))[0] == 200
    status, data = await call(owner, "POST", "/api/admin/topics", {"name": "Informatika", "content": QUESTIONS})
    assert status == 201
    tid = data["topic"]["id"]
    people = []
    for login in ("talaba", "vali", "olim", "bek")[:n]:
        c = TestClient(server)
        await c.start_server()
        assert (await call(c, "POST", "/api/auth/register", {"login": login, "password": "1234"}))[0] == 200
        people.append(Player(c, login))
    return server, owner, tid, people


@pytest.fixture
def quick_timers(monkeypatch):
    monkeypatch.setattr(config, "SILKROAD_QTIME_MIN", 1)
    monkeypatch.setattr(config, "SILKROAD_AFK_GRACE", 0.2)


def run(coro):
    return asyncio.run(coro)


# ============================================================== rollar va xona yaratish
def test_roles_rest_and_room_lifecycle(tmp_path):
    run(_roles(tmp_path))


async def _roles(tmp_path):
    server, owner, tid, people = await boot(tmp_path)
    guest = TestClient(server)
    await guest.start_server()
    talaba, vali, olim = people
    try:
        # mehmon: hamma REST — 401, WebSocket — 4401
        for method, path, body in (("GET", "/api/silkroad/info", None), ("POST", "/api/silkroad/rooms", {"topics": [tid]}),
                                   ("GET", "/api/silkroad/rooms", None), ("GET", "/api/silkroad/rooms/AAAAAA", None),
                                   ("POST", "/api/silkroad/quick", {}), ("GET", "/api/silkroad/history", None),
                                   ("GET", "/api/silkroad/hosted", None), ("GET", "/api/silkroad/history/1/missed", None)):
            assert (await call(guest, method, path, body))[0] == 401, path
        ws = await guest.ws_connect("/ws/silkroad")
        assert (await ws.receive()).type == aiohttp.WSMsgType.CLOSE and ws.close_code == 4401
        # talaba (oddiy foydalanuvchi) ham o'ynaydi: Games panelidagi o'qituvchi huquqi shart emas
        me = (await call(talaba.client, "GET", "/api/auth/me"))[1]["user"]
        assert me["isTeacher"] is False and me["silkroad"] == config.SILKROAD_NAME_UZ
        status, info = await call(talaba.client, "GET", "/api/silkroad/info")
        assert status == 200 and info["name"] == "Silk Road" and info["nameUz"] == "Ipak Yoʻli" and info["myRoom"] is None
        assert [t["id"] for t in info["topics"]] == [tid] and info["limits"]["players"] == [2, 4] and info["testHooks"] is False
        # xona yaratish: tekshiruvlar
        for bad in ({}, {"topics": [999]}, {"topics": [tid], "players": 9}, {"topics": [tid], "q_secs": 1}, {"topics": [tid], "coins": "ko'p"}):
            status, data = await call(talaba.client, "POST", "/api/silkroad/rooms", bad)
            assert status == 400 and data["error"], bad
        status, data = await call(talaba.client, "POST", "/api/silkroad/rooms", {"topics": [tid], "rounds": 1})
        assert status == 201
        room = data["room"]
        assert re.fullmatch(r"[A-Z2-9]{6}", room["code"]) and room["joinUrl"].endswith(f"/#/silkroad/{room['code']}")
        assert room["settings"]["rounds"] == 1 and room["max"] == 4 and room["host"] == "talaba"
        # egasi o'z xonasida o'tiradi: yana yaratolmaydi
        assert (await call(talaba.client, "POST", "/api/silkroad/rooms", {"topics": [tid]}))[0] == 409
        assert (await call(talaba.client, "GET", "/api/silkroad/info"))[1]["myRoom"]["code"] == room["code"]
        # boshqa foydalanuvchi xonani ko'radi (ochiq ro'yxat va kod bo'yicha)
        status, data = await call(vali.client, "GET", "/api/silkroad/rooms")
        assert status == 200 and [r["code"] for r in data["rooms"]] == [room["code"]]
        status, data = await call(vali.client, "GET", f"/api/silkroad/rooms/{room['code'].lower()}")
        assert status == 200 and data["room"]["seats"] == [{"nick": "talaba", "av": data["room"]["seats"][0]["av"]}]
        assert (await call(vali.client, "GET", "/api/silkroad/rooms/ZZZZZZ"))[0] == 404
        # tezkor qo'shilish: shu mavzudagi ochiq xonaga
        status, data = await call(vali.client, "POST", "/api/silkroad/quick", {"topicId": tid})
        assert status == 200 and data["room"]["code"] == room["code"] and data["room"]["players"] == 2
        assert (await call(vali.client, "POST", "/api/silkroad/quick", {"topicId": tid}))[0] == 409
        assert (await call(olim.client, "POST", "/api/silkroad/quick", {"topicId": "x"}))[0] == 400
        # o'qituvchi ham xona yaratadi va tomoshabin bo'ladi (rol berish)
        assert (await call(owner, "POST", "/api/silkroad/rooms", {"topics": [tid], "public": False}))[0] == 201
        assert (await call(owner, "GET", "/api/silkroad/rooms"))[1]["rooms"][0]["code"] == room["code"]        # yopiq xona ro'yxatda yo'q
    finally:
        await server.close()


# ============================================================== haqiqiy o'yin
def test_three_player_game_over_real_websockets_with_leak_checks_and_history(tmp_path, quick_timers):
    run(_game(tmp_path))


async def _game(tmp_path):
    server, owner, tid, (talaba, vali, olim) = await boot(tmp_path)
    try:
        status, data = await call(talaba.client, "POST", "/api/silkroad/rooms", {"topics": [tid], "rounds": 2, "q_secs": 10})
        assert status == 201
        code = data["room"]["code"]
        assert (await call(vali.client, "POST", "/api/silkroad/quick", {"topicId": tid}))[0] == 200
        assert (await call(olim.client, "POST", "/api/silkroad/quick", {"topicId": tid}))[0] == 200
        players = [talaba, vali, olim]
        for p in players:
            await p.connect(code)
        assert all(len(p.state["seats"]) == 3 for p in players) and len(talaba.state["board"]["tiles"]) == 28
        # kod noto'g'ri bo'lsa — xato; boshqa xonaga qo'shilgan foydalanuvchi sifatida
        await vali.send("sync", c=7)
        assert (await vali.pump(lambda m: m["t"] == "sync"))["d"]["c"] == 7
        # faqat ega boshlaydi
        await vali.send("start")
        assert (await vali.pump(lambda m: m["t"] == "e"))["d"]["c"] == "host"
        await talaba.send("start")
        for p in players:
            await p.settle(lambda s: s.get("status") == "playing")
        # --- o'yin: har bir navbat egasi to'g'ri javob beradi, zar tashlaydi, qarorlar qabul qilinadi
        byuid = {}
        for p in players:
            byuid[p.state["you"]["id"]] = p
        turns = 0
        guard = 0
        while talaba.state["status"] != "ended" and guard < 400:
            guard += 1
            g = talaba.state["game"]
            actor = byuid[g["players"][g["turn"]]["id"]]
            ph = g["phase"]
            if ph == "question":
                q = actor.state["game"]["q"]
                correct = turns % 3 != 2                      # har uchinchi navbatda xato (reveal ham sinaladi)
                want = right(q["text"])
                choice = next(i for i, o in enumerate(q["opts"]) if (o == want) == correct and i not in q["gone"])
                turns += 1
                await actor.act("answer", choice=choice)
            elif ph == "roll":
                await actor.act("roll")
            else:
                await actor.act({"buy": "buy", "rent": "challenge", "manage": "end_turn"}.get(ph, "continue"))
            for p in players:
                await p.pump(lambda m: m["t"] == "s")
                if p.state["seq"] < actor.state["seq"]:
                    await p.settle(lambda s, n=actor.state["seq"]: s["seq"] >= n)
        assert talaba.state["status"] == "ended" and talaba.state["game"]["phase"] == "over"
        res = talaba.state["game"]["result"]
        assert res["reason"] == "rounds" and res["rounds"] == 2
        # --- tarmoq trafigi: hech qayerda sir yo'q, zar tashlanmaguncha yo'q
        for p in players:
            for raw in p.frames:
                m = json.loads(raw)
                if m["t"] != "s":
                    continue
                d = m["d"]
                assert not SECRET & set(_keys(d)), raw
                g = d.get("game")
                if g and g["phase"] == "question":
                    assert "correct" not in g["q"]
                    if g["q"]["purpose"] in ("turn", "jail"):         # navbat savoli: zar hali tashlanmagan
                        assert "dice" not in g["ctx"]
                if g and g["phase"] == "roll":
                    assert "dice" not in g["ctx"]
        # --- hisobot: har kim o'z xatolarini to'liq oladi, boshqalarniki yo'q
        for p in players:
            report = p.state["report"]["missed"]
            mine = next(r for r in p.state["game"]["result"]["players"] if r["id"] == p.state["you"]["id"])
            assert len(report) == len(mine["missed"]) and all(right(x["text"]) == x["ans"] for x in report)
            assert all(("missed" in r) == (r["id"] == p.state["you"]["id"]) for r in p.state["game"]["result"]["players"])
        # --- tarix: o'zi uchun, xona egasi uchun, sonlar bilan
        status, hist = await call(vali.client, "GET", "/api/silkroad/history")
        assert status == 200 and len(hist["games"]) == 1 and hist["games"][0]["topics"] == ["Informatika"]
        assert sorted(r["place"] for r in hist["games"][0]["results"]) == [1, 2, 3]
        status, hosted = await call(talaba.client, "GET", "/api/silkroad/hosted")
        assert status == 200 and len(hosted["games"]) == 1 and {r["login"] for r in hosted["games"][0]["results"]} == {"talaba", "vali", "olim"}
        assert (await call(vali.client, "GET", "/api/silkroad/hosted"))[1]["games"] == []        # egasi bo'lmaganga — bo'sh
        gid = hist["games"][0]["id"]
        status, missed = await call(vali.client, "GET", f"/api/silkroad/history/{gid}/missed")
        assert status == 200 and all(right(x["text"]) == x["ans"] for x in missed["missed"])
        assert (await call(vali.client, "GET", "/api/silkroad/history/99999/missed"))[0] == 404
        # xona hisobotdan keyin yangi xona ochishga xalaqit bermaydi
        assert (await call(vali.client, "POST", "/api/silkroad/rooms", {"topics": [tid]}))[0] == 201
    finally:
        for p in (talaba, vali, olim):
            await p.close()
        await server.close()


def _keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from _keys(v)


# ============================================================== sessiya, tarmoq himoyasi, chegaralar
def test_session_origin_size_and_flood_protection(tmp_path, quick_timers, monkeypatch):
    monkeypatch.setattr(config, "WS_SILKROAD_FLOOD_LIMIT", 8)
    run(_protection(tmp_path))


async def _protection(tmp_path):
    server, owner, tid, (talaba, vali, olim) = await boot(tmp_path)
    try:
        status, data = await call(talaba.client, "POST", "/api/silkroad/rooms", {"topics": [tid]})
        code = data["room"]["code"]
        # boshqa saytdan WebSocket ochish — rad etiladi (Origin tekshiruvi)
        with pytest.raises(aiohttp.WSServerHandshakeError) as e:
            await talaba.client.ws_connect("/ws/silkroad", headers={"Origin": "http://evil.example"})
        assert e.value.status == 403
        # xabar hajmi: 2 KB dan katta xabar ulanishni uzadi
        await talaba.connect(code)
        await talaba.ws.send_str(json.dumps({"t": "ping", "d": {"x": "a" * 4000}}))
        assert (await talaba.pump()) ["t"] == "closed"
        # tezlik: 10 soniyada 8 tadan ko'p xabar — 4008
        await vali.connect()
        for _ in range(12):
            await vali.send("ping")
        assert (await vali.pump(lambda m: m["t"] == "closed"))["d"]["code"] == 4008
        # noma'lum xabar turi va buzilgan JSON ulanishni uzmaydi
        await olim.connect()
        await olim.ws.send_str("{bu json emas")
        await olim.ws.send_str(json.dumps({"t": ["join"], "d": {}}))              # ro'yxat — xato bermasligi kerak
        await olim.ws.send_str(json.dumps({"t": "hack", "d": {}}))
        await olim.send("sync", c=1)
        assert (await olim.pump(lambda m: m["t"] == "sync"))["d"]["c"] == 1
        # bloklangan foydalanuvchi: keyingi xabarda 4401
        await olim.send("join", v=V, code=code)
        await olim.pump(lambda m: m["t"] == "s")
        assert (await call(owner, "PATCH", "/api/admin/users/4", {"blocked": True}))[0] == 200
        await olim.send("ping")
        assert (await olim.pump(lambda m: m["t"] == "closed"))["d"]["code"] == 4401
        # chiqib ketgan (sessiyasi o'chgan) foydalanuvchi ham
        await vali.close()
        vali2 = Player(vali.client, "vali")
        await vali2.connect(code)
        assert vali2.state["code"] == code
        assert (await call(vali.client, "POST", "/api/auth/logout"))[0] == 200
        await vali2.send("ping")
        assert (await vali2.pump(lambda m: m["t"] == "closed"))["d"]["code"] == 4401
        await vali2.close()
    finally:
        for p in (talaba, vali, olim):
            await p.close()
        await server.close()


def test_a_teacher_can_watch_and_the_newest_connection_wins_over_real_sockets(tmp_path, quick_timers):
    run(_watch(tmp_path))


async def _watch(tmp_path):
    server, owner, tid, (talaba, vali) = await boot(tmp_path, n=2)
    obs = Player(owner, "admin")
    try:
        status, data = await call(talaba.client, "POST", "/api/silkroad/rooms", {"topics": [tid]})
        code = data["room"]["code"]
        await call(vali.client, "POST", "/api/silkroad/quick", {"topicId": tid})
        await talaba.connect(code)
        await vali.connect(code)
        await talaba.send("start")
        await vali.settle(lambda s: s.get("status") == "playing")
        # o'qituvchi/admin tomoshabin: o'yinchi emas, hech narsa qila olmaydi
        await obs.connect(code, watch=True)
        assert obs.state["you"]["spec"] is True and obs.state["game"]["phase"] == "question" and "correct" not in obs.state["game"]["q"]
        await obs.send("act", v=V, seq=0, a="answer", choice=0)
        assert (await obs.pump(lambda m: m["t"] == "e"))["d"]["c"] == "forbidden"
        # talaba tomoshabin bo'la olmaydi
        s2 = Player(vali.client, "vali")
        await s2.connect()
        await s2.send("watch", v=V, code=code)
        # (vali o'yinchi sifatida o'tiribdi: watch faqat o'qituvchi/admin uchun)
        assert (await s2.pump(lambda m: m["t"] == "e"))["d"]["c"] == "forbidden"
        await s2.close()
        # eng yangi ulanish g'olib: ikkinchi qurilma birinchisini 4001 bilan uzadi
        second = Player(vali.client, "vali")
        await second.connect(code)
        assert (await vali.pump(lambda m: m["t"] == "closed"))["d"]["code"] == 4001
        assert second.state["you"]["seat"] == vali.state["you"]["seat"] and second.state["seq"] == vali.state["seq"]
        await second.close()
    finally:
        for p in (talaba, vali, obs):
            await p.close()
        await server.close()


def test_wrong_room_codes_are_rate_limited_over_rest_too(tmp_path, monkeypatch):
    run(_codes(tmp_path, monkeypatch))


async def _codes(tmp_path, monkeypatch):
    server, owner, tid, (talaba,) = await boot(tmp_path, n=1)
    try:
        monkeypatch.setattr(server.app[SILKROAD], "failed", silkroad.RateLimiter(limit=3, window=300))
        for _ in range(3):
            assert (await call(talaba.client, "GET", "/api/silkroad/rooms/AAAAAA"))[0] == 404
        assert (await call(talaba.client, "GET", "/api/silkroad/rooms/AAAAAA"))[0] == 429
    finally:
        await server.close()


# ============================================================== server qayta ishga tushadi
def test_a_running_game_survives_a_server_restart(tmp_path, quick_timers):
    run(_restart(tmp_path))


async def _restart(tmp_path):
    server, owner, tid, (talaba, vali) = await boot(tmp_path, n=2, db="r.db")
    try:
        status, data = await call(talaba.client, "POST", "/api/silkroad/rooms", {"topics": [tid], "rounds": 5})
        code = data["room"]["code"]
        await call(vali.client, "POST", "/api/silkroad/quick", {"topicId": tid})
        await talaba.connect(code)
        await vali.connect(code)
        await talaba.send("start")
        await talaba.settle(lambda s: s.get("status") == "playing")
        await vali.settle(lambda s: s.get("status") == "playing")
        actor = talaba if talaba.state["game"]["players"][talaba.state["game"]["turn"]]["id"] == talaba.state["you"]["id"] else vali
        q = actor.state["game"]["q"]
        await actor.act("answer", choice=q["opts"].index(right(q["text"])))
        await actor.settle(lambda s: s["game"]["phase"] == "roll")
        before = {k: v for k, v in actor.state["game"].items() if k not in ("timer",)}
        seq = actor.state["seq"]
        await server.close()                                                   # to'xtash: xona va o'yin diskka yoziladi
        assert (await talaba.pump(lambda m: m["t"] == "closed"))["t"] == "closed"        # server to'xtadi: ulanish uziladi
    finally:
        await talaba.close()
        await vali.close()
    # --- yangi jarayon: o'sha baza
    server2 = TestServer(create_app(db_path=tmp_path / "r.db", lan_url="http://192.168.1.20:8080"))
    await server2.start_server()
    try:
        restored = server2.app[SILKROAD].rooms[code]
        assert restored.status == "playing" and restored.state["step"] == seq
        for p in (talaba, vali):
            p.client = TestClient(server2)
            await p.client.start_server()
            assert (await call(p.client, "POST", "/api/auth/login", {"login": p.login, "password": "1234"}))[0] == 200
            p.frames.clear()
            await p.connect(code)
        assert talaba.state["seq"] == seq and talaba.state["game"]["phase"] == "roll"
        for k in ("players", "owner", "level", "round", "turn"):
            assert talaba.state["game"][k] == before[k], k
        actor2 = talaba if talaba.state["game"]["players"][talaba.state["game"]["turn"]]["id"] == talaba.state["you"]["id"] else vali
        await actor2.act("roll")                                               # o'yin davom etadi
        await actor2.settle(lambda s: s["seq"] == seq + 1)
        assert actor2.state["seq"] == seq + 1 and any(e["e"] == "roll" for e in actor2.state["ev"])
    finally:
        await talaba.client.close()
        await vali.client.close()
        await talaba.close()
        await vali.close()
        await server2.close()
