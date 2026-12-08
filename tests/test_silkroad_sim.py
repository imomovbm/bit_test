"""Ipak Yo'li simulyatsiyasi: 1000+ urug'li bot o'yini (2, 3, 4 o'yinchi; aniqlik 30 % dan 95 % gacha) — har bir amaldan keyin
invariantlar tekshiriladi (tanga hisobi izchil va manfiy emas, mulk va darajalar to'g'ri, faza mantiqli, o'yin qotib
qolmaydi, raund chegarasidan oshmaydi) va iqtisodiy muvozanat (o'yin uzunligi, o'tirish tartibi, strategiyalar, bilim) chegarada.

Muvozanat chegaralari — `scripts/silkroad_sim.py` hisobotidagi sozlangan raqamlar atrofida (statistik tebranishga zaxira bilan);
urug'lar qat'iy, shuning uchun natija har ishga tushirishda bir xil. Raqamlarni o'zgartirsangiz — hisobotni qayta ishga tushirib,
shu chegaralarni yangilang.
"""
import random
import statistics
from collections import Counter

import pytest

from app import silkroad_bots as B
from app import silkroad_data as D

GAMES = 1200
ROUNDS = {n: B.sim_settings(players=n)["rounds"] for n in (2, 3, 4)}     # «auto»: 2 kishiga ko'proq raund


@pytest.fixture(scope="module")
def mixed():
    """1200 o'yin: o'yinchilar soni 2/3/4 navbat bilan, har bir botning aniqligi 0,30–0,95, strategiyasi tasodifiy."""
    rng = random.Random(2024)
    out = []
    for i in range(GAMES):
        n = 2 + i % 3
        bots = [B.Bot(round(rng.uniform(0.30, 0.95), 2), rng.choice(list(B.STRATEGIES))) for _ in range(n)]
        out.append(B.play_game(i, bots))           # invariant buzilsa — InvariantError (o'yin qotib qolsa ham)
    return out


def test_at_least_a_thousand_games_ran_with_every_invariant_checked(mixed):
    assert len(mixed) >= 1000
    assert {g.players for g in mixed} == {2, 3, 4}
    assert all(g.reason in ("rounds", "last") for g in mixed)


def test_every_game_ends_within_the_round_limit_and_never_gets_stuck(mixed):
    assert all(g.rounds <= ROUNDS[g.players] and g.actions < 2000 for g in mixed)
    assert all(g.reason == "rounds" and g.rounds == ROUNDS[g.players] for g in mixed if g.bankrupt == 0)
    assert max(g.actions for g in mixed) < 1000


def test_there_is_always_exactly_one_winner_and_places_are_a_permutation(mixed):
    for g in mixed:
        assert sorted(g.places) == list(range(1, g.players + 1)) and g.places[g.winner] == 1


def test_games_are_reproducible_by_seed():
    bots = [B.Bot(0.6, "careful"), B.Bot(0.8, "tycoon"), B.Bot(0.4, "cities")]
    assert B.play_game(42, bots) == B.play_game(42, bots)
    assert B.play_game(42, bots) != B.play_game(43, bots)


def test_extreme_accuracy_levels_are_all_covered_and_invariants_hold():
    for acc in (0.30, 0.50, 0.95):
        for n in (2, 3, 4):
            for i in range(25):
                B.play_game(7000 + i, [B.Bot(acc, s) for s in list(B.STRATEGIES)[:n]])
    for strategy in B.STRATEGIES:                         # har bir strategiya o'zi qatnashgan o'yinlar
        for i in range(30):
            B.play_game(8000 + i, [B.Bot(0.7, strategy), B.Bot(0.7, "careful"), B.Bot(0.9, "tycoon")])


def test_game_length_is_in_the_twenty_to_thirty_minute_band_for_every_player_count(mixed):
    """Taxminiy davomiylik — inson tezligi modeli (silkroad_bots.TIME_MODEL): odam bilan o'lchanmagan taxmin.
    «Auto» raundlar: 2 kishiga ko'proq raund, aks holda 2 kishilik o'yin ~13 daqiqada tugardi."""
    minutes = {n: statistics.mean(g.seconds for g in mixed if g.players == n) / 60 for n in (2, 3, 4)}
    assert 19 <= minutes[2] <= 25 and 17 <= minutes[3] <= 25 and 24 <= minutes[4] <= 32, minutes
    assert minutes[3] < minutes[4]


def test_without_auto_rounds_a_two_player_game_would_be_far_too_short():
    rng = random.Random(77)
    secs = [B.play_game(20_000 + i, [B.Bot(round(rng.uniform(0.30, 0.95), 2), rng.choice(list(B.STRATEGIES))) for _ in range(2)],
                        B.sim_settings(players=2, rounds=15)).seconds for i in range(150)]
    assert statistics.mean(secs) / 60 < 17


