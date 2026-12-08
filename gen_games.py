"""Write generated games in Renbu's data format, for testing on games no prompt was tuned on.

Tiles follow Renbu's published rule as we read it: start with two tiles, each new tile is a 2
(90%) or a 4 (10%), placed from a random search_from cell. Game ids start at 1.

Usage: python gen_games.py --seed 2026 --games 500   ->  data/gen-2026-500.jsonl
"""

import argparse
import json
import os
import random

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
TILES_PER_GAME = 500


def make_games(n, seed):
    rng = random.Random(seed)
    games = []
    for i in range(n):
        start = [0] * 16
        for cell in rng.sample(range(16), 2):
            start[cell] = 4 if rng.random() < .1 else 2
        games.append({"group": "4x4", "id": i + 1, "size": 4, "start": start,
                      "next_tiles": [4 if rng.random() < .1 else 2 for _ in range(TILES_PER_GAME)],
                      "search_from": [[rng.randrange(4), rng.randrange(4)] for _ in range(TILES_PER_GAME)]})
    return games


def games_path(seed, n):
    return os.path.join(DATA_DIR, f"gen-{seed}-{n}.jsonl")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--games", type=int, required=True)
    args = ap.parse_args()
    path = games_path(args.seed, args.games)
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(json.dumps(g) + "\n" for g in make_games(args.games, args.seed))
    print(f"wrote {args.games} games to {path}")


if __name__ == "__main__":
    main()
