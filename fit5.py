"""Score generator variants against all five hidden submission means.

Each submission's mean is treated as an independent draw: the same game played by two different
rules diverges within a few calls (simulated correlation about 0). "shape-chi2" drops the common
offset, so it measures whether a variant reproduces the rules' order on Renbu, not their level.

Usage: python fit5.py base,p4=0.2,sf_per_game,... [games]   (Wave 6 in docs/patchnotes.md)
"""

import random
import statistics as st
import sys
from multiprocessing import Pool

import db
import fit  # noqa: F401  (patches sim.place_tile for the 'u' original-2048 rule)
import sim

RULES = {"blind_escape": 3, "cell_escape": 4, "left_escape": 5, "left_cell": 6, "left_cell2": 7}
N = 4


def tile(rng, p4, p8=0.0):
    x = rng.random()
    return 8 if x < p8 else 4 if x < p8 + p4 else 2


def variant(name, rng):
    """Returns (start, next_tiles, search_from, extra) for one game under variant `name`."""
    p4, p8, n_start, start_vals = 0.1, 0.0, 2, None
    sf_fixed = None
    if name.startswith("p4="):
        p4 = float(name[3:])
    if name == "p4_per_game":
        p4 = rng.uniform(0, 0.3)
    if name.startswith("p8="):
        p8 = float(name[3:])
    if name.startswith("start="):
        n_start = int(name[6:])
    if name == "start_big":
        start_vals = [2, 4, 8, 16]
    if name == "sf_per_game":
        sf_fixed = [rng.randrange(N), rng.randrange(N)]
    start = [0] * 16
    for c in rng.sample(range(16), n_start):
        start[c] = rng.choice(start_vals) if start_vals else tile(rng, p4)
    nt = [tile(rng, p4, p8) for _ in range(500)]
    if sf_fixed:
        sf = [sf_fixed] * 500
    elif name == "sf_walk":   # search_from drifts one cell at a time
        x, y, sf = rng.randrange(N), rng.randrange(N), []
        for _ in range(500):
            x, y = (x + rng.choice([-1, 0, 1])) % N, (y + rng.choice([-1, 0, 1])) % N
            sf.append([x, y])
    elif name == "sf_repeat":   # each search_from repeats a few times
        sf = []
        while len(sf) < 500:
            sf += [[rng.randrange(N), rng.randrange(N)]] * rng.randint(1, 6)
        sf = sf[:500]
    elif name == "sf_swapped":   # y, x
        sf = [[rng.randrange(N), rng.randrange(N)] for _ in range(500)]
        sf = [[b, a] for a, b in sf]
    else:
        sf = [[rng.randrange(N), rng.randrange(N)] for _ in range(500)]
    return start, nt, sf


def make(name, n, seed):
    rng = random.Random(seed)
    games = []
    for i in range(n):
        start, nt, sf = variant(name, rng)
        g = {"id": i + 1, "size": N, "start": start, "next_tiles": nt, "search_from": sf}
        if name == "orig2048":
            g["u"] = [rng.random() for _ in range(500)]
        games.append(g)
    return games


def play_all(game):
    return [sim.play(sim.RULES[r], game)["points"] for r in RULES]


def main():
    names = sys.argv[1].split(",")
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
    with db.connect() as con:
        hid = {r: [x[0] for x in con.execute(
            "SELECT points FROM renbu_games WHERE submission_id=? ORDER BY item", (s,))] for r, s in RULES.items()}
    hmean = {r: st.fmean(v) for r, v in hid.items()}
    hse = {r: st.stdev(v) / 75 ** .5 for r, v in hid.items()}
    print("hidden   " + "  ".join(f"{hmean[r]:6.0f}" for r in RULES))
    with Pool() as pool:
        for name in names:
            res = pool.map(play_all, make(name, n, 99), chunksize=25)
            cols = list(zip(*res, strict=True))
            means = [st.fmean(c) for c in cols]
            ses = [st.stdev(c) / n ** .5 for c in cols]
            z = [(hmean[r] - m) / (hse[r] ** 2 + s ** 2) ** .5 for r, m, s in zip(RULES, means, ses, strict=True)]
            # allow a free common offset (e.g. slips): distance of z after removing their mean
            zc = [x - st.fmean(z) for x in z]
            print(f"{name:12s} " + "  ".join(f"{m:6.0f}" for m in means)
                  + f"   chi2 {sum(x * x for x in z):5.1f}  shape-chi2 {sum(x * x for x in zc):5.1f}"
                  + "  z " + " ".join(f"{x:+.1f}" for x in z), flush=True)


if __name__ == "__main__":
    main()