def test_bankruptcies_happen_but_are_rare_and_most_games_run_to_the_round_limit(mixed):
    share = {n: sum(1 for g in mixed if g.players == n and g.bankrupt) / sum(1 for g in mixed if g.players == n) for n in (2, 3, 4)}
    assert 0 < share[4] < 0.15 and share[3] < 0.12 and share[2] < 0.08, share
    assert sum(1 for g in mixed if g.reason == "last") / len(mixed) < 0.03


def wins_by_seat(n, games=600, base=1_000_000):
    wins = Counter(B.play_game(base + i, [B.Bot(0.7, "careful") for _ in range(n)], check=False).seat_of_winner for i in range(games))
    return [wins[k] / games for k in range(n)]


@pytest.mark.parametrize("n", [2, 3, 4])
def test_turn_order_gives_no_big_advantage_thanks_to_the_seat_bonus(n):
    shares = wins_by_seat(n)
    fair = 1 / n
    assert all(abs(s - fair) < 0.075 for s in shares), shares


def test_without_the_seat_bonus_the_first_player_has_a_real_edge_in_a_four_player_game():
    """Nega «seat_bonus» kerak: u bo'lmasa to'rt o'yinchi o'yinida oxirgi o'rin sezilarli zarar ko'radi."""
    wins = Counter(B.play_game(2_000_000 + i, [B.Bot(0.7, "careful") for _ in range(4)], B.sim_settings(seat_bonus=0), check=False).seat_of_winner
                   for i in range(1500))
    assert wins[0] > wins[3] * 1.15, wins


def test_no_economic_strategy_dominates_and_skipping_the_economy_loses():
    versus = {}
    for s in B.STRATEGIES:
        w = sum(B.play_game(3_000_000 + i, [B.Bot(0.7, s)] + [B.Bot(0.7, "careful") for _ in range(3)], check=False).winner == 0
                for i in range(400))
        versus[s] = w / 400
    assert max(versus.values()) < 0.40, versus                  # hech biri tenglikdan (25 %) ancha yuqori emas
    assert versus["passive"] < 0.10 and versus["collector"] < versus["careful"], versus
    assert min(versus["tycoon"], versus["careful"], versus["cities"]) > 0.15, versus


def test_knowledge_matters_but_does_not_decide_everything():
    win = {}
    for acc in (0.3, 0.5, 0.7, 0.95):
        win[acc] = sum(B.play_game(4_000_000 + i, [B.Bot(acc, "careful"), B.Bot(0.6, "careful"), B.Bot(0.6, "careful")], check=False).winner == 0
                       for i in range(400)) / 400
    assert win[0.3] < win[0.5] < win[0.7] < win[0.95], win
    assert win[0.95] < 0.90 and win[0.3] > 0.02 and win[0.7] > 0.33, win       # bilim muhim, lekin hal qiluvchi emas


def test_tile_numbers_keep_every_city_worth_buying():
    """Muvozanat poydevori: ijara narxga nisbatan ma'noli (asosiy ijara narxning 20–40 %), yaxshilash narxi narxdan oshmaydi."""
    for t in D.TILES:
        if t["k"] == "city":
            assert 0.2 <= t["rent"] / t["price"] <= 0.45 and t["upg"] <= t["price"], t


# ============================================================== tekshiruvchi o'zi ishlaydimi
def test_the_invariant_checker_really_catches_corruption():
    """Yashil simulyatsiya bo'sh bo'lib qolmasligi uchun: tekshiruvchi atayin buzilgan holatlarni topishi kerak."""
    import copy

    from app import silkroad_engine as E

    rng = random.Random(1)
    s, _ = E.new_game([{"id": i, "nick": f"b{i}"} for i in range(3)], B.make_bank(), B.sim_settings(), rng)
    totals = [p["coins"] for p in s["players"]]
    B.check_state(s, [], list(totals))                                   # sog'lom holat o'tadi
    breakages = {
        "manfiy tanga": lambda x: x["players"][0].update(coins=-1),
        "hodisasiz tanga": lambda x: x["players"][1].update(coins=x["players"][1]["coins"] + 1),
        "noto'g'ri ega": lambda x: x["owner"].__setitem__(0, 1),              # Boshlanish katagi mulk emas
        "bekatda daraja": lambda x: x["level"].__setitem__(D.STATIONS[0], 1),
        "egasiz daraja": lambda x: x["level"].__setitem__(D.CITIES[0], 2),
        "zindon o'rni": lambda x: x["players"][0].update(jail=True, pos=3),
        "o'lik navbat": lambda x: x["players"][x["turn"]].update(alive=False, out="bankrupt", coins=0),
        "savolsiz faza": lambda x: x.update(q=None),
        "tugamagan, bitta qolgan": lambda x: [x["players"][i].update(alive=False, out="left", coins=0) for i in (1, 2)],
    }
    for name, breakage in breakages.items():
        bad = copy.deepcopy(s)
        breakage(bad)
        with pytest.raises(B.InvariantError):
            B.check_state(bad, [], list(totals)), name
