"""Fit the game generator to Renbu's hidden qualifier results.

The engine and Renbu's model match the simulator call for call, so the gap between the simulator and
the qualifier must come from how the 75 hidden games are drawn. This generates games under variants
(share of 4s, how search_from is drawn) and plays the three submitted rules perfectly on each. Each
variant is scored by how far it lands from the hidden-set results (in standard errors), over 11 stats:
three averages, two paired gaps, and the share of games reaching 500 moves and making a 512 tile.

Usage: python fit.py --games 600 [--only uniform,bottom_half] [--p4 0,0.1,0.2] [--save]
"""

import argparse
import random
import statistics as st
from multiprocessing import Pool

import db
import sim


def _place_tile(board, game, index):
    """Renbu's scan from search_from, or the original 2048's rule (a uniformly random empty cell,
    github.com/gabrielecirulli/2048) when the game carries one random number per tile in 'u'."""
    if "u" not in game:
        return _renbu_place_tile(board, game, index)
    empty = [(r, c) for r in range(N) for c in range(N) if not board[r][c]]
    if empty:
        r, c = empty[int(game["u"][index] * len(empty))]
        board[r][c] = game["next_tiles"][index]
    return None


_renbu_place_tile, sim.place_tile = sim.place_tile, _place_tile   # also runs in each worker on import

SUBMISSIONS = {"blind_escape": 3, "cell_escape": 4, "left_escape": 5}   # results.db submissions.id
N = 4


def _uniform(rng, i):
    return [rng.randrange(N), rng.randrange(N)]


def _rows(rows):
    return lambda rng, i: [rng.randrange(N), rng.choice(rows)]


def _cols(cols):
    return lambda rng, i: [rng.choice(cols), rng.randrange(N)]


SEARCH_FROM = {   # search_from is [x (column), y (row)], as Renbu's data and place_tile read it
    "uniform": _uniform,
    "top_left": lambda rng, i: [0, 0],
    "bottom_right": lambda rng, i: [3, 3],
    "sequential": lambda rng, i: [i % N, (i // N) % N],
    "top_half": _rows([0, 1]),
    "bottom_half": _rows([2, 3]),
    "left_half": _cols([0, 1]),
    "right_half": _cols([2, 3]),
    "top_row": _rows([0]),
    "bottom_row": _rows([3]),
    "corners": lambda rng, i: [rng.choice([0, 3]), rng.choice([0, 3])],
    "original_2048": None,   # not a search_from rule: see _place_tile
}


def make_games(n, seed, p4, search_from):
    """Games like gen_games.make_games, with the share of 4s and the search_from draw as parameters."""
    rng = random.Random(seed)
    draw = SEARCH_FROM.get(search_from)
    games = []
    original = search_from == "original_2048"
    draw = _uniform if original else draw
    for i in range(n):
        start = [0] * 16
        for cell in rng.sample(range(16), 2):
            start[cell] = 4 if rng.random() < p4 else 2
        games.append({"id": i + 1, "size": N, "start": start,
                      "next_tiles": [4 if rng.random() < p4 else 2 for _ in range(500)],
                      "search_from": [draw(rng, k) for k in range(500)]})
        if original:
            games[-1]["u"] = [rng.random() for _ in range(500)]
    return games


def _play_all(game):
    return {name: sim.play(sim.RULES[name], game) for name in SUBMISSIONS}


def stats(per_rule):
    """per_rule: {rule: [(points, moves, best), ...]} over the same games -> {stat: (value, se)}."""
    out = {}
    n = len(next(iter(per_rule.values())))
    for name, rows in per_rule.items():
        pts = [r[0] for r in rows]
        out[f"{name} mean"] = (st.fmean(pts), st.stdev(pts) / n ** .5)
        for label, flags in (("500 moves", [r[1] >= 500 for r in rows]), ("512 tile", [r[2] >= 512 for r in rows])):
            p = sum(flags) / n
            out[f"{name} {label}"] = (p, max(p * (1 - p), 1 / n) ** .5 / n ** .5)
    for name in ("cell_escape", "left_escape"):
        d = [a[0] - b[0] for a, b in zip(per_rule[name], per_rule["blind_escape"], strict=True)]
        out[f"{name} - blind"] = (st.fmean(d), st.stdev(d) / n ** .5)
    return out


def hidden_stats():
    with db.connect() as con:
        per_rule = {name: [(r["points"], r["moves"], r["best"]) for r in con.execute(
            "SELECT points, moves, best FROM renbu_games WHERE submission_id = ? ORDER BY item", (sid,))]
            for name, sid in SUBMISSIONS.items()}
    return stats(per_rule)


def distance(model, target):
    """Sum of squared gaps in standard errors (both sides' errors), and the per-stat z-scores."""
    z = {k: (model[k][0] - v) / (se ** 2 + model[k][1] ** 2) ** .5 for k, (v, se) in target.items()}
    return sum(x * x for x in z.values()), z


def run_variant(pool, n, seed, p4, search_from):
    games = make_games(n, seed, p4, search_from)
    res = pool.map(_play_all, games, chunksize=20)
    return stats({name: [(r[name]["points"], r[name]["moves"], r[name]["best"]) for r in res]
                  for name in SUBMISSIONS})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=600)
    ap.add_argument("--seed", type=int, default=99)
    ap.add_argument("--only", default=",".join(SEARCH_FROM))
    ap.add_argument("--p4", default="0,0.1,0.2")
    ap.add_argument("--save", action="store_true", help="record each variant in results.db (decisions)")
    args = ap.parse_args()
    target = hidden_stats()
    print("hidden:", "  ".join(f"{k} {v:,.2f}" for k, (v, _) in target.items()))
    rows = []
    with Pool() as pool:
        for sf in args.only.split(","):
            for p4 in map(float, args.p4.split(",")):
                model = run_variant(pool, args.games, args.seed, p4, sf)
                d, z = distance(model, target)
                rows.append((d, sf, p4, model, z))
                means = " / ".join(f"{model[f'{r} mean'][0]:,.0f}" for r in SUBMISSIONS)
                gaps = " / ".join(f"{model[f'{r} - blind'][0]:+,.0f}" for r in ("cell_escape", "left_escape"))
                print(f"{sf:13s} p4={p4:.2f}  distance {d:7.1f}  means b/c/l {means}  gaps c/l {gaps}  "
                      f"worst {max(z, key=lambda k: abs(z[k]))} {max(z.values(), key=abs):+.1f}", flush=True)
    if args.save:
        best = min(rows, key=lambda r: r[0])
        with db.connect() as con:
            db._insert(con, "decisions", {"date": db._now(), "text": (
                f"fit.py ({args.games} games/variant): best generator variant search_from={best[1]} "
                f"p4={best[2]} distance {best[0]:.1f} over 11 stats")})


if __name__ == "__main__":
    main()
