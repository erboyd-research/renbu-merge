"""Score a call log: how often the model's first move matches the snake-compare rule."""

import json
import re
import sys

from harness import apply_move

ROW = re.compile(r"^\s*(?:\d+|\.)(?:\s+(?:\d+|\.)){3}\s*$")


def snake(b):
    return b[3] + b[2][::-1] + b[1] + b[0][::-1]


def rule_move(b):
    cands = [d for d in ("DOWN", "LEFT", "RIGHT") if apply_move(b, d)[0] != b]
    if not cands:
        return "UP"
    order = ("DOWN", "LEFT", "RIGHT")
    return max(cands, key=lambda d: (snake(apply_move(b, d)[0]), -order.index(d)))


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    agree = total = 0
    for r in rows:
        if "board" not in r or not r["requested"]:
            continue
        total += 1
        agree += r["requested"][0] == rule_move(r["board"])
    last = rows[-1]
    print(f"{len(rows)} calls, last: game {last['game']} call {last['call']} points {last['points']}")
    if total:
        print(f"first move matches the rule in {agree}/{total} calls ({agree / total:.0%})")


if __name__ == "__main__":
    main()
