"""The results database (results.db, SQLite): every run, game, model call and Renbu submission.

Tables:
  runs         one row per run: what changed, average, spread, fidelity, moves, tokens, cost
  games        one row per game of a run, with the perfect-execution score for the same game
  calls        one row per model call: board, reply, moves asked for, moves the rule intended
  submissions  Renbu qualifier results, entered by hand (python db.py submit ...)
  leaderboard  snapshots of the qualifier ranking (date, player, score, calls, tokens, moves)
  decisions    what to submit next and why, newest last (python db.py decide "...")
"""

import argparse
import datetime
import hashlib
import json
import os
import sqlite3
import statistics

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, created TEXT, kind TEXT, name TEXT, rule TEXT, note TEXT,
  prompt_sha TEXT, prompt_text TEXT, games_file TEXT, n_games INTEGER, model TEXT,
  mean REAL, sd REAL, se REAL, median REAL, baseline TEXT, delta REAL, delta_se REAL,
  ideal_mean REAL, pts_lost REAL, fidelity_exact REAL, fidelity_first REAL,
  dead_per_game REAL, near_misses_per_game REAL, moves REAL, calls REAL,
  tok_in REAL, tok_out REAL, max_tok_out INTEGER, cost_usd REAL, facts TEXT, log_file TEXT,
  mismatch_cost REAL, cost_per_mismatch REAL);
CREATE TABLE IF NOT EXISTS games (
  run_id INTEGER, game_id INTEGER, points INTEGER, best INTEGER, moves INTEGER, calls INTEGER,
  end_reason TEXT, ideal_points INTEGER, ideal_moves INTEGER, dead INTEGER, near_misses INTEGER,
  mismatches INTEGER, mismatch_cost INTEGER);
CREATE TABLE IF NOT EXISTS calls (
  run_id INTEGER, game_id INTEGER, call INTEGER, board TEXT, reply TEXT, requested TEXT,
  intended TEXT, exact INTEGER, first_ok INTEGER, moved INTEGER, points INTEGER,
  tokens_in INTEGER, tokens_out INTEGER, secs REAL, mismatch_pts INTEGER);
CREATE TABLE IF NOT EXISTS submissions (
  id INTEGER PRIMARY KEY, date TEXT, prompt_name TEXT, prompt_sha TEXT, renbu_score REAL,
  rank INTEGER, note TEXT);
CREATE TABLE IF NOT EXISTS leaderboard (
  date TEXT, player TEXT, score REAL, calls REAL, tokens INTEGER, moves REAL, is_me INTEGER);
