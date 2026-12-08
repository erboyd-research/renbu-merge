"""Build report.html from results.db: one page with where we stand and every version tried.

Usage: python report.py   (then open report.html)
"""

import html
import json
import os

import db
import viewer

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "report.html")

CSS = """
body{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:1200px;padding:0 1rem;color:#1d1d1f}
h1{font-size:1.5rem;margin:0 0 .25rem} h2{font-size:1.1rem;margin:2rem 0 .5rem}
.sub{color:#6e6e73;margin:0 0 1.5rem}
.cards{display:flex;gap:1rem;flex-wrap:wrap}
.card{border:1px solid #d2d2d7;border-radius:10px;padding:.75rem 1rem;min-width:170px}
.card b{display:block;font-size:1.6rem} .card span{color:#6e6e73;font-size:.85rem}
table{border-collapse:collapse;width:100%;font-size:.88rem}
th,td{padding:.35rem .5rem;border-bottom:1px solid #e5e5ea;text-align:right;white-space:nowrap}
th{color:#6e6e73;font-weight:600;position:sticky;top:0;background:#fff}
td.l,th.l{text-align:left;white-space:normal}
.good{color:#1a7f37;font-weight:600} .bad{color:#c62828}
"""


def fmt(v, spec=",.0f", none="–"):
    return none if v is None else format(v, spec)


def pct(v):
    return "–" if v is None else f"{v:.1%}"


def signed(v, se):
    if v is None:
        return "–"
    cls = "good" if v > 2 * (se or 0) else "bad" if v < -2 * (se or 0) else ""
    return f'<span class="{cls}">{v:+,.0f} ±{se or 0:,.0f}</span>'


def table(headers, rows):
    head = "".join(f'<th class="{"l" if i < 2 else ""}">{h}</th>' for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f'<td class="{"l" if i < 2 else ""}">{c}</td>' for i, c in enumerate(r))
                   + "</tr>" for r in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def model_rows(con):
    rows = []
    for r in con.execute("SELECT * FROM runs WHERE kind = 'model' ORDER BY id DESC"):
        facts = json.loads(r["facts"]) if r["facts"] else {}
        viewer.write(r["id"])
        rows.append([
            (f"<a href='viewer/run-{r['id']}.html'>#{r['id']}</a> <b>{html.escape(r['name'] or '')}</b>"
            f"<br><small>{r['created'][:16]}</small>"),
            html.escape(r["note"] or ""), f"{r['n_games']} · {html.escape(r['games_file'] or '')}",
            f"<b>{fmt(r['mean'])}</b>", f"{fmt(r['sd'])} / ±{fmt(r['se'])}",
            pct(r["fidelity_exact"]), fmt(r["mismatch_cost"], "+,.0f"),
            fmt(r["dead_per_game"], ".2f"), fmt(r["near_misses_per_game"], ".2f"),
            fmt(r["moves"]), f"{fmt(r['tok_in'])} / {fmt(r['tok_out'])}",
            f"${fmt(r['cost_usd'], '.2f')}",
            ", ".join(f"{k} {v:.0%}" for k, v in facts.items()) or "–"])
    return rows


def sim_rows(con):
    rows = []
    for r in con.execute("SELECT * FROM runs WHERE kind = 'sim' ORDER BY id DESC"):
        rows.append([f"#{r['id']} <b>{html.escape(r['name'])}</b>", html.escape(r["note"] or ""),
                     f"{r['n_games']} · {html.escape(r['games_file'])}", f"<b>{fmt(r['mean'])}</b>",
                     fmt(r["sd"]), signed(r["delta"], r["delta_se"]) if r["baseline"] else "baseline",
                     html.escape(r["baseline"] or ""), fmt(r["moves"]), fmt(r["near_misses_per_game"], ".2f")])
    return rows


