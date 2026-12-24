"""Board bench: ask Gemma once per recorded board and check the reply against the rule, instead of
playing whole games. About $0.0001 a board, so a few hundred boards test a prompt change for cents.

Boards come from a logged model run (results.db `calls`). Each board is shown with the previous
board as its notes, exactly as a game would show it, and labelled by the branch the rule takes, so
the rare branches get as many boards as the common ones. The estimate for whole games weights each
branch by how often it came up in the source run.

  python bench.py make RUN_ID RULE [--per 60]        sample boards -> data/bench/RULE.jsonl
  python bench.py run PROMPT RULE [--workers 20]     one OpenRouter call per board
"""

import argparse
import json
import os
import random
import sqlite3
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import harness
import sim

TRAPS = {"corner32": lambda b: b[2][2] in (4, 8, 16), "corner32b": lambda b: b[2][2] in (4, 8, 16),
         "corner64": lambda b: b[2][2] in (4, 8, 16) or b[1][1] in (16, 32),
         "corner64_6": lambda b: b[2][2] in (4, 8, 16) or b[1][1] in (16, 32),
         "corner64s": lambda b: b[2][2] in (4, 8, 16) or b[1][1] in (16, 32)}   # boards where a branch test is easy to get wrong


def notes_board(reply):
    """The board Gemma copied into its notes, or None if it can't be read."""
    block = harness.last_block("notes", reply or "")
    try:
        return [[0 if x == "." else int(x) for x in line.split()] for line in block.strip().splitlines()]
    except (AttributeError, ValueError):
        return None


def notes_text(board):
    return "\n".join("".join(f"{v if v else '.':>4}" for v in row) for row in board)


def stratum(rule, board, prev):
    reply = "".join(m[0] for m in sim.get_rule(rule)(board, prev, 1))
    trap = TRAPS.get(rule) or getattr(sim.get_rule(rule), "trap", None)
    return reply + (":trap" if trap and trap(board) else "")


def make(args):
    db = sqlite3.connect("results.db")
    rows = db.execute("select game_id, call, board from calls where run_id=? order by game_id, call",
                      (args.run,)).fetchall()
    prev, pool = {}, defaultdict(list)
    for game, call, text in rows:
        board = json.loads(text)
        p = prev.get(game)
        pool[stratum(args.rule, board, p)].append({"game": game, "call": call, "board": board, "prev": p})
        prev[game] = board
    rng = random.Random(1)
    shares = {k: len(v) / len(rows) for k, v in pool.items()}
    os.makedirs("data/bench", exist_ok=True)
    path = f"data/bench/{args.rule}.jsonl"
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"source_run": args.run, "shares": shares}) + "\n")
        for k, items in sorted(pool.items()):
            f.writelines(json.dumps({"stratum": k, **item}) + "\n" for item in rng.sample(items, min(args.per, len(items))))
    print(f"wrote {path}:", ", ".join(f"{k} {min(args.per, len(v))}/{len(v)}" for k, v in sorted(pool.items())))


def model_args():
    if os.environ.get("BENCH_PROVIDER") == "google":   # Google AI Studio (free tier), when OpenRouter is unavailable
        with open(harness.KEY_FILE, encoding="utf-8-sig") as f:
            return SimpleNamespace(base_url=None, model="gemma-4-26b-a4b-it", key=f.read().strip(), fake=None)
    key = os.environ.get("API_KEY")
    if not key:
        with open(harness.OPENROUTER_KEY_FILE, encoding="utf-8-sig") as f:
            key = f.read().strip()
    return SimpleNamespace(base_url=harness.OPENROUTER_URL, model="google/gemma-4-26b-a4b-it", key=key, fake=None)


def run(args):
    with open(f"data/bench/{args.rule}.jsonl", encoding="utf-8") as f:
        head, *items = [json.loads(line) for line in f]
    with open(args.prompt, encoding="utf-8") as f:
        template = f.read()
    margs, lock, cost = model_args(), threading.Lock(), [0.0]

    def ask(item):
        notes = notes_text(item["prev"]) if item["prev"] else ""
        prompt = template.replace("{board}", harness.render(item["board"])).replace("{notes}", notes)
        try:
            reply, _, _, c = harness.call_model(prompt, margs)
        except Exception as e:   # noqa: BLE001 - a board the provider keeps refusing is skipped, not fatal
            print(f"  [skipped a board: {str(e)[:60]}]", file=sys.stderr, flush=True)
            return None
        words = (harness.last_block("moves", reply) or "").upper().split()
        requested = [harness.ALIASES[w] for w in words if w in harness.ALIASES][:harness.MOVES_PER_REPLY]
        intended = sim.get_rule(args.rule)(item["board"], item["prev"], 1)
        with lock:
            cost[0] += c or 0
        return {**item, "reply": reply, "requested": requested, "intended": intended, "ok": requested == intended,
                "notes_ok": notes_board(reply) == item["board"]}

    started = time.monotonic()
    with ThreadPoolExecutor(args.workers) as ex:
        out = [r for r in ex.map(ask, items) if r is not None]
    name = os.path.splitext(os.path.basename(args.prompt))[0]
    with open(f"data/bench/{args.rule}--{name}.jsonl", "w", encoding="utf-8") as f:
        f.writelines(json.dumps(r) + "\n" for r in out)
    right, total = Counter(), Counter()
    for r in out:
        total[r["stratum"]] += 1
        right[r["stratum"]] += r["ok"]
    shares = head["shares"]
    est = sum(shares[k] * right[k] / total[k] for k in total) / sum(shares[k] for k in total)
    print(f"{name} on {len(out)} boards ({time.monotonic() - started:.0f}s, ${cost[0]:.3f}): "
          f"{sum(right.values()) / len(out):.1%} of bench boards right; "
          f"{est:.1%} estimated for whole games (branches weighted as in run {head['source_run']})")
    print(f"  notes copied exactly: {sum(r['notes_ok'] for r in out) / len(out):.1%}")
    for k in sorted(total):
        print(f"  {k:22s} {right[k]:3d}/{total[k]:3d} {right[k] / total[k]:6.1%}   share of calls {shares[k]:.1%}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("run", type=int)
    m.add_argument("rule")
    m.add_argument("--per", type=int, default=60)
    r = sub.add_parser("run")
    r.add_argument("prompt")
    r.add_argument("rule")
    r.add_argument("--workers", type=int, default=20)
    args = ap.parse_args()
    make(args) if args.cmd == "make" else run(args)


if __name__ == "__main__":
    sys.exit(main())
