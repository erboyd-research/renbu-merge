"""Metrics for a model run: how faithfully the model followed its prompt's rule, and what that cost.

- fidelity: share of calls whose moves equal the rule's intended moves (exact), or whose first
  move does (first)
- points lost: perfect-execution score of the rule on the same game minus the model's score
- dead replies and near misses (2 dead replies in a row; the 3rd ends the game)
- moves survived, tokens per call, cost
- fact accuracy, for prompts that write Corner:/Empty:/Valid:/Safe: lines before the moves

Usage (re-score an old log): python metrics.py or_cell_escape.jsonl --rule cell_escape
"""

import argparse
import copy
import json
import os
import re
import statistics

import sim
from renbu_games import DEFAULT_FILE, load_games

FACT = re.compile(r"^\s*(Corner|Empty|Valid|Safe)\s*:\s*(.*)$", re.IGNORECASE | re.MULTILINE)
DIR_WORDS = re.compile(r"\b(UP|DOWN|LEFT|RIGHT)\b")


def true_facts(board, intended):
    corner = board[3][3]
    return {"corner": str(corner) if corner else ".",
            "empty": str(sim.empty_cells(board)),
            "valid": sorted(d for d in sim.DIRS if sim.can_move(board, d)),
            "safe": intended[0] if intended else None}


def model_facts(reply):
    found = {k.lower(): v.strip() for k, v in FACT.findall(reply)}
    if not found:
        return None
    out = {"corner": found.get("corner"), "empty": found.get("empty")}
    if "valid" in found:
        out["valid"] = sorted(set(DIR_WORDS.findall(found["valid"].upper())))
    if "safe" in found:
        words = DIR_WORDS.findall(found["safe"].upper())
        out["safe"] = words[0] if words else None
    return out


def score_calls(rows, rule):
    """Add intended moves and match flags to each call row (rows of one game, in call order)."""
    prev = None
    facts_ok = {}
    for i, r in enumerate(rows):
        intended = list(rule(r["board"], prev, i))[:sim.MOVES_PER_REPLY]
        r["intended"] = intended
        r["rule_after"] = copy.deepcopy(rule)  # a stateful rule's state after this call
        r["exact"] = r["requested"] == intended
        r["first_ok"] = r["requested"][:1] == intended[:1]
        mf = model_facts(r["reply"])
        if mf:
            truth = true_facts(r["board"], intended)
            for k, v in mf.items():
                if k in truth:
                    facts_ok.setdefault(k, []).append(v == truth[k])
        prev = r["board"]
    return facts_ok


def mismatch_costs(rows, rule, game, max_calls):
    """Points each mismatch cost: from the state before that call, the rule's reply then perfect
    play, minus the model's reply then perfect play. rows: one game's scored calls, in order."""
    costs, state = [], {"prev": None, "points": 0, "moves": 0, "calls": 0, "dead": 0}
    for r in rows:
        if not r["exact"]:
            start = {**state, "board": r["board"]}
            right = sim.play(copy.deepcopy(r["rule_after"]), game, max_calls, start, r["intended"])["points"]
            taken = sim.play(copy.deepcopy(r["rule_after"]), game, max_calls, start, r["requested"])["points"]
            r["mismatch_pts"] = right - taken
            costs.append(r["mismatch_pts"])
        state = {"prev": r["board"], "points": r["points"], "moves": state["moves"] + r["moved"],
                 "calls": r["call"], "dead": 0 if r["moved"] else state["dead"] + 1}
    return costs


