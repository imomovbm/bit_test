"""Ipak Yo'li dvigateli (app/silkroad_engine.py): har bir qoida — urug'li tasodif va belgilangan zar bilan.

Tekshiriladi: savol -> zar (to'g'ri javobsiz zar tashlab bo'lmaydi, ikki marta ham), xato/vaqt tugashi = zar yo'q, zindon va
3 xatodan keyin ozod bo'lish, ketma-ketlik bonusi, rahm qoidasi (50/50), maslahat, sotib olish, ijara va «ijara savoli»,
yaxshilash (faqat to'g'ri javob bilan), hudud bonusi, bekatlar, bankrotlik, raund chegarasi va sof boylik tenglik qoidasi,
«Takrorlash» katagi (shu o'yinchining xato savollari), omad kartalari, AFK va tark etish, sofligi va sirlar (to'g'ri javob).
"""
import copy
import json
import random

import pytest

from app import silkroad_data as D
from app import silkroad_engine as E
from app import silkroad_settings as S

BANK = [{"id": 100 + i, "text": f"Savol {i}?", "options": [f"A{i}", f"B{i}", f"C{i}", f"D{i}"], "correct": i % 4} for i in range(40)]
NUKUS, MOYNOQ, TOSHKENT, TERMIZ = 3, 1, 27, 20


def settings(**over):
    """Sinov sozlamalari: config standartlari, lekin o'rin bo'yicha qo'shimcha tanga yo'q (hamma bir xil boshlaydi)."""
    s = S.engine_settings({**S.room_defaults(), "topics": [1]}, 3)
    s["seat_bonus"] = 0
    s.update(over)
    return s


ST = settings()
START, SALARY = ST["coins"], ST["salary"]
STREAK_STEP, STREAK_CAP = ST["streak_step"], ST["streak_cap"]
N_PRICE, N_RENT, N_UPG = (D.TILES[NUKUS][k] for k in ("price", "rent", "upg"))     # Nukus
T_PRICE = D.TILES[TOSHKENT]["price"]
TAX, REST_BONUS, REVIEW_BONUS, FACT_BONUS = (next(t["n"] for t in D.TILES if t["k"] == k) for k in ("tax", "rest", "review", "fact"))


class Game:
    """Sinov yordamchisi: holat, zar belgilanadigan rng va amallar (holat joyida o'zgartirilishi mumkin — sinov sharti)."""

    def __init__(self, n=3, seed=1, bank=BANK, **over):
        self.rng = E.RiggedRng(random.Random(seed))
        self.s, self.ev = E.new_game([{"id": 10 + i, "nick": f"p{i}", "av": i} for i in range(n)], bank, settings(**over), self.rng)

    @property
    def p(self):
        return self.s["players"][self.s["turn"]]

    @property
    def seat(self):
        return self.s["turn"]

    @property
    def phase(self):
        return self.s["phase"]

    def other(self, k=1):
        return (self.seat + k) % len(self.s["players"])

    def do(self, type, seat=None, **kw):
        action = {"type": type, "seat": self.seat if seat is None else seat, **kw}
        self.s, self.ev = E.apply_action(self.s, action, self.rng)
        return self.ev

    def sys(self, type, **kw):
        self.s, self.ev = E.apply_action(self.s, {"type": type, "sys": True, **kw}, self.rng)
        return self.ev

    def answer(self, ok=True):
        q = self.s["q"]
        choice = q["correct"] if ok else next(i for i in range(len(q["opts"])) if i != q["correct"] and i not in q["gone"])
        return self.do("answer", choice=choice)

    def roll(self, *dice):
        self.rng.dice += list(dice)
        return self.do("roll")

    def ready(self, *dice):
        """To'g'ri javob + zar: navbat egasi belgilangan zar bilan yuradi."""
        self.answer(True)
        return self.roll(*dice)

    def skip_turn(self):
        """Joriy navbatni xato javob bilan o'tkazib yuboradi (reveal -> keyingi o'yinchi)."""
        self.answer(False)
        if self.phase == "reveal":
            self.do("continue")

    def until(self, seat):
        guard = 0
        while self.seat != seat or self.phase != "question":
            if self.phase == "question":
                self.skip_turn()
            else:
                self.do("continue")
            guard += 1
            assert guard < 100 and self.phase != "over"

    def coins(self):
        return [p["coins"] for p in self.s["players"]]


def coin_events(ev):
    out = {}
    for e in ev:
        if e["e"] == "coins":
            out[e["p"]] = out.get(e["p"], 0) + e["n"]
    return out


# ============================================================== boshlanish va tuzilish
def test_board_data_is_consistent():
    assert D.check_board() == []
    assert D.NTILES == 28 and len(D.CARDS) == 16 and len(D.STATIONS) == 4 and len(D.REGIONS) == 7


@pytest.mark.parametrize("n", [2, 3, 4])
def test_new_game_starts_with_a_question_for_the_first_seat(n):
    g = Game(n)
    assert g.phase == "question" and g.s["q"]["purpose"] == "turn" and g.seat == 0 and g.s["round"] == 1
    assert [p["coins"] for p in g.s["players"]] == [START] * n and all(p["pos"] == 0 and not p["jail"] for p in g.s["players"])
    assert g.s["ctx"].get("dice") is None and g.s["timer"] == {"kind": "question", "secs": 20}


def test_seat_order_is_shuffled_by_the_rng_and_reproducible():
    orders = {tuple(p["id"] for p in Game(4, seed=i).s["players"]) for i in range(30)}
    assert len(orders) > 6
    assert Game(4, seed=5).s["players"] == Game(4, seed=5).s["players"]


@pytest.mark.parametrize("players, bank", [(1, BANK), (5, BANK), (3, [])])
def test_new_game_rejects_bad_input(players, bank):
    with pytest.raises(E.EngineError):
        E.new_game([{"id": i, "nick": "x"} for i in range(players)], bank, settings(), random.Random(1))


