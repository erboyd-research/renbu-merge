"""Hidden-set fingerprint: each submission's 75 Renbu games against perfect play on 12,000 generated games.

Usage: python fingerprint.py out.json   (Wave 6 in docs/patchnotes.md)
"""

import json
import statistics as st
import sys
from multiprocessing import Pool

import db
import sim

RULES = {"blind_escape": 3, "cell_escape": 4, "left_escape": 5, "left_cell": 6, "left_cell2": 7}
FILES = ["data/gen-31337-6000.jsonl", "data/gen-4242-6000.jsonl"]


def play_all(game):
    return {n: sim.play(sim.RULES[n], game) for n in RULES}


def describe(rows):
    pts = sorted(r[0] for r in rows)
    n = len(rows)
    def q(f):
        return pts[min(n - 1, int(f * n))]

    return {
        "mean": st.fmean(pts), "sd": st.stdev(pts), "p10": q(.1), "p50": q(.5), "p90": q(.9),
        "moves": st.fmean(r[1] for r in rows), "calls": st.fmean(r[2] for r in rows),
        "mv/call": sum(r[1] for r in rows) / sum(r[2] for r in rows),
        "500": sum(r[1] >= 500 for r in rows) / n,
        "<200mv": sum(r[1] < 200 for r in rows) / n,
        "best<=128": sum(r[3] <= 128 for r in rows) / n,
        "best256": sum(r[3] == 256 for r in rows) / n,
        "best512": sum(r[3] == 512 for r in rows) / n,
        "best1024+": sum(r[3] >= 1024 for r in rows) / n,
        "pts/move": sum(r[0] for r in rows) / sum(r[1] for r in rows),
    }


def main():
    games = [json.loads(line) for f in FILES for line in open(f)]
    with Pool() as p:
        res = p.map(play_all, games, chunksize=50)
    simrows = {n: [(r[n]["points"], r[n]["moves"], r[n]["calls"], r[n]["best"]) for r in res] for n in RULES}
    with db.connect() as con:
        hid = {n: [(r["points"], r["moves"], r["calls"], r["best"]) for r in con.execute(
            "SELECT points, moves, calls, best FROM renbu_games WHERE submission_id=? ORDER BY item", (s,))]
            for n, s in RULES.items()}
    json.dump({"sim": simrows, "hidden": hid}, open(sys.argv[1], "w"))
    keys = list(describe(hid["left_cell"]))
    for n in RULES:
        s, h = describe(simrows[n]), describe(hid[n])
        print(f"\n== {n}")
        for k in keys:
            if k in ("mean", "sd", "p10", "p50", "p90", "moves", "calls"):
                print(f"  {k:10s} sim {s[k]:9.1f}  hidden {h[k]:9.1f}")
            else:
                se = (s[k] * (1 - s[k]) / 75) ** .5 if s[k] <= 1 and k not in ("mv/call", "pts/move") else 0
                z = f"z {(h[k] - s[k]) / se:+.1f}" if se else ""
                print(f"  {k:10s} sim {s[k]:9.3f}  hidden {h[k]:9.3f}  {z}")
    # cross-policy per-game correlation
    def corr(a, b):
        return st.correlation([x[0] for x in a], [x[0] for x in b])
    names = list(RULES)
    print("\ncorrelation of points across rules on the same game (sim / hidden)")
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            print(f"  {a:12s} {b:12s} {corr(simrows[a], simrows[b]):+.3f} / {corr(hid[a], hid[b]):+.3f}")


if __name__ == "__main__":
    main()
