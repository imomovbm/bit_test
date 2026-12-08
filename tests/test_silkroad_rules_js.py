"""Ipak Yo'li: mijozdagi «oldindan ko'rsatish» (static/js/silkroad/rules.js) serverdagi qoidalar bilan bir xil raqam beradi.

Qoidalarning o'zi (ijara, hudud, bekat, daraja) faqat serverda; mijoz taxta tavsifidan (`board_payload()`) faqat ko'rsatish uchun
hisoblaydi (sotib olish oynasidagi «ijara bo'ladi», yaxshilash oynasidagi «keyingi ijara»). Bu test ikki hisobni solishtiradi:
tasodifiy egalik/daraja holatlarida dvigatelning `rent_of` / `upgradable` natijasi va Node'da ishga tushirilgan rules.js natijasi
bir xil bo'lishi shart — qoida o'zgarsa va mijoz unutilsa, shu test yiqiladi. Node bo'lmasa o'tkazib yuboriladi."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

from app import silkroad as SR
from app import silkroad_data as D
from app import silkroad_engine as E
from app import silkroad_settings as S

ROOT = Path(__file__).resolve().parent.parent
RULES = (ROOT / "static/js/silkroad/rules.js").as_uri()
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node o'rnatilmagan")

BANK = [{"id": 1 + i, "text": f"Savol {i}?", "options": ["A", "B", "C", "D"], "correct": i % 4} for i in range(8)]

SCRIPT = f"""
import fs from 'node:fs';
import {{ rentFor, rentIfBought, upgradeRows, ownsRegion }} from {json.dumps(RULES)};
const {{ board, cases }} = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = cases.map((c) => {{
  const game = {{ owner: c.owner, level: c.level, ctx: {{ upgradable: c.upgradable }} }};
  const rent = {{}}, ifBought = {{}}, region = {{}};
  board.tiles.forEach((t, i) => {{
    if (c.owner[i] !== null) {{
      rent[i] = rentFor(board, game, i, c.owner[i]);
      region[i] = ownsRegion(board, game, i, c.owner[i]);
    }} else if (t.k === 'city' || t.k === 'station') ifBought[i] = rentIfBought(board, game, i, c.seat);
  }});
  return {{ rent, ifBought, region, rows: upgradeRows(board, game, c.seat) }};
}});
process.stdout.write(JSON.stringify(out));
"""


def random_state(rng: random.Random):
    s, _ = E.new_game([{"id": 10 + i, "nick": f"p{i}", "av": i} for i in range(3)], BANK, S.engine_settings({**S.room_defaults(), "topics": [1]}, 3), rng)
    mode = rng.choice(["sparse", "dense", "regions", "stations"])
    for i in D.PROPERTIES:
        chance = {"sparse": 0.25, "dense": 0.85, "regions": 0.6, "stations": 0.6}[mode]
        if rng.random() < chance:
            s["owner"][i] = rng.randrange(3)
    if mode == "regions":                              # ba'zi hududlarni to'liq bir egaga beramiz (monopoliya)
        for tiles in D.REGION_TILES.values():
            if rng.random() < 0.5:
                owner = rng.randrange(3)
                for i in tiles:
                    s["owner"][i] = owner
    if mode == "stations":
        owner = rng.randrange(3)
        for i in D.STATIONS:
            if rng.random() < 0.7:
                s["owner"][i] = owner
    for i in D.CITIES:
        s["level"][i] = rng.randrange(D.MAX_LEVEL + 1) if s["owner"][i] is not None else 0
    for p in s["players"]:
        p["coins"] = rng.choice([0, 30, 120, 400, 5000])
    return s


def expected(s: dict, seat: int) -> dict:
    rent, if_bought, region = {}, {}, {}
    for i in D.PROPERTIES:
        owner = s["owner"][i]
        if owner is not None:
            rent[str(i)] = E.rent_of(s, i)
            region[str(i)] = D.TILES[i]["k"] == "city" and all(s["owner"][j] == owner for j in D.REGION_TILES[D.TILES[i]["region"]])
        else:
            hypo = {**s, "owner": list(s["owner"]), "level": list(s["level"])}
            hypo["owner"][i], hypo["level"][i] = seat, 0
            if_bought[str(i)] = E.rent_of(hypo, i)
    rows = []
    for i in E.upgradable(s, seat):
        up = {**s, "level": list(s["level"])}
        up["level"][i] += 1
        rows.append({"tile": i, "level": s["level"][i], "next": s["level"][i] + 1, "cost": D.TILES[i]["upg"],
                     "rent": E.rent_of(s, i), "nextRent": E.rent_of(up, i)})
    return {"rent": rent, "ifBought": if_bought, "region": region, "rows": rows}


def run_node(board: dict, cases: list[dict]) -> list[dict]:
    proc = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT], input=json.dumps({"board": board, "cases": cases}),
                          capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def test_client_previews_match_the_engine_on_random_states():
    rng = random.Random(20260507)
    board = SR.board_payload()
    cases, want = [], []
    for _ in range(150):
        s = random_state(rng)
        seat = rng.randrange(3)
        cases.append({"owner": s["owner"], "level": s["level"], "seat": seat, "upgradable": E.upgradable(s, seat)})
        want.append(expected(s, seat))
    got = run_node(board, cases)
    assert len(got) == len(want)
    for k, (g, w) in enumerate(zip(got, want)):
        assert g == w, f"holat #{k}: {cases[k]}"


def test_random_states_cover_every_rule_the_client_previews():
    """Tasodifiy holatlar kerakli qoidalarni haqiqatan qamrab oladi (bo'sh o'tadigan test bo'lib qolmasin)."""
    rng = random.Random(20260507)
    seen = {"monopoly": 0, "stations2+": 0, "level>0": 0, "upgrade_rows": 0, "if_bought_monopoly": 0}
    for _ in range(150):
        s = random_state(rng)
        seat = rng.randrange(3)
        w = expected(s, seat)
        seen["monopoly"] += any(w["region"].values())
        seen["stations2+"] += any(max(sum(1 for j in D.STATIONS if s["owner"][j] == o) for o in range(3)) >= 2 for _ in [0])
        seen["level>0"] += any(s["level"][i] > 0 for i in D.CITIES)
        seen["upgrade_rows"] += bool(w["rows"])
        for i in D.CITIES:
            if s["owner"][i] is None and all(s["owner"][j] in (None, seat) for j in D.REGION_TILES[D.TILES[i]["region"]]) \
                    and all(s["owner"][j] == seat for j in D.REGION_TILES[D.TILES[i]["region"]] if j != i):
                seen["if_bought_monopoly"] += 1
                break
    assert all(v >= 5 for v in seen.values()), seen


def test_describe_event_covers_every_event_the_engine_emits():
    """Dvigatel chiqaradigan har bir hodisa turi uchun jurnal matni bor yoki hodisa ataylab yozilmaydi (hisob-kitob/ichki)."""
    node = r"""
    import fs from 'node:fs';
    import { describeEvent } from %s;
    import { T } from %s;
    const { events, board } = JSON.parse(fs.readFileSync(0, 'utf8'));
    const nick = (p) => 'O' + p;
    const missing = [];
    for (const e of events) {
      let text;
      try { text = describeEvent(e, { T, board, nick }); } catch (err) { missing.push(e.e + ': ' + err.message); continue; }
      if (text === null && !['coins', 'ask', 'luck_skip'].includes(e.e)) missing.push(e.e + ': matn yoʻq');
      if (typeof text === 'string' && /undefined|null|NaN|\[object/.test(text)) missing.push(e.e + ': ' + text);
    }
    process.stdout.write(JSON.stringify(missing));
    """ % (json.dumps(RULES), json.dumps((ROOT / "static/js/silkroad/text.js").as_uri()))
    # bot o'yinlaridan hodisalarni yig'amiz (dvigatelni to'g'ridan-to'g'ri yuritamiz); bir qismida AFK o'tkazish va chiqib ketish ham bor
    from app import silkroad_bots as B
    events: list[dict] = []
    for seed in range(1, 25):
        rng = random.Random(seed)
        bots = [B.Bot(accuracy=a, strategy=st) for a, st in zip((0.9, 0.45, 0.25), rng.sample(sorted(B.STRATEGIES), 3))]
        s, ev = E.new_game([{"id": i, "nick": f"bot{i}", "av": i} for i in range(3)], B.make_bank(), B.sim_settings(rounds=12 + seed % 8), rng)
        events += ev
        afk, leave = seed % 3 == 0, seed % 5 == 0
        for n in range(6000):
            if s["phase"] == "over":
                break
            if afk and n >= 30 and s["phase"] == "question" and s["q"]["purpose"] in ("turn", "jail"):
                afk = False
                events += E.step(s, {"type": "skip_turn", "sys": True}, rng)               # AFK: navbat o'tkazildi
                continue
            if leave and n >= 60 and sum(p["alive"] for p in s["players"]) > 2:
                leave = False
                events += E.step(s, {"type": "leave", "sys": True, "seat": next(i for i, p in enumerate(s["players"]) if p["alive"])}, rng)
                continue
            events += E.step(s, bots[s["players"][s["turn"]]["id"]].choose(s, rng), rng)
    kinds = {e["e"] for e in events}
    assert kinds >= {"turn", "answer", "roll", "land", "coins", "bought", "rent", "salary", "streak", "jail", "over", "skip", "out"}, sorted(kinds)
    proc = subprocess.run([NODE, "--input-type=module", "-e", node], input=json.dumps({"events": events, "board": SR.board_payload()}),
                          capture_output=True, text=True, timeout=60, check=False)
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == []
