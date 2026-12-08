"""Chance that a candidate beats a score on Renbu's 75 hidden games, from paired simulation runs.

Renbu's 75 games are a fixed set, harder than average: blind prompts scored about 380 below
their simulated average. Two prompts played on the same games share that, so this works with
the game-by-game difference between the candidate and an already submitted baseline: draw 75
games, add the mean difference to the baseline's Renbu score, repeat.

Model mistakes are added as a fixed shift: the candidate's points lost in a model run (perfect
execution minus model score) minus the baseline's.

Usage: python bootstrap.py cell_escape --baseline blind_escape --baseline-score 4170.8 \
         --targets 4298.8 4894.6 [--loss 3.5] [--baseline-loss 0]
"""

import argparse
import random
import statistics

import db

DRAWS = 20000
GAMES = 75


def sim_points(con, rule, games_file):
    run = con.execute("SELECT id FROM runs WHERE kind = 'sim' AND rule = ? AND games_file = ? "
                      "ORDER BY id DESC LIMIT 1", (rule, games_file)).fetchone()
    if run is None:
        raise SystemExit(f"No sim run of {rule} on {games_file}: run python sim.py first.")
    rows = con.execute("SELECT game_id, points FROM games WHERE run_id = ?", (run["id"],))
    return dict(rows.fetchall())


def chances(diffs, baseline_score, shift, targets, seed=1):
    rng = random.Random(seed)
    means = sorted(baseline_score + shift + statistics.fmean(rng.choices(diffs, k=GAMES))
                   for _ in range(DRAWS))
    return {"median": means[DRAWS // 2], "low": means[DRAWS // 20], "high": means[-DRAWS // 20],
            "p": {t: sum(m > t for m in means) / DRAWS for t in targets}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidate")
    ap.add_argument("--baseline", default="blind_escape")
    ap.add_argument("--baseline-score", type=float, default=4170.8)
    ap.add_argument("--targets", type=float, nargs="+", default=[4170.8, 4298.8, 4894.6])
    ap.add_argument("--games-file", default="gen-31337-6000.jsonl")
    ap.add_argument("--loss", type=float, default=0.0, help="candidate's points lost to model mistakes")
    ap.add_argument("--baseline-loss", type=float, default=0.0)
    args = ap.parse_args()
    with db.connect() as con:
        cand = sim_points(con, args.candidate, args.games_file)
        base = sim_points(con, args.baseline, args.games_file)
    diffs = [cand[g] - base[g] for g in cand]
    shift = args.baseline_loss - args.loss
    r = chances(diffs, args.baseline_score, shift, args.targets)
    print(f"{args.candidate} vs {args.baseline} on {len(diffs)} paired games: "
          f"{statistics.fmean(diffs):+.0f} per game, model-mistake shift {shift:+.0f}")
    print(f"expected Renbu score {r['median']:.0f} (90% range {r['low']:.0f} to {r['high']:.0f})")
    for t, p in r["p"].items():
        print(f"  P(score > {t:.1f}) = {p:.0%}")


if __name__ == "__main__":
    main()