def test_apply_action_is_pure_deterministic_and_json_safe():
    g = Game(3, seed=7)
    before = copy.deepcopy(g.s)
    a = {"type": "answer", "seat": 0, "choice": g.s["q"]["correct"]}
    s1, ev1 = E.apply_action(g.s, a, random.Random(9))
    assert g.s == before                                  # kirish holati o'zgarmaydi
    s2, ev2 = E.apply_action(g.s, a, random.Random(9))
    assert s1 == s2 and ev1 == ev2                        # bir xil urug' — bir xil natija
    assert s1["step"] == before["step"] + 1
    revived = json.loads(json.dumps(s1))                   # diskka yozilib tiklanadi
    s3, _ = E.apply_action(revived, {"type": "roll", "seat": 0}, E.RiggedRng(random.Random(3)))
    assert s3["phase"] != "roll"


def test_in_place_step_matches_the_pure_function():
    g = Game(3, seed=2)
    a = {"type": "answer", "seat": 0, "choice": g.s["q"]["correct"]}
    pure, ev = E.apply_action(g.s, a, random.Random(4))
    work = copy.deepcopy(g.s)
    ev2 = E.step(work, a, random.Random(4))
    assert work == pure and ev2 == ev


# ============================================================== savol -> zar
def test_roll_is_impossible_before_a_correct_answer_and_after_rolling():
    g = Game()
    with pytest.raises(E.EngineError) as e:
        g.do("roll")
    assert e.value.code == "phase" and g.phase == "question"
    g.answer(True)
    assert g.phase == "roll" and g.s["ctx"]["can_roll"] is True
    g.roll(2, 3)
    assert g.p["pos"] == 0 or g.phase != "roll"
    with pytest.raises(E.EngineError):                    # ikkinchi marta tashlab bo'lmaydi
        g.do("roll")


def test_roll_moves_by_the_dice_and_pays_no_salary_without_passing_start():
    g = Game()
    seat = g.seat
    g.ready(3, 4)
    p = g.s["players"][seat]
    assert p["pos"] == 7 and p["coins"] == START
    assert any(e["e"] == "roll" and e["dice"] == [3, 4] and e["from"] == 0 and e["to"] == 7 for e in g.ev)


def test_wrong_answer_means_no_roll_and_the_correct_answer_is_shown_then_next_turn():
    g = Game()
    seat = g.seat
    q = g.s["q"]
    g.answer(False)
    assert g.phase == "reveal" and g.s["reveal"]["ok"] is False and g.s["reveal"]["correct"] == q["correct"]
    assert g.s["reveal"]["opts"][q["correct"]] and g.p["pos"] == 0 and g.s["ctx"].get("can_roll") is not True
    with pytest.raises(E.EngineError):
        g.do("roll")
    assert g.s["players"][seat]["wrong"] == 1 and g.s["players"][seat]["streak"] == 0 and g.s["players"][seat]["missed"] == [q["qi"]]
    g.do("continue")
    assert g.phase == "question" and g.seat == 1 and g.s["players"][seat]["pos"] == 0


def test_timeout_counts_as_a_wrong_answer_then_reveal():
    g = Game()
    seat = g.seat
    g.sys("timeout")
    assert g.phase == "reveal" and g.s["reveal"]["to"] is True and g.s["reveal"]["picked"] is None
    assert g.s["players"][seat]["wrong"] == 1
    g.sys("timeout")                                       # ko'rsatish tugadi
    assert g.phase == "question" and g.seat != seat


def test_auto_roll_after_a_correct_answer_when_the_player_idles():
    g = Game()
    g.answer(True)
    g.rng.dice += [1, 2]
    g.sys("timeout")
    assert g.s["players"][0]["pos"] != 0 or g.phase != "roll"
    assert any(e["e"] == "roll" for e in g.ev)


def test_actions_are_validated_for_player_phase_and_form():
    g = Game()
    with pytest.raises(E.EngineError) as e:
        g.do("answer", seat=1, choice=0)
    assert e.value.code == "turn"
    for bad in (-1, 9, True, "0", None, 1.0):
        with pytest.raises(E.EngineError) as e:
            g.do("answer", choice=bad)
        assert e.value.code == "choice"
    for t in ("timeout", "skip_turn", "leave"):
        with pytest.raises(E.EngineError) as e:             # tizim amalini mijoz yubora olmaydi (sys bayrog'i yo'q)
            E.apply_action(g.s, {"type": t, "seat": 0}, g.rng)
        assert e.value.code == "forbidden"
    with pytest.raises(E.EngineError) as e:
        g.do("teleport")
    assert e.value.code == "bad"
    with pytest.raises(E.EngineError):
        g.do("buy")
    assert g.phase == "question" and g.s["step"] == 0     # xato amallar holatni o'zgartirmaydi


def test_every_accepted_action_advances_the_step_counter():
    g = Game()
    steps = [g.s["step"]]
    g.answer(True)
    steps.append(g.s["step"])
    g.roll(1, 1)
    steps.append(g.s["step"])
    assert steps == sorted(set(steps)) and steps[0] == 0


# ============================================================== savollar
def test_questions_do_not_repeat_until_the_pool_is_used_up():
    g = Game(3, bank=BANK[:12], rounds=60)
    seen = []
    for _ in range(12):
        seen.append(g.s["q"]["qi"])
        g.skip_turn()
    assert len(set(seen)) == 12
    assert g.s["q"]["qi"] in range(12)                     # havza tugagach qayta aralashtiriladi