def summarize(results, log_rows, rule_name, games_file=DEFAULT_FILE, max_calls=sim.MAX_CALLS):
    """Return (run columns, game rows, call rows) for db.save_model_run."""
    rule = sim.get_rule(rule_name) if rule_name else None
    games = load_games(games_file)
    by_game = {}
    for r in log_rows:
        by_game.setdefault(r["game"], []).append(r)
    game_rows, call_rows, facts = [], [], {}
    for res in sorted(results, key=lambda x: x["game"]):
        rows = sorted(by_game.get(res["game"], []), key=lambda x: x["call"])
        ideal = sim.play(rule, games[res["game"]], max_calls) if rule else None
        costs = []
        if rule:
            for k, v in score_calls(rows, rule).items():
                facts.setdefault(k, []).extend(v)
            costs = mismatch_costs(rows, rule, games[res["game"]], max_calls)
        dead = streak = near = 0
        for r in rows:
            streak = 0 if r["moved"] else streak + 1
            dead += not r["moved"]
            near += streak == 2
        game_rows.append({"game_id": res["game"], "points": res["points"], "best": res["best"],
                          "moves": res["moves"], "calls": res["calls"], "end_reason": res["end"],
                          "ideal_points": ideal["points"] if ideal else None,
                          "ideal_moves": ideal["moves"] if ideal else None, "dead": dead,
                          "near_misses": near,
                          "mismatches": sum(not r["exact"] for r in rows) if rule else None,
                          "mismatch_cost": sum(costs) if rule else None})
        for r in rows:
            call_rows.append({"game_id": r["game"], "call": r["call"], "board": json.dumps(r["board"]),
                              "reply": r["reply"], "requested": " ".join(r["requested"]),
                              "intended": " ".join(r.get("intended", [])) or None,
                              "exact": r.get("exact"), "first_ok": r.get("first_ok"),
                              "moved": r["moved"], "points": r["points"],
                              "tokens_in": r.get("tokens_in"), "tokens_out": r["tokens_out"],
                              "secs": r.get("secs"), "mismatch_pts": r.get("mismatch_pts")})
    pts = [g["points"] for g in game_rows]
    n_calls = len(call_rows)
    run = {"rule": rule_name, "n_games": len(pts), "mean": statistics.mean(pts),
           "sd": statistics.pstdev(pts), "median": statistics.median(pts),
           "se": statistics.stdev(pts) / len(pts) ** .5 if len(pts) > 1 else 0.0,
           "dead_per_game": statistics.mean(g["dead"] for g in game_rows),
           "near_misses_per_game": statistics.mean(g["near_misses"] for g in game_rows),
           "moves": statistics.mean(g["moves"] for g in game_rows),
           "calls": statistics.mean(g["calls"] for g in game_rows),
           "tok_in": sum(c["tokens_in"] or 0 for c in call_rows) / n_calls,
           "tok_out": sum(c["tokens_out"] for c in call_rows) / n_calls,
           "max_tok_out": max(c["tokens_out"] for c in call_rows),
           "cost_usd": sum(r.get("cost") or 0 for r in log_rows)}
    if rule:
        run.update({"ideal_mean": statistics.mean(g["ideal_points"] for g in game_rows),
                    "fidelity_exact": sum(bool(c["exact"]) for c in call_rows) / n_calls,
                    "fidelity_first": sum(bool(c["first_ok"]) for c in call_rows) / n_calls})
        run["pts_lost"] = run["ideal_mean"] - run["mean"]
        n_mis = sum(not c["exact"] for c in call_rows)
        run["mismatch_cost"] = sum(g["mismatch_cost"] for g in game_rows) / len(game_rows)
        run["cost_per_mismatch"] = (sum(g["mismatch_cost"] for g in game_rows) / n_mis) if n_mis else 0.0
        run["facts"] = json.dumps({k: round(sum(v) / len(v), 4) for k, v in facts.items()}) if facts else None
    return run, game_rows, call_rows


def describe(run):
    lines = [(f"average {run['mean']:.1f} (sd {run['sd']:.0f}, +/-{run['se']:.0f}) over {run['n_games']} games; "
             f"{run['moves']:.0f} moves, {run['calls']:.1f} calls per game")]
    if run.get("ideal_mean") is not None:
        lines.append(f"fidelity {run['fidelity_exact']:.1%} exact, {run['fidelity_first']:.1%} first move; "
                     f"perfect execution {run['ideal_mean']:.1f}, points lost {run['pts_lost']:.1f}")
        lines.append(f"mismatches cost {run['mismatch_cost']:.1f} points per game, "
                     f"{run['cost_per_mismatch']:.1f} per mismatch (each replayed: rule's reply vs model's)")
    lines.append(f"dead replies {run['dead_per_game']:.2f}/game, near misses {run['near_misses_per_game']:.2f}/game; "
                 f"tokens/call {run['tok_in']:.0f} in, {run['tok_out']:.0f} out (max {run['max_tok_out']}); "
                 f"cost ${run['cost_usd']:.3f}")
    if run.get("facts"):
        lines.append(f"fact accuracy {run['facts']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--rule", type=sim.rule_name)
    ap.add_argument("--games-file", default=DEFAULT_FILE)
    ap.add_argument("--save", metavar="PROMPT_FILE",
                    help="record this log in results.db as a run of this prompt")
    ap.add_argument("--note", default="")
    ap.add_argument("--model", default="google/gemma-4-26b-a4b-it")
    args = ap.parse_args()
    with open(args.log, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    calls = [r for r in rows if "call" in r]
    results = [r for r in rows if r.get("type") == "game"] or _results_from_calls(calls)
    run, game_rows, call_rows = summarize(results, calls, args.rule, args.games_file)
    print(describe(run))
    if args.save:
        import db
        with open(args.save, encoding="utf-8") as f:
            template = f.read()
        run.update({"name": os.path.splitext(os.path.basename(args.save))[0], "note": args.note,
                    "prompt_sha": db.sha(template), "prompt_text": template, "model": args.model,
                    "games_file": os.path.basename(args.games_file), "log_file": args.log})
        print(f"recorded as run {db.save_model_run(run, game_rows, call_rows)} in results.db")


def _results_from_calls(calls):
    """Rebuild per-game results from an old log that has no game lines (end reasons unknown)."""
    out = {}
    for r in calls:
        g = out.setdefault(r["game"], {"game": r["game"], "points": 0, "best": 0, "moves": 0,
                                       "calls": 0, "end": "unknown (old log)"})
        g["points"] = max(g["points"], r["points"])
        g["calls"] = max(g["calls"], r["call"])
        g["moves"] += r["moved"]
        g["best"] = max(g["best"], max(max(row) for row in r["board"]))
    return list(out.values())


if __name__ == "__main__":
    main()
