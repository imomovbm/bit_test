"""Ipak Yo'li simulyatsiyasi: urug'li botlar bilan minglab o'yin (invariantlar tekshiriladi) va muvozanat hisoboti.

    python3 scripts/silkroad_sim.py                      # standart: 3000 o'yin
    python3 scripts/silkroad_sim.py --games 10000        # ko'proq
    python3 scripts/silkroad_sim.py --json natija.json   # mashina o'qiydigan natija

Hisobot: o'yin uzunligi (navbat, raund, inson tezligi modeli bo'yicha daqiqa), tugash sabablari, bankrotliklar, kim yutadi:
o'tirish tartibi bo'yicha (bir xil botlar), strategiya bo'yicha (bir xil aniqlik) va aniqlik bo'yicha (bir xil strategiya).
Raqamlarni (app/silkroad_data.py, app/config.py) o'zgartirgach shuni qayta ishga tushiring: docs/silkroad.md dagi jadval shundan.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import silkroad_bots as B  # noqa: E402

STRATS = list(B.STRATEGIES)


def pct(n: int, total: int) -> float:
    return round(100 * n / total, 1) if total else 0.0


def run(games: int, seed0: int = 0) -> dict:
    rng = random.Random(seed0)
    mixed: list[B.Played] = []                # tasodifiy aniqlik va strategiyalar: invariantlar va uzunlik
    for i in range(games):
        n = 2 + i % 3
        bots = [B.Bot(round(rng.uniform(0.30, 0.95), 2), rng.choice(STRATS)) for _ in range(n)]
        mixed.append(B.play_game(seed0 * 1_000_003 + i, bots))
    report: dict = {"games": games, "by_players": {}}
    for n in (2, 3, 4):
        g = [x for x in mixed if x.players == n]
        report["by_players"][n] = {
            "games": len(g), "avg_turns": round(statistics.mean(x.turns for x in g), 1),
            "avg_rounds": round(statistics.mean(x.rounds for x in g), 1), "avg_actions": round(statistics.mean(x.actions for x in g)),
            "avg_minutes": round(statistics.mean(x.seconds for x in g) / 60, 1),
            "p10_minutes": round(sorted(x.seconds for x in g)[len(g) // 10] / 60, 1),
            "p90_minutes": round(sorted(x.seconds for x in g)[len(g) * 9 // 10] / 60, 1),
            "reasons": dict(Counter(x.reason for x in g)), "games_with_bankruptcy_pct": pct(sum(1 for x in g if x.bankrupt), len(g)),
            "avg_final_net_worth_gap": round(statistics.mean(max(x.final_nw) - min(x.final_nw) for x in g)),
        }
    # 1) o'tirish tartibi: bir xil botlar (aniqlik 0,7, strategiya «careful»)
    seat: dict = {}
    for n in (2, 3, 4):
        wins = Counter()
        total = 600
        for i in range(total):
            r = B.play_game(10_000_000 + n * 100_000 + i, [B.Bot(0.7, "careful") for _ in range(n)])
            wins[r.seat_of_winner] += 1               # g'olibning o'rni (0 — birinchi yurgan)
        seat[n] = {f"seat{k + 1}": pct(wins[k], total) for k in range(n)}
    report["win_by_seat"] = seat
    # 2) strategiya: to'rt o'yinchi, har bir strategiya bir marta, bir xil aniqlik (0,7); o'tirish aralashtiriladi
    strat = Counter()
    total = 1500
    for i in range(total):
        picks = rng.sample(STRATS, 4)
        r = B.play_game(20_000_000 + i, [B.Bot(0.7, s) for s in picks])
        strat[picks[r.winner]] += 1
    appear = Counter()
    rng2 = random.Random(7)
    for _ in range(total):
        for s in rng2.sample(STRATS, 4):
            appear[s] += 1
    report["win_by_strategy_4p"] = {s: pct(strat[s], appear[s]) for s in STRATS}
    # 2b) har bir strategiya o'zi qolganlarga qarshi (3 ta «careful»), 4 o'yinchi: g'alaba ulushi (teng bo'lsa 25 %)
    versus = {}
    for s in STRATS:
        w = 0
        total_v = 500
        for i in range(total_v):
            bots = [B.Bot(0.7, s)] + [B.Bot(0.7, "careful") for _ in range(3)]
            r = B.play_game(30_000_000 + STRATS.index(s) * 1_000_000 + i, bots)
            w += r.winner == 0
        versus[s] = pct(w, total_v)
    report["strategy_vs_three_careful_4p"] = versus
    # 3) aniqlik: bir xil strategiya, 3 o'yinchi: aniqligi har xil
    acc: dict = {}
    for a in (0.3, 0.5, 0.7, 0.95):
        w = 0
        total_a = 500
        for i in range(total_a):
            bots = [B.Bot(a, "careful"), B.Bot(0.6, "careful"), B.Bot(0.6, "careful")]
            r = B.play_game(40_000_000 + int(a * 100) * 10_000 + i, bots)
            w += r.winner == 0
        acc[str(a)] = pct(w, total_a)
    report["win_by_accuracy_3p_vs_two_at_0.6"] = acc
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", type=int, default=3000, help="aralash o'yinlar soni (har 3 ta o'yinchi soniga teng bo'linadi)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--json", help="natijani JSON faylga yozish")
    args = ap.parse_args()
    rep = run(args.games, args.seed)
    for n, d in rep["by_players"].items():
        print(f"{n} o'yinchi: {d['games']} o'yin · o'rtacha {d['avg_turns']} navbat, {d['avg_rounds']} raund, ~{d['avg_minutes']} daqiqa "
              f"(p10 {d['p10_minutes']}, p90 {d['p90_minutes']}) · tugash: {d['reasons']} · bankrotlik bo'lgan o'yinlar: "
              f"{d['games_with_bankruptcy_pct']} % · oxirgi sof boylik farqi ~{d['avg_final_net_worth_gap']}")
    print("o'tirish tartibi bo'yicha g'alaba ulushi (bir xil botlar, %):", rep["win_by_seat"])
    print("strategiya bo'yicha g'alaba ulushi (4 o'yinchi, har xil strategiya, aniqlik 0,7; %):", rep["win_by_strategy_4p"])
    print("strategiya 3 ta «careful» ga qarshi (kutilgan 25 %):", rep["strategy_vs_three_careful_4p"])
    print("aniqlik bo'yicha g'alaba (3 o'yinchi, qolganlari 0,6; kutilgan 33 %):", rep["win_by_accuracy_3p_vs_two_at_0.6"])
    if args.json:
        Path(args.json).write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