def test_options_are_shuffled_and_long_questions_are_trimmed_to_four():
    long_q = {"id": 1, "text": "Uzun?", "options": [f"V{i}" for i in range(7)], "correct": 5}
    for seed in range(20):
        g = Game(2, seed=seed, bank=[long_q])
        q = g.s["q"]
        assert len(q["opts"]) == 4 and q["opts"][q["correct"]] == "V5"
    orders = {tuple(Game(2, seed=i, bank=BANK[:1]).s["q"]["opts"]) for i in range(30)}
    assert len(orders) > 3


def test_two_option_questions_work_and_have_no_hint_or_mercy():
    bank = [{"id": 1, "text": "To'g'rimi?", "options": ["Ha", "Yo'q"], "correct": 0}]
    g = Game(2, bank=bank)
    assert len(g.s["q"]["opts"]) == 2
    with pytest.raises(E.EngineError) as e:
        g.do("hint")
    assert e.value.code == "no_hint" and g.p["hints"] == 1


# ============================================================== bonus: ketma-ketlik, rahm, maslahat
def test_streak_bonus_grows_and_is_capped():
    g = Game()
    g.p["streak"] = 1                                      # bitta to'g'ri javob bor edi
    before = g.p["coins"]
    ev = g.answer(True)
    assert g.s["players"][0]["streak"] == 2 and g.s["players"][0]["coins"] == before + STREAK_STEP
    assert {"e": "streak", "p": 0, "n": 2, "bonus": STREAK_STEP} in ev
    g2 = Game()
    g2.p["streak"] = 9
    g2.answer(True)
    assert g2.s["players"][0]["coins"] == START + STREAK_CAP     # chegara (streak_cap)
    assert g2.s["players"][0]["best"] == 10
    g3 = Game()
    g3.answer(True)                                        # birinchi to'g'ri javob: bonus yo'q
    assert g3.s["players"][0]["coins"] == START


def test_streak_resets_on_a_wrong_answer():
    g = Game()
    g.p["streak"] = 5
    g.answer(False)
    assert g.s["players"][0]["streak"] == 0 and g.s["players"][0]["best"] == 0


def test_mercy_rule_makes_the_third_question_50_50_after_two_wrong_in_a_row():
    g = Game(2)
    me = g.seat
    g.skip_turn()                                          # 1-xato
    g.skip_turn()                                          # raqib
    assert g.s["q"]["mercy"] is False and g.s["q"]["gone"] == []
    g.skip_turn()                                          # 2-xato
    g.skip_turn()
    q = g.s["q"]
    assert g.seat == me and q["mercy"] is True and len(q["gone"]) == 2 and q["correct"] not in q["gone"]
    assert g.p["wrong_row"] == 2
    with pytest.raises(E.EngineError):
        g.do("answer", choice=q["gone"][0])                # olib tashlangan variantni tanlab bo'lmaydi
    g.answer(True)
    assert g.p["wrong_row"] == 0                           # to'g'ri javob ketma-ketlikni uzadi
    assert g.s["players"][me]["hints"] == 1                # rahm maslahatni sarflamaydi


def test_hint_removes_two_wrong_options_once_per_game():
    g = Game()
    q = g.s["q"]
    ev = g.do("hint")
    q2 = g.s["q"]
    assert {"e": "hint", "p": 0} in ev and len(q2["gone"]) == 2 and q["correct"] == q2["correct"] and q2["correct"] not in q2["gone"]
    assert g.p["hints"] == 0 and q2["hinted"] is True
    with pytest.raises(E.EngineError) as e:
        g.do("hint")
    assert e.value.code == "no_hint"
    g.answer(True)
    assert g.phase == "roll"
    g.roll(3, 4)                                           # 7: zindonga tashrif — omad kartasi yo'q
    g.until(0)
    with pytest.raises(E.EngineError):                     # keyingi savolda ham yo'q (o'yin uchun bitta)
        g.do("hint")


# ============================================================== sotib olish, ijara
def test_landing_on_an_unowned_city_offers_a_purchase_and_buying_works():
    g = Game()
    seat = g.seat
    g.ready(1, 2)
    assert g.phase == "buy" and g.s["ctx"]["offer"] == {"tile": NUKUS, "price": N_PRICE}
    ev = g.do("buy")
    assert g.s["owner"][NUKUS] == seat and g.s["players"][seat]["coins"] == START - N_PRICE
    assert {"e": "bought", "p": seat, "tile": NUKUS, "n": N_PRICE} in ev
    assert g.phase == "manage"                             # yangi shaharni darhol yaxshilash mumkin
    g.do("end_turn")
    assert g.phase == "question" and g.seat != seat


def test_buy_offer_can_be_declined_and_a_timeout_declines():
    g = Game()
    g.ready(1, 2)
    g.do("decline")
    assert g.s["owner"][NUKUS] is None and g.phase == "question"
    g2 = Game()
    seat = g2.seat
    g2.ready(1, 2)
    g2.sys("timeout")
    assert g2.s["owner"][NUKUS] is None and g2.s["players"][seat]["coins"] == START and g2.seat != seat


def test_no_offer_when_the_player_cannot_afford_the_city():
    g = Game(coins=N_PRICE - 1)
    seat = g.seat
    g.ready(1, 2)
    assert g.phase == "question" and g.seat != seat and g.s["owner"][NUKUS] is None
    assert any(e["e"] == "broke" for e in g.ev)


def test_passing_start_pays_the_salary_and_landing_on_it_too():
    g = Game()
    seat = g.seat
    g.p["pos"] = 26
    g.ready(3, 3)                                          # 26 + 6 = 32 -> 4 (bekat), Boshlanishdan o'tdi
    assert g.phase == "buy" and g.s["players"][seat]["pos"] == 4 and g.s["players"][seat]["coins"] == START + SALARY
    g.do("decline")
    g2 = Game()
    g2.p["pos"] = 24
    g2.ready(2, 2)                                         # aynan Boshlanishga tushish
    assert g2.s["players"][0]["pos"] == 0 and g2.s["players"][0]["coins"] == START + SALARY