def main():
    with db.connect() as con:
        subs = con.execute("SELECT s.*, g.n, g.moves, g.calls, g.reached_500, g.best_512 FROM submissions s "
                           "LEFT JOIN (SELECT submission_id, COUNT(*) n, AVG(moves) moves, AVG(calls) calls, "
                           "AVG(moves >= 500) reached_500, AVG(best >= 512) best_512 FROM renbu_games "
                           "GROUP BY submission_id) g ON g.submission_id = s.id ORDER BY s.date, s.id").fetchall()
        board = con.execute("SELECT * FROM leaderboard WHERE date = (SELECT MAX(date) FROM leaderboard) "
                            "ORDER BY score DESC").fetchall()
        models, sims = model_rows(con), sim_rows(con)
        decision = con.execute("SELECT * FROM decisions ORDER BY id DESC LIMIT 1").fetchone()
        has_tests = con.execute("SELECT name FROM sqlite_master WHERE name = 'test_runs'").fetchone()
        tests = con.execute("SELECT * FROM test_runs ORDER BY id DESC LIMIT 1").fetchone() if has_tests else None
    best = max(subs, key=lambda s: s["renbu_score"]) if subs else None
    rank = next((i + 1 for i, b in enumerate(board) if b["is_me"]), None)
    cards = [("Your best on Renbu", fmt(best["renbu_score"], ",.1f") if best else "–",
              html.escape(best["prompt_name"]) if best else ""),
             ("Rank", f"{rank} of {len(board)}" if rank else "–", "top 5 advance"),
             ("2nd place", fmt(board[1]["score"], ",.1f") if len(board) > 1 else "–",
              html.escape(board[1]["player"]) if len(board) > 1 else ""),
             ("1st place", fmt(board[0]["score"], ",.1f") if board else "–",
              html.escape(board[0]["player"]) if board else "")]
    parts = [f"<style>{CSS}</style><h1>Renbu Merge: results</h1>",
             '<p class="sub">Generated from results.db by report.py. Qualifier closes Dec 18, 14:59 UTC.</p>',
             '<div class="cards">' + "".join(f"<div class=card><span>{a}</span><b>{b}</b><span>{c}</span></div>"
                                             for a, b, c in cards) + "</div>"]
    if tests:
        t = tests
        parts.append(f"<p class=sub>Tests: {t['passed']} passed, {t['failed']} failed ({t['created'][:16]}).</p>")
    if decision:
        parts.append(f"<h2>Next submission</h2><p>{html.escape(decision['text'])}</p>")
    parts.append("<h2>Leaderboard snapshot</h2>" + table(
        ["#", "Player", "Score", "Calls/game", "Moves/game", "Tokens"],
        [[str(i + 1), f"<b>{html.escape(b['player'])}</b>" if b["is_me"] else html.escape(b["player"]),
          fmt(b["score"], ",.1f"), fmt(b["calls"], ".1f"), fmt(b["moves"], ".1f"), fmt(b["tokens"])]
         for i, b in enumerate(board)]))
    parts.append("<h2>Renbu submissions</h2>" + table(
        ["Date", "Prompt", "Renbu score", "Rank", "Moves", "Calls", "Moves/call", "Reached 500",
         "Best 512+", "Note"],
        [[s["date"], html.escape(s["prompt_name"]), fmt(s["renbu_score"], ",.1f"), fmt(s["rank"], "d"),
          fmt(s["moves"]), fmt(s["calls"], ".1f"),
          fmt(s["moves"] / s["calls"] if s["n"] else None, ".2f"), pct(s["reached_500"]),
          pct(s["best_512"]), html.escape(s["note"] or "")] for s in subs]))
    parts.append("<h2>Model runs (Gemma 4 26B through OpenRouter)</h2>"
                 "<p class=sub>Fidelity: share of calls where the model asked for exactly the moves its "
                 "rule intends. Lost to mismatches: points per game, each mismatch replayed from the same "
                 "state with the rule's reply and with the model's, then perfect play. Click a run to see its "
                 "games and calls. Near misses: two dead replies in a row (a third ends the game).</p>" + table(
                     ["Version", "What changed", "Games", "Average", "Spread (sd / ±)", "Fidelity",
                      "Lost to mismatches", "Dead/game", "Near misses", "Moves", "Tokens in/out", "Cost",
                      "Fact accuracy"], models))
    parts.append("<h2>Simulator runs (rules played perfectly, no model)</h2>"
                 "<p class=sub>Difference is game by game against the baseline on the same games; "
                 "green when more than twice its ± (clearly better), red when clearly worse.</p>" + table(
                     ["Version", "What changed", "Games", "Average", "sd", "vs baseline", "Baseline",
                      "Moves", "Near misses"], sims))
    page = "<!DOCTYPE html><html><head><meta charset=utf-8><title>Renbu Merge results</title></head><body>"
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(page + "\n".join(parts) + "</body></html>")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
