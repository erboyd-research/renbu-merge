"""Export results.db for the dashboard (dashboard/index.html), which opens straight from disk.

Writes dashboard/data/summary.js (runs, model games, submissions, leaderboard) and one
dashboard/data/calls-<run>.js per model run (every call's board and moves, for the replay).
Loaded as <script> files, not fetched, so the page works from file:// with no server.

Usage: python dashboard.py
"""

import json
import os

import db

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "dashboard", "data")
RUN_FIELDS = ["id", "created", "kind", "name", "rule", "note", "prompt_text", "games_file", "n_games",
              "model", "mean", "sd", "se", "baseline", "delta", "delta_se", "ideal_mean", "pts_lost",
              "fidelity_exact", "dead_per_game", "moves", "calls", "tok_in", "tok_out", "cost_usd"]
LETTER = {"UP": "U", "DOWN": "D", "LEFT": "L", "RIGHT": "R"}


def letters(moves):
    return "".join(LETTER.get(m, "?") for m in (moves or "").split())


def summary(con):
    runs = [{k: r[k] for k in RUN_FIELDS} for r in con.execute("SELECT * FROM runs ORDER BY id")]
    for r in runs:
        if r["kind"] != "model":
            r["prompt_text"] = None
    games = [list(g) for g in con.execute(
        "SELECT g.run_id, g.game_id, g.points, g.ideal_points, g.best, g.moves, g.calls, g.mismatches, "
        "g.end_reason FROM games g JOIN runs r ON r.id = g.run_id WHERE r.kind = 'model' "
        "ORDER BY g.run_id, g.game_id")]
    subs = [dict(s) for s in con.execute("SELECT * FROM submissions ORDER BY id")]
    board = [dict(b) for b in con.execute(
        "SELECT * FROM leaderboard WHERE date = (SELECT MAX(date) FROM leaderboard) ORDER BY score DESC")]
    return {"runs": runs, "games": games, "submissions": subs, "leaderboard": board}


def calls(con, run_id):
    """[game, call, board (16 numbers), requested, intended, exact, moved, points, reply if a miss]."""
    rows = []
    for c in con.execute("SELECT * FROM calls WHERE run_id = ? ORDER BY game_id, call", (run_id,)):
        board = [v for row in json.loads(c["board"]) for v in row]
        rows.append([c["game_id"], c["call"], board, letters(c["requested"]), letters(c["intended"]),
                     c["exact"], c["moved"], c["points"], c["reply"] if not c["exact"] else 0])
    return rows


def write_js(path, var, key, data):
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"window.{var} = window.{var} || {{}};\nwindow.{var}[{json.dumps(key)}] = ")
        json.dump(data, f, separators=(",", ":"))
        f.write(";\n")


def main():
    os.makedirs(OUT, exist_ok=True)
    with db.connect() as con:
        data = summary(con)
        write_js(os.path.join(OUT, "summary.js"), "RENBU", "summary", data)
        model_ids = [r["id"] for r in data["runs"] if r["kind"] == "model"]
        for run_id in model_ids:
            write_js(os.path.join(OUT, f"calls-{run_id}.js"), "RENBU_CALLS", run_id, calls(con, run_id))
    print(f"wrote {OUT}: summary and calls for {len(model_ids)} model runs; open dashboard/index.html")


if __name__ == "__main__":
    main()