CREATE TABLE IF NOT EXISTS decisions (id INTEGER PRIMARY KEY, date TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS renbu_games (
  submission_id INTEGER, item INTEGER, points INTEGER, best INTEGER, tokens_out INTEGER,
  moves INTEGER, calls INTEGER, no_move_replies INTEGER);
CREATE TABLE IF NOT EXISTS renbu_tries (
  id INTEGER PRIMARY KEY, date TEXT, prompt_name TEXT, prompt_sha TEXT, game_id INTEGER,
  points INTEGER, moves INTEGER, calls INTEGER, sim_points INTEGER, calls_matching INTEGER,
  calls_file TEXT, note TEXT);
"""


ADDED_COLUMNS = {"runs": ["mismatch_cost REAL", "cost_per_mismatch REAL"],
                 "games": ["mismatch_cost INTEGER"], "calls": ["mismatch_pts INTEGER"]}


def connect():
    con = sqlite3.connect(DB_FILE)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    for table, cols in ADDED_COLUMNS.items():
        have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
        for col in cols:
            if col.split()[0] not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    return con


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _insert(con, table, row):
    cols = ", ".join(row)
    marks = ", ".join("?" * len(row))
    return con.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values())).lastrowid


def _spread(pts):
    return {"mean": statistics.mean(pts), "sd": statistics.pstdev(pts), "median": statistics.median(pts),
            "se": statistics.stdev(pts) / len(pts) ** .5 if len(pts) > 1 else 0.0}


def save_sim_run(name, games_file, results, note, baseline, delta):
    with connect() as con:
        run = {"created": _now(), "kind": "sim", "name": name, "rule": name, "note": note,
               "games_file": os.path.basename(games_file), "n_games": len(results),
               **_spread([r["points"] for r in results]),
               "baseline": baseline if delta else None,
               "delta": delta[0] if delta else None, "delta_se": delta[1] if delta else None,
               "ideal_mean": statistics.mean(r["points"] for r in results), "pts_lost": 0.0,
               "fidelity_exact": 1.0, "fidelity_first": 1.0,
               "dead_per_game": statistics.mean(r["dead"] for r in results),
               "near_misses_per_game": statistics.mean(r["near_misses"] for r in results),
               "moves": statistics.mean(r["moves"] for r in results),
               "calls": statistics.mean(r["calls"] for r in results)}
        run_id = _insert(con, "runs", run)
        con.executemany(
            "INSERT INTO games (run_id, game_id, points, best, moves, calls, end_reason, near_misses) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(run_id, r["game"], r["points"], r["best"], r["moves"], r["calls"], r["end"],
              r["near_misses"]) for r in results])
    return run_id


def save_model_run(run, games, calls):
    """run: dict of runs columns; games, calls: lists of dicts of games/calls columns."""
    with connect() as con:
        run_id = _insert(con, "runs", {"created": _now(), "kind": "model", **run})
        for g in games:
            _insert(con, "games", {"run_id": run_id, **g})
        for c in calls:
            _insert(con, "calls", {"run_id": run_id, **c})
    return run_id


def add_submission(prompt_file, score, rank, note, date):
    text = ""
    if prompt_file and os.path.exists(prompt_file):
        with open(prompt_file, encoding="utf-8") as f:
            text = f.read()
    with connect() as con:
        _insert(con, "submissions", {"date": date, "prompt_name": os.path.basename(prompt_file or ""),
                                     "prompt_sha": sha(text) if text else None,
                                     "renbu_score": score, "rank": rank, "note": note})


def import_renbu_games(submission_id, path):
    """Per-game results copied from a submission's Renbu page ("item,points,best,tokens,moves,calls,
    no-move replies" rows separated by ';'). The qualifier boards and replies stay hidden."""
    with open(path, encoding="utf-8") as f:
        rows = [list(map(int, x.split(","))) for x in f.read().strip().split(";")]
    cols = ("item", "points", "best", "tokens_out", "moves", "calls", "no_move_replies")
    with connect() as con:
        con.execute("DELETE FROM renbu_games WHERE submission_id = ?", (submission_id,))
        for r in rows:
            _insert(con, "renbu_games", {"submission_id": submission_id, **dict(zip(cols, r, strict=True))})
    return len(rows), statistics.mean(r[1] for r in rows)


def main():
    ap = argparse.ArgumentParser(description="Record a Renbu submission result.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("submit")
    s.add_argument("prompt_file")
    s.add_argument("score", type=float)
    s.add_argument("--rank", type=int)
    s.add_argument("--note", default="")
    s.add_argument("--date", default=datetime.date.today().isoformat())
    d = sub.add_parser("decide")
    d.add_argument("text")
    g = sub.add_parser("games", help="import a submission's per-game results from Renbu")
    g.add_argument("submission_id", type=int)
    g.add_argument("file")
    args = ap.parse_args()
    if args.cmd == "games":
        n, mean = import_renbu_games(args.submission_id, args.file)
        print(json.dumps({"submission": args.submission_id, "games": n, "mean": round(mean, 1)}))
        return
    if args.cmd == "decide":
        with connect() as con:
            _insert(con, "decisions", {"date": _now(), "text": args.text})
        return
    add_submission(args.prompt_file, args.score, args.rank, args.note, args.date)
    print(json.dumps({"recorded": args.prompt_file, "score": args.score}))


if __name__ == "__main__":
    main()