def test_rent_goes_to_the_owner_and_a_timeout_pays_in_full():
    g = Game()
    seat, owner = g.seat, g.other()
    g.s["owner"][NUKUS] = owner
    g.ready(1, 2)
    assert g.phase == "rent" and g.s["ctx"]["rent"] == {"tile": NUKUS, "owner": owner, "amount": N_RENT, "half": N_RENT // 2}
    ev = g.do("pay")
    assert g.s["players"][seat]["coins"] == START - N_RENT and g.s["players"][owner]["coins"] == START + N_RENT
    assert coin_events(ev) == {seat: -N_RENT, owner: N_RENT}
    g2 = Game()
    seat2, owner2 = g2.seat, g2.other()
    g2.s["owner"][NUKUS] = owner2
    g2.ready(1, 2)
    g2.sys("timeout")
    assert g2.s["players"][seat2]["coins"] == START - N_RENT


@pytest.mark.parametrize("ok, paid", [(True, N_RENT // 2), (False, N_RENT)])
def test_rent_challenge_halves_the_rent_on_a_correct_answer_and_costs_nothing_extra_on_a_wrong_one(ok, paid):
    g = Game()
    seat, owner = g.seat, g.other()
    g.s["owner"][NUKUS] = owner
    g.ready(1, 2)
    g.do("challenge")
    assert g.phase == "question" and g.s["q"]["purpose"] == "rent"
    g.answer(ok)
    assert g.s["players"][seat]["coins"] == START - paid and g.s["players"][owner]["coins"] == START + paid
    if not ok:
        assert g.phase == "reveal" and g.s["reveal"]["ok"] is False
        g.do("continue")
    assert g.seat != seat


def test_landing_on_your_own_property_costs_nothing():
    g = Game()
    seat = g.seat
    g.s["owner"][NUKUS] = seat
    g.ready(1, 2)
    assert g.phase == "manage"                             # yaxshilash mumkin
    g.do("end_turn")
    assert g.coins()[seat] == START


# ============================================================== yaxshilash, hudud, bekat
def own(g, seat, *tiles):
    for t in tiles:
        g.s["owner"][t] = seat


def test_upgrade_needs_a_correct_answer_and_pays_the_cost():
    g = Game()
    seat = g.seat
    own(g, seat, NUKUS)
    g.ready(1, 2)
    assert g.phase == "manage" and g.s["ctx"]["upgrades_left"] == 1
    assert E.view(g.s, seat)["ctx"]["upgradable"] == [NUKUS]
    g.do("upgrade", tile=NUKUS)
    assert g.phase == "question" and g.s["q"]["purpose"] == "upgrade" and g.s["level"][NUKUS] == 0
    ev = g.answer(True)
    assert g.s["level"][NUKUS] == 1 and g.s["players"][seat]["coins"] == START - N_UPG
    assert {"e": "upgraded", "p": seat, "tile": NUKUS, "free": False} in ev
    assert g.seat != seat                                  # navbatda bitta urinish: tugadi


def test_wrong_answer_during_an_upgrade_costs_nothing_and_ends_the_attempt():
    g = Game()
    seat = g.seat
    own(g, seat, NUKUS)
    g.ready(1, 2)
    g.do("upgrade", tile=NUKUS)
    g.answer(False)
    assert g.s["level"][NUKUS] == 0 and g.s["players"][seat]["coins"] == START and g.phase == "reveal"
    g.do("continue")
    assert g.seat != seat and g.s["owner"][NUKUS] == seat


@pytest.mark.parametrize("bad", [{"tile": MOYNOQ}, {"tile": 4}, {"tile": 99}, {"tile": True}, {"tile": "3"}, {}])
def test_upgrade_of_something_that_is_not_yours_or_not_a_city_is_rejected(bad):
    g = Game()
    seat = g.seat
    own(g, seat, NUKUS)
    g.s["owner"][4] = seat                                 # bekat
    g.ready(1, 2)
    with pytest.raises(E.EngineError):
        g.do("upgrade", **bad)
    assert g.phase == "manage"


def test_upgrade_is_unavailable_without_coins_and_at_max_level():
    g = Game(coins=200)
    seat = g.seat
    own(g, seat, TOSHKENT)
    g.p["coins"] = 100                                     # yaxshilash 200
    g.p["pos"] = 24
    g.ready(1, 2)                                          # 27 — o'zining
    assert g.phase == "question" and g.seat != seat        # manage yo'q
    g2 = Game()
    seat2 = g2.seat
    own(g2, seat2, NUKUS)
    g2.s["level"][NUKUS] = D.MAX_LEVEL
    g2.ready(1, 2)
    assert g2.phase == "question" and g2.seat != seat2


def test_rent_rises_with_the_upgrade_level_and_a_full_region_doubles_the_base_rent():
    g = Game()
    mo_rent = D.TILES[MOYNOQ]["rent"]
    own(g, 1, NUKUS)
    assert E.rent_of(g.s, NUKUS) == N_RENT
    for level, mult in enumerate(D.RENT_MULT):
        g.s["level"][NUKUS] = level
        assert E.rent_of(g.s, NUKUS) == N_RENT * mult
    g.s["level"][NUKUS] = 0
    own(g, 1, MOYNOQ)                                      # Qoraqalpog'iston hududi to'liq bir egada
    assert E.rent_of(g.s, NUKUS) == N_RENT * D.MONOPOLY_MULT and E.rent_of(g.s, MOYNOQ) == mo_rent * D.MONOPOLY_MULT
    g.s["level"][NUKUS] = 2
    assert E.rent_of(g.s, NUKUS) == N_RENT * D.MONOPOLY_MULT * D.RENT_MULT[2]
    g.s["owner"][MOYNOQ] = 2                               # hudud bo'linsa — bonus yo'q
    assert E.rent_of(g.s, NUKUS) == N_RENT * D.RENT_MULT[2]


def test_station_rent_grows_with_the_number_owned():
    g = Game()
    for n, tiles in enumerate([(4,), (4, 11), (4, 11, 18), (4, 11, 18, 25)]):
        g.s["owner"] = [None] * D.NTILES
        own(g, 1, *tiles)
        assert E.rent_of(g.s, 4) == D.STATION_RENT[n]
    assert D.STATION_RENT == tuple(sorted(D.STATION_RENT))


# ============================================================== kataklar
def test_tax_and_rest_tiles():
    g = Game()
    seat = g.seat
    g.p["pos"] = 24
    g.ready(1, 1)                                          # 26: bozor yig'imi
    assert g.s["players"][seat]["coins"] == START - TAX
    g2 = Game()
    g2.p["pos"] = 10
    g2.ready(2, 2)                                         # 14: choyxona
    assert g2.s["players"][0]["coins"] == START + REST_BONUS


def test_go_to_jail_tile_sends_the_player_to_jail_and_ends_the_turn():
    g = Game()
    seat = g.seat
    g.p["pos"] = 18
    g.ready(1, 2)                                          # 21
    p = g.s["players"][seat]
    assert p["jail"] is True and p["pos"] == D.JAIL and g.seat != seat and g.phase == "question"


def test_jail_release_needs_a_correct_answer_and_rolls_immediately():
    g = Game()
    seat = g.seat
    g.p["pos"], g.p["jail"] = D.JAIL, True
    g.skip_turn()
    g.until(seat)
    assert g.s["q"]["purpose"] == "jail"
    g.answer(False)
    assert g.p["jail"] is True and g.p["jfails"] == 1 and g.phase == "reveal"
    g.do("continue")
    g.until(seat)
    g.answer(True)
    assert g.p["jail"] is False and g.phase == "roll" and any(e["e"] == "freed" for e in g.ev)
    g.roll(3, 3)
    assert g.s["players"][seat]["pos"] == 13


def test_three_failed_attempts_release_with_the_three_correct_answers_and_no_roll():
    g = Game()
    seat = g.seat
    g.p["pos"], g.p["jail"] = D.JAIL, True
    answers = []
    for attempt in range(3):
        g.until(seat) if attempt else g.skip_turn()
        if attempt:
            pass
        else:
            g.until(seat)
        assert g.s["q"]["purpose"] == "jail"
        answers.append(g.s["q"]["opts"][g.s["q"]["correct"]])
        g.answer(False)
        if attempt < 2:
            g.do("continue")
    assert g.phase == "reveal" and g.s["timer"] == {"kind": "study", "secs": 12}
    study = g.s["reveal"]["study"]
    assert [x["ans"] for x in study] == answers and len(study) == 3
    assert g.s["players"][seat]["jail"] is False and any(e["e"] == "released" for e in g.ev)
    assert g.s["players"][seat]["pos"] == D.JAIL            # bu navbatda zar yo'q
    g.do("continue")
    g.until(seat)
    assert g.s["q"]["purpose"] == "turn"                   # keyingi navbat — oddiy


def jailed(g, jfails=0, jqs=(), coins=None):
    """Joriy o'yinchini zindonga solib, uning keyingi navbatiga (zindon savoli) olib boradi."""
    seat = g.seat
    g.p["pos"], g.p["jail"], g.p["jfails"], g.p["jqs"] = D.JAIL, True, jfails, list(jqs)
    if coins is not None:
        g.p["coins"] = coins
    g.skip_turn()
    g.until(seat)
    assert g.s["q"]["purpose"] == "jail"
    return seat


def test_jail_fine_is_taken_only_in_fine_mode_and_only_if_affordable():
    for mode, expect in (("study", START), ("fine", START - 100)):
        g = Game(jail_release=mode, jail_fine=100)
        seat = jailed(g, 2, [0, 1])
        g.answer(False)
        assert g.s["players"][seat]["coins"] == expect and g.s["players"][seat]["jail"] is False
    poor = Game(jail_release="fine", jail_fine=100)
    seat = jailed(poor, 2, [0, 1], coins=60)
    poor.answer(False)
    assert poor.s["players"][seat]["coins"] == 60 and poor.s["players"][seat]["jail"] is False   # tanga yetmasa — jarimasiz


def test_a_jailed_player_stays_on_the_jail_tile_until_a_correct_answer():
    g = Game()
    seat = jailed(g)
    for _ in range(2):
        g.answer(False)
        g.do("continue")
        g.until(seat)
    assert g.s["players"][seat]["pos"] == D.JAIL and g.s["players"][seat]["jail"] is True and g.s["players"][seat]["jfails"] == 2
    assert g.s["players"][seat]["coins"] == START


# ============================================================== «Takrorlash» va «Fakt» kataklari
def test_review_tile_reasks_one_of_the_players_own_missed_questions():
    g = Game()
    seat = g.seat
    missed_q = g.s["q"]["qi"]
    g.answer(False)
    g.do("continue")
    g.until(seat)
    g.p["pos"] = 7
    g.answer(True)
    g.roll(1, 2)                                           # 10: Takrorlash
    q = g.s["q"]
    assert g.phase == "question" and q["purpose"] == "review" and q["qi"] == missed_q and q["bonus"] == REVIEW_BONUS
    assert q["text"] == BANK[missed_q]["text"]
    before = g.p["coins"]
    ev = g.answer(True)
    p = g.s["players"][seat]
    assert p["coins"] == before + REVIEW_BONUS and p["missed"] == [] and p["fixed"] == 1
    assert {"e": "review", "p": seat, "n": REVIEW_BONUS} in ev


def test_review_never_uses_another_players_missed_questions():
    g = Game(3)
    other_missed = g.s["q"]["qi"]
    g.answer(False)
    g.do("continue")                                       # 2-o'yinchi
    g.p["pos"] = 7
    g.s["players"][g.seat]["missed"] = []
    g.answer(True)
    g.roll(1, 2)
    assert g.s["q"] is None or g.s["q"]["purpose"] != "review"      # xatosi yo'q — «Fakt» kartasi
    assert g.phase == "info" and g.s["ctx"]["info"]["kind"] == "fact"
    assert other_missed not in g.p["missed"]


def test_wrong_answer_on_the_review_tile_gives_nothing_and_keeps_the_question_on_the_list():
    g = Game()
    seat = g.seat
    g.s["players"][seat]["missed"] = [5]
    g.p["pos"] = 7
    g.ready(1, 2)
    assert g.s["q"]["qi"] == 5
    before = g.p["coins"]
    g.answer(False)
    assert g.s["players"][seat]["coins"] == before and g.s["players"][seat]["missed"] == [5]
    assert g.phase == "reveal"


def test_fact_tile_shows_a_study_card_with_the_answer_and_a_small_reward():
    g = Game()
    seat = g.seat
    g.p["pos"] = 19
    g.ready(1, 2)                                          # 22: Fakt
    info = g.s["ctx"]["info"]
    assert g.phase == "info" and info["kind"] == "fact" and info["ans"] in sum((q["options"] for q in BANK), [])
    assert g.s["players"][seat]["coins"] == START + FACT_BONUS
    g.do("continue")
    assert g.seat != seat or g.phase in ("manage", "question")


# ============================================================== omad kartalari
def luck(g, card, pos=0, dice=(1, 1)):
    """Belgilangan kartani birinchi qilib 2-katakka (Omad) tushiradi."""
    g.s["deck"] = [card] + [c["id"] for c in D.CARDS if c["id"] != card]
    g.s["dpos"] = 0
    g.p["pos"] = pos
    g.ready(*dice)


def test_all_luck_cards_have_a_known_effect_and_there_are_sixteen_original_ones():
    assert len({c["id"] for c in D.CARDS}) == 16
    assert {c["fx"] for c in D.CARDS} == {"coins", "station", "start", "back", "jail", "hint", "upgrade"}


@pytest.mark.parametrize("card, delta", [("navruz", 80), ("savdo", 60), ("meros", 100), ("karvon", 50), ("mukofot", 40), ("arxeolog", 120),
                                         ("tamir", -50), ("mehmon", -40), ("boron", -60), ("yol", -30)])
def test_coin_cards(card, delta):
    g = Game()
    seat = g.seat
    luck(g, card)
    assert g.phase == "info" and g.s["ctx"]["info"] == {"kind": "luck", "id": card, "n": delta}
    assert g.s["players"][seat]["coins"] == START + delta
    assert coin_events(g.ev).get(seat) == delta


def test_station_card_moves_to_the_nearest_station_ahead_and_offers_it():
    g = Game()
    seat = g.seat
    luck(g, "bekat")
    assert g.s["players"][seat]["pos"] == 4 and g.phase == "info"
    g.do("continue")
    assert g.phase == "buy" and g.s["ctx"]["offer"]["tile"] == 4


def test_start_card_collects_the_salary():
    g = Game()
    seat = g.seat
    luck(g, "boshlanish", pos=0)
    assert g.s["players"][seat]["pos"] == 0 and g.s["players"][seat]["coins"] == START + SALARY
    g.do("continue")
    assert g.phase != "info"


def test_back_card_moves_three_tiles_back_without_salary():
    g = Game()
    seat = g.seat
    luck(g, "orqaga")
    assert g.s["players"][seat]["pos"] == 27 and g.s["players"][seat]["coins"] == START
    g.do("continue")
    assert g.phase == "buy" and g.s["ctx"]["offer"]["tile"] == TOSHKENT


def test_jail_card_sends_to_jail_after_the_card_is_shown():
    g = Game()
    seat = g.seat
    luck(g, "qorovul")
    assert g.s["players"][seat]["jail"] is True and g.phase == "info"
    g.do("continue")
    assert g.seat != seat and g.phase == "question"


def test_library_card_grants_an_extra_hint():
    g = Game()
    g.p["hints"] = 0
    luck(g, "kutubxona")
    assert g.s["players"][0]["hints"] == 1


def test_helpers_card_upgrades_the_most_valuable_city_or_pays_a_consolation():
    g = Game()
    seat = g.seat
    own(g, seat, MOYNOQ, TERMIZ)
    luck(g, "usta")
    assert g.s["level"][TERMIZ] == 1 and g.s["level"][MOYNOQ] == 0 and g.s["players"][seat]["coins"] == START
    g2 = Game()
    luck(g2, "usta")
    assert g2.s["players"][0]["coins"] == START + 40


def test_a_card_that_moves_you_resolves_at_most_two_levels_deep():
    g = Game()
    g.s["ctx"]["depth"] = E.MAX_DEPTH
    g.p["pos"] = 0
    g.ready(1, 1)
    assert g.phase != "info" and any(e["e"] == "luck_skip" for e in g.ev)


def test_negative_card_can_bankrupt_a_player_who_cannot_pay():
    g = Game(2)
    seat = g.seat
    g.p["coins"] = 30
    luck(g, "tamir")
    assert g.s["players"][seat]["alive"] is False and g.s["players"][seat]["out"] == "bankrupt"
    assert g.phase == "over" and g.s["result"]["reason"] == "last"            # darhol: yo'q bo'lgan o'yinchi navbatni ushlab turmaydi
    assert any(e["e"] == "card" and e["card"] == "tamir" for e in g.ev)       # karta hodisada ko'rinadi


def test_a_player_eliminated_by_a_card_never_keeps_the_turn_in_a_running_game():
    """Simulyatsiya topgan xato (S-1): omad kartasi bilan bankrot bo'lgan o'yinchi karta ko'rsatilayotganda faol qolgan
    edi (info bosqichi o'lik o'yinchi nomidan). Endi navbat darhol keyingisiga o'tadi."""
    g = Game(3)
    seat = g.seat
    g.p["coins"] = 30
    luck(g, "boron")
    assert g.s["players"][seat]["alive"] is False
    assert g.phase == "question" and g.s["players"][g.seat]["alive"] and g.seat != seat
    assert g.s["ctx"].get("info") is None


# ============================================================== bankrotlik
def test_upgrades_are_sold_back_at_half_price_before_bankruptcy():
    g = Game()
    seat, owner = g.seat, g.other()
    g.s["owner"][TOSHKENT] = owner
    own(g, seat, 6)
    g.s["level"][6] = 2                                    # Xiva
    refund = int(D.TILES[6]["upg"] * ST["sell_ratio"])
    rent = E.rent_of(g.s, TOSHKENT)
    g.p["coins"] = rent - 2 * refund + 5                   # bitta sotuv yetmaydi, ikkitasi yetadi
    start = g.p["coins"]
    g.p["pos"] = 24
    g.ready(1, 2)                                          # 27: Toshkent
    assert g.phase == "rent"
    ev = g.do("pay")
    p = g.s["players"][seat]
    assert p["alive"] is True and g.s["level"][6] == 0 and p["coins"] == start + 2 * refund - rent
    assert g.s["players"][owner]["coins"] == START + rent
    assert [e["n"] for e in ev if e["e"] == "sold"] == [refund, refund]


def test_bankrupt_player_gives_their_remaining_coins_to_the_creditor_and_properties_to_the_bank():
    g = Game(3)
    seat, owner = g.seat, g.other()
    g.s["owner"][TOSHKENT] = owner
    own(g, seat, MOYNOQ, 4)
    g.s["level"][MOYNOQ] = 0
    g.p["coins"] = 12
    g.p["pos"] = 24
    g.ready(1, 2)
    ev = g.do("pay")
    p = g.s["players"][seat]
    assert p["alive"] is False and p["out"] == "bankrupt" and p["coins"] == 0
    assert g.s["owner"][MOYNOQ] is None and g.s["owner"][4] is None and g.s["owner"][TOSHKENT] == owner
    assert g.s["players"][owner]["coins"] == START + 12
    assert any(e["e"] == "out" and e["how"] == "bankrupt" for e in ev)
    assert g.phase == "question" and g.seat not in (seat,) and g.s["players"][g.seat]["alive"]


def test_last_player_standing_wins_when_the_other_goes_bankrupt():
    g = Game(2)
    seat, owner = g.seat, g.other()
    g.s["owner"][TOSHKENT] = owner
    g.p["coins"] = 3
    g.p["pos"] = 24
    g.ready(1, 2)
    g.do("pay")
    assert g.phase == "over" and g.s["result"]["reason"] == "last" and g.s["result"]["winner"] == owner
    assert g.s["result"]["ranking"] == [owner, seat] and g.s["timer"] is None
    with pytest.raises(E.EngineError):
        g.do("continue", seat=owner)


def test_bankrupt_players_turn_is_skipped_and_rounds_continue_with_the_rest():
    g = Game(3)
    g.s["players"][1]["alive"] = False
    g.s["players"][1]["out"] = "bankrupt"
    g.s["elim"].append(1)
    seats = []
    for _ in range(6):
        seats.append(g.seat)
        g.skip_turn()
    assert 1 not in seats and set(seats) == {0, 2}


# ============================================================== raundlar va g'olib
def test_game_ends_after_the_round_limit_and_net_worth_decides():
    g = Game(2, rounds=2)
    own(g, 0, TOSHKENT)
    seats = []
    while g.phase != "over":
        seats.append(g.seat)
        g.skip_turn()
        assert len(seats) <= 4
    assert seats == [0, 1, 0, 1] and g.s["result"]["reason"] == "rounds" and g.s["result"]["rounds"] == 2
    res = g.s["result"]
    assert res["winner"] == 0 and res["ranking"] == [0, 1]
    assert res["players"][0]["nw"] == START + T_PRICE and res["players"][1]["nw"] == START and res["players"][0]["place"] == 1


def test_net_worth_counts_coins_properties_and_the_money_put_into_upgrades():
    g = Game()
    own(g, 0, NUKUS, 4)
    g.s["level"][NUKUS] = 2
    assert E.net_worth(g.s, 0) == START + N_PRICE + 2 * N_UPG + D.TILES[4]["price"]
    assert E.net_worth(g.s, 1) == START


def test_tie_break_is_more_correct_answers_then_fewer_wrong_answers():
    g = Game(2, rounds=1)
    g.s["players"][0]["correct"], g.s["players"][1]["correct"] = 1, 4
    g.skip_turn()
    g.skip_turn()
    assert g.s["result"]["winner"] == 1                    # boylik teng, to'g'ri javob ko'p
    g = Game(2, rounds=1)
    for p in g.s["players"]:
        p["correct"] = 3
    g.s["players"][0]["wrong"] = 5
    g.skip_turn()
    g.skip_turn()
    assert g.s["players"][0]["wrong"] == 6 and g.s["players"][1]["wrong"] == 1
    assert g.s["result"]["winner"] == 1                    # to'g'ri javob teng, xato kam


def test_last_player_standing_mode_has_a_hard_round_cap():
    g = Game(2, rounds=0, max_rounds=3)
    n = 0
    while g.phase != "over":
        g.skip_turn()
        n += 1
        assert n < 20
    assert g.s["result"]["reason"] == "limit" and g.s["result"]["rounds"] == 3 and n == 6


def test_result_has_study_report_data_for_every_player():
    g = Game(2, rounds=1)
    g.skip_turn()
    g.skip_turn()
    for r in g.s["result"]["players"]:
        assert {"correct", "wrong", "best", "acc", "missed", "place", "nw"} <= set(r)
        assert r["acc"] == 0 and len(r["missed"]) == 1


# ============================================================== AFK va tark etish
def test_three_idle_turns_remove_the_player_and_their_assets_return_to_the_bank():
    g = Game(3, rounds=60)
    lazy = g.seat
    g.s["owner"][NUKUS] = lazy
    g.s["players"][lazy]["coins"] = 777
    idle = 0
    while g.s["players"][lazy]["alive"]:
        if g.seat == lazy and g.phase == "question":
            g.sys("timeout")                               # savol: vaqt tugadi
            g.sys("timeout")                               # ko'rsatish tugadi
            idle += 1
        elif g.phase == "question":
            g.skip_turn()
        else:
            g.do("continue")
        assert idle <= 3
    p = g.s["players"][lazy]
    assert idle == 3 and p["out"] == "left" and g.s["owner"][NUKUS] is None and p["coins"] == 0
    assert g.phase != "over"


def test_acting_resets_the_idle_counter():
    g = Game(3, rounds=60)
    lazy = g.seat
    for _ in range(2):
        g.until(lazy)
        g.sys("timeout")
        g.sys("timeout")
    assert g.s["players"][lazy]["idle"] == 2
    g.until(lazy)
    g.answer(False)                                        # hech bo'lmasa javob berdi
    g.do("continue")
    assert g.s["players"][lazy]["idle"] == 0


def test_skip_turn_ends_the_turn_at_once_counts_as_idle_and_returns_the_question():
    g = Game(3)
    qpos = g.s["qpos"]
    seat = g.seat
    ev = g.sys("skip_turn")
    assert {"e": "skip", "p": seat} in ev and g.seat == (seat + 1) % 3 and g.s["players"][seat]["idle"] == 1
    assert g.s["qpos"] == qpos                              # savol havzaga qaytdi, keyingisi uni oladi
    g.answer(True)
    with pytest.raises(E.EngineError):                      # navbat o'rtasida o'tkazib bo'lmaydi
        g.sys("skip_turn")


def test_leaving_returns_assets_and_the_remaining_player_wins():
    g = Game(2)
    me, other = g.seat, g.other()
    g.s["owner"][NUKUS] = other
    g.s["owner"][TOSHKENT] = me
    g.sys("leave", seat=other)
    assert g.phase == "over" and g.s["result"]["winner"] == me and g.s["result"]["reason"] == "last"
    assert g.s["owner"][NUKUS] is None and g.s["players"][other]["out"] == "left"


def test_the_active_player_leaving_mid_turn_ends_their_turn():
    g = Game(3)
    seat = g.seat
    g.answer(True)
    assert g.phase == "roll"
    g.sys("leave", seat=seat)
    assert g.s["players"][seat]["alive"] is False and g.phase == "question" and g.seat != seat
    with pytest.raises(E.EngineError):                       # ikki marta chiqib bo'lmaydi
        g.sys("leave", seat=seat)


def test_a_non_active_player_leaving_keeps_the_game_going():
    g = Game(3)
    seat = g.seat
    g.sys("leave", seat=g.other())
    assert g.phase == "question" and g.seat == seat and sum(p["alive"] for p in g.s["players"]) == 2


def test_pending_rent_is_cancelled_if_the_owner_leaves():
    g = Game(3)
    seat, owner = g.seat, g.other()
    g.s["owner"][NUKUS] = owner
    g.ready(1, 2)
    assert g.phase == "rent"
    g.sys("leave", seat=owner)
    g.do("pay")
    assert g.s["players"][seat]["coins"] == START             # ega yo'q — ijara yo'q


# ============================================================== sirlar va ko'rinish
def test_view_never_contains_the_answer_before_the_question_is_resolved():
    g = Game(3)
    v = E.view(g.s, 1)
    text = json.dumps(v)
    assert "correct" not in v["q"] and v["reveal"] is None and "queue" not in text and "deck" not in text and "bank" not in text
    assert set(v["q"]) >= {"text", "opts", "gone", "purpose"} and v["ctx"].get("dice") is None and v["you"] == 1
    assert E.view(g.s, None).get("you") is None
    g.answer(True)
    v2 = E.view(g.s, 1)
    assert v2["reveal"]["correct"] == g.s["reveal"]["correct"] and v2["q"] is None
    assert "dice" not in v2["ctx"]                            # zar tashlanmaguncha yo'q
    g.roll(1, 2)
    assert E.view(g.s, 1)["ctx"]["dice"] == [1, 2]


def test_view_does_not_expose_other_players_missed_lists_in_the_result():
    g = Game(2, rounds=1)
    g.skip_turn()
    g.skip_turn()
    for seat in (0, 1, None):
        for r in E.view(g.s, seat)["result"]["players"]:
            assert ("missed" in r) == (r["seat"] == seat)


def test_events_reconcile_with_the_coins_in_a_whole_game():
    g = Game(3, seed=11, rounds=6)
    totals = [START] * 3
    rng = random.Random(5)
    while g.phase != "over":
        ph = g.phase
        if ph == "question":
            ok = rng.random() < 0.7
            g.answer(ok)
        elif ph == "roll":
            g.do("roll")
        elif ph == "buy":
            g.do("buy" if rng.random() < 0.8 else "decline")
        elif ph == "rent":
            g.do("pay" if rng.random() < 0.5 else "challenge")
        elif ph == "manage":
            up = E.upgradable(g.s, g.seat)
            g.do("upgrade", tile=up[0]) if up and rng.random() < 0.7 else g.do("end_turn")
        else:
            g.do("continue")
        for p, n in coin_events(g.ev).items():
            totals[p] += n
        assert [p["coins"] for p in g.s["players"]] == totals
        assert all(p["coins"] >= 0 for p in g.s["players"])
