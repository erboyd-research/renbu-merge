"""Write viewer/run-<id>.html: one model run's games and calls, worst games first.

Usage: python viewer.py 61 [62 ...]   (report.py also writes viewers for recent runs)
"""

import html
import json
import os
import sys

import db

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "viewer")

PAGE = """<!DOCTYPE html><html><head><meta charset=utf-8><title>Run %(id)s · %(name)s</title><style>
body{font:14px/1.45 system-ui,sans-serif;margin:1.5rem auto;max-width:1100px;padding:0 1rem;color:#1d1d1f}
h1{font-size:1.3rem;margin:0} .sub{color:#6e6e73;margin:.2rem 0 1rem}
table{border-collapse:collapse;width:100%%} th,td{padding:.3rem .45rem;border-bottom:1px solid #e5e5ea;text-align:right}
th{color:#6e6e73;font-weight:600;text-align:right} td.l,th.l{text-align:left}
tr.game{cursor:pointer} tr.game:hover{background:#f5f5f7}
.bad{color:#c62828;font-weight:600} .good{color:#1a7f37}
.board{font:12px/1.15 ui-monospace,monospace;white-space:pre;margin:0}
details summary{cursor:pointer;color:#0066cc} pre.reply{white-space:pre-wrap;font:12px ui-monospace,monospace;
background:#f5f5f7;padding:.4rem;border-radius:6px;margin:.3rem 0 0}
label{margin-left:1rem;color:#6e6e73}
</style></head><body>
<a href="../report.html">&larr; report</a>
<h1>Run %(id)s · %(name)s</h1><p class=sub>%(note)s<br>%(summary)s</p>
<p class=sub>Games sorted by points lost to mismatches (each mismatch replayed: the rule's reply vs the model's,
then perfect play). Click a game to see its calls.<label><input type=checkbox id=only checked> only mismatches</label></p>
<table id=games><tr><th class=l>Game</th><th>Points</th><th>Perfect play</th><th>Lost to mismatches</th>
<th>Mismatches</th><th>Calls</th><th>Moves</th><th class=l>Ended</th></tr></table>
<div id=calls></div>
<script>
const G = %(games)s, C = %(calls)s;
const fmt = n => n == null ? "–" : n.toLocaleString();
const grid = b => JSON.parse(b).map(r => r.map(v => String(v || ".").padStart(5)).join("")).join("\\n");
function showGame(id) {
  const only = document.getElementById("only").checked;
  const rows = C[id].filter(c => !only || c.exact === 0);
  let h = `<h2>Game ${id}</h2><table><tr><th class=l>Call</th><th class=l>Board seen</th><th class=l>Model asked</th>
    <th class=l>Rule intended</th><th>Moved</th><th>Cost</th><th class=l>Reply</th></tr>`;
  for (const c of rows) {
    const cls = c.exact === 0 ? "bad" : "";
    h += `<tr><td class=l>${c.call}</td><td class=l><pre class=board>${grid(c.board)}</pre></td>
      <td class="l ${cls}">${c.requested || "(none)"}</td><td class=l>${c.intended ?? "–"}</td><td>${c.moved}</td>
      <td class="${c.mismatch_pts > 0 ? "bad" : c.mismatch_pts < 0 ? "good" : ""}">${fmt(c.mismatch_pts)}</td>
      <td class=l><details><summary>reply</summary><pre class=reply></pre></details></td></tr>`;
  }
  const el = document.getElementById("calls");
  el.innerHTML = h + "</table>" + (rows.length ? "" : "<p class=sub>No mismatches in this game.</p>");
  el.querySelectorAll("pre.reply").forEach((p, i) => p.textContent = rows[i].reply);
  el.scrollIntoView();
}
const t = document.getElementById("games");
for (const g of G) {
  const tr = t.insertRow();
  tr.className = "game";
  tr.innerHTML = `<td class=l>${g.game_id}</td><td>${fmt(g.points)}</td><td>${fmt(g.ideal_points)}</td>
    <td class="${g.mismatch_cost > 0 ? "bad" : ""}">${fmt(g.mismatch_cost)}</td><td>${fmt(g.mismatches)}</td>
    <td>${g.calls}</td><td>${g.moves}</td><td class=l>${g.end_reason}</td>`;
  tr.onclick = () => showGame(g.game_id);
}
document.getElementById("only").onchange = () => {
  const h = document.querySelector("#calls h2");
  if (h) showGame(+h.textContent.split(" ")[1]);
};
</script></body></html>"""


def write(run_id):
    with db.connect() as con:
        run = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        games = [dict(r) for r in con.execute(
            "SELECT game_id, points, ideal_points, mismatch_cost, mismatches, calls, moves, end_reason "
            "FROM games WHERE run_id = ? ORDER BY COALESCE(mismatch_cost, 0) DESC, points", (run_id,))]
        calls = {}
        for r in con.execute("SELECT game_id, call, board, requested, intended, exact, moved, mismatch_pts, reply "
                             "FROM calls WHERE run_id = ? ORDER BY game_id, call", (run_id,)):
            calls.setdefault(r["game_id"], []).append(dict(r))
    if run is None or run["kind"] != "model":
        raise SystemExit(f"No model run {run_id} in results.db")
    summary = f"{run['n_games']} games · average {run['mean']:,.0f}"
    if run["fidelity_exact"] is not None:
        summary += (f" · fidelity {run['fidelity_exact']:.1%} · points lost to mismatches "
                    f"{run['mismatch_cost'] or 0:,.1f} per game")
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, f"run-{run_id}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(PAGE % {"id": run_id, "name": html.escape(run["name"] or ""), "note": html.escape(run["note"] or ""),
                        "summary": summary, "games": json.dumps(games),
                        "calls": json.dumps(calls).replace("</", "<\\/")})
    return path


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(write(int(arg)))
