import argparse
import io
import json
import statistics

import pytest

import bootstrap
import harness
import metrics
import sim
from gen_games import make_games

EMPTY = [[0] * 4 for _ in range(4)]
STUCK_RIGHT = [[0, 0, 2, 4], [0, 0, 4, 2], [0, 0, 2, 4], [0, 0, 4, 2]]   # only LEFT moves


def test_cell_rule_reads_bottom_row_third_cell():
    b = [row[:] for row in EMPTY]
    assert sim.cell(b, None, 0) == sim.D_FIRST
    b[3][2] = 2
    assert sim.cell(b, None, 0) == sim.U_FIRST


def test_escape_only_when_board_repeats():
    b = [[2, 0, 0, 0]] + [[0] * 4 for _ in range(3)]
    assert sim.cell_escape(b, None, 0) == sim.D_FIRST          # no notes on the first call
    assert sim.cell_escape(b, [r[:] for r in b], 1) == ["LEFT"]
    assert sim.cell_escape(b, EMPTY, 1) == sim.D_FIRST


def test_cell_valid_escapes_in_the_same_reply():
    assert sim.cell_valid(STUCK_RIGHT, None, 0) == ["LEFT"]


def test_batch_cuts_but_keeps_escape():
    rule = sim.batch(sim.cell_escape, 4)
    assert rule(EMPTY, None, 0) == sim.D_FIRST[:4]
    assert rule(STUCK_RIGHT, STUCK_RIGHT, 1) == ["LEFT"]


def test_batch_crowded():
    rule = sim.batch(sim.cell_escape, 10, short=2, crowded=4)
    full = [[2, 4, 8, 16], [4, 8, 16, 32], [8, 16, 32, 64], [0, 0, 0, 2]]   # 3 empty cells
    assert len(rule(full, None, 0)) == 2
    assert len(rule(EMPTY, None, 0)) == 10


def test_gen_games_deterministic():
    a, b = make_games(3, 5), make_games(3, 5)
    assert a == b
    assert [g["id"] for g in a] == [1, 2, 3]
    assert all(len(g["next_tiles"]) == 500 and sum(map(bool, g["start"])) == 2 for g in a)


def test_play_ends_and_respects_limits():
    g = make_games(1, 1)[0]
    r = sim.play(sim.cell_escape, g)
    assert r["moves"] <= harness.MAX_MOVES and r["calls"] <= harness.MAX_CALLS
    assert sim.play(sim.cell_escape, g, max_calls=3)["calls"] == 3


def test_play_from_a_start_state_continues_the_same_game():
    g = make_games(1, 2)[0]
    full = sim.play(sim.blind, g)
    start = {"board": sim.start_board(g), "prev": None, "points": 0, "moves": 0, "calls": 0, "dead": 0}
    assert sim.play(sim.blind, g, start=start) == full
    assert sim.play(sim.blind, g, start=start, first_reply=sim.BLIND) == full


def test_three_dead_replies_end_the_game():
    g = make_games(1, 3)[0]
    r = sim.play(lambda b, p, c: ["LEFT"], g)
    assert r["end"] in ("3 replies in a row moved nothing", "no move can change the board")


def _fake_run(reply_moves, game, rule_name):
    """Play a game through the real harness with a fixed reply, and score the log."""
    args = argparse.Namespace(fake=" ".join(reply_moves), max_calls=harness.MAX_CALLS, fail_fast=False)
    log = io.StringIO()
    result = harness.play("{board}", game, args, log)
    rows = [json.loads(x) for x in log.getvalue().splitlines()]
    calls = [r for r in rows if "call" in r]
    return result, calls


def test_metrics_perfect_model_loses_nothing(tmp_path):
    games = make_games(3, 7)
    path = tmp_path / "g.jsonl"
    path.write_text("\n".join(json.dumps(g) for g in games))
    results, calls = [], []
    for g in games:
        r, c = _fake_run(sim.BLIND, g, "blind")
        results.append(r)
        calls += c
    run, game_rows, call_rows = metrics.summarize(results, calls, "blind", str(path))
    assert run["fidelity_exact"] == 1.0
    assert run["pts_lost"] == 0
    assert run["mismatch_cost"] == 0
    assert all(g["points"] == g["ideal_points"] for g in game_rows)
    assert len(call_rows) == sum(r["calls"] for r in results)


def test_mismatch_cost_matches_whole_game_loss(tmp_path):
    """A model that always plays the blind cycle, scored against the cell rule: summed per-mismatch
    costs are not the game loss in general, but each one is a real replay difference."""
    games = make_games(2, 11)
    path = tmp_path / "g.jsonl"
    path.write_text("\n".join(json.dumps(g) for g in games))
    results, calls = [], []
    for g in games:
        r, c = _fake_run(sim.BLIND, g, "cell")
        results.append(r)
        calls += c
    run, _game_rows, call_rows = metrics.summarize(results, calls, "cell", str(path))
    assert run["fidelity_exact"] < 1.0
    mis = [c for c in call_rows if not c["exact"]]
    assert all(c["mismatch_pts"] is not None for c in mis)
    assert all(c["mismatch_pts"] is None for c in call_rows if c["exact"])


def test_model_facts_parsing():
    reply = "Corner: 128\nEmpty: 7\nValid: right, up and LEFT\nSafe: UP\n<moves>UP</moves>"
    f = metrics.model_facts(reply)
    assert f == {"corner": "128", "empty": "7", "valid": ["LEFT", "RIGHT", "UP"], "safe": "UP"}
    assert metrics.model_facts("<moves>UP</moves>") is None


def test_true_facts():
    t = metrics.true_facts(STUCK_RIGHT, ["LEFT"])
    assert t == {"corner": "2", "empty": "8", "valid": ["LEFT"], "safe": "LEFT"}


def test_bootstrap_no_difference():
    r = bootstrap.chances([0] * 100, 4000.0, 0.0, [3999.0, 4001.0])
    assert r["median"] == 4000.0
    assert r["p"] == {3999.0: 1.0, 4001.0: 0.0}


def test_bootstrap_shift_and_spread():
    diffs = [-1000, 1000] * 50
    r = bootstrap.chances(diffs, 4000.0, 100.0, [4100.0])
    assert abs(r["median"] - 4100) < 120
    assert 0.35 < r["p"][4100.0] < 0.65
    assert statistics.mean(diffs) == 0


def test_db_roundtrip(temp_db):
    run_id = temp_db.save_model_run({"name": "x", "mean": 1.0}, [{"game_id": 1, "points": 5}],
                                    [{"game_id": 1, "call": 1, "reply": "r"}])
    with temp_db.connect() as con:
        assert con.execute("SELECT name, mean FROM runs WHERE id = ?", (run_id,)).fetchone()[:] == ("x", 1.0)
        assert con.execute("SELECT points FROM games WHERE run_id = ?", (run_id,)).fetchone()[0] == 5
        assert con.execute("SELECT reply FROM calls WHERE run_id = ?", (run_id,)).fetchone()[0] == "r"


def _log_with_one_deviation(rule, game, at_call, reply):
    """Rows like the harness writes, for a 'model' that follows rule except on one call."""
    board, prev, points, moves, rows = sim.start_board(game), None, 0, 0, []
    for call in range(1, harness.MAX_CALLS + 1):
        if not any(sim.can_move(board, d) for d in sim.DIRS) or moves >= harness.MAX_MOVES:
            break
        requested = reply if call == at_call else rule(board, prev, call - 1)
        seen, moved = [r[:] for r in board], 0
        for d in requested:
            new, p = harness.apply_move(board, d)
            if new != board and moves < harness.MAX_MOVES:
                board, points, moves, moved = new, points + p, moves + 1, moved + 1
                sim.place_tile(board, game, moves - 1)
        rows.append({"game": game["id"], "call": call, "requested": list(requested), "moved": moved,
                     "points": points, "board": seen, "tokens_out": 0, "reply": ""})
        prev = seen
    result = {"game": game["id"], "points": points, "best": max(max(r) for r in board), "moves": moves,
              "calls": len(rows), "end": "test"}
    return result, rows


def test_one_mismatch_costs_exactly_the_game_loss(tmp_path):
    games = make_games(4, 13)
    path = tmp_path / "g.jsonl"
    path.write_text("\n".join(json.dumps(g) for g in games))
    for g in games:
        res, rows = _log_with_one_deviation(sim.cell_escape, g, 5, ["LEFT", "UP"])
        _run, game_rows, _ = metrics.summarize([res], rows, "cell_escape", str(path))
        assert game_rows[0]["mismatches"] == 1
        assert game_rows[0]["mismatch_cost"] == game_rows[0]["ideal_points"] - game_rows[0]["points"]


def test_import_renbu_games_replaces_and_averages(temp_db, tmp_path):
    path = tmp_path / "sub.raw"
    path.write_text("1,1000,128,800,100,12,0;2,3000,256,2000,300,33,1")
    assert temp_db.import_renbu_games(7, str(path)) == (2, 2000)
    assert temp_db.import_renbu_games(7, str(path)) == (2, 2000)
    with temp_db.connect() as con:
        rows = con.execute("SELECT item, points, no_move_replies FROM renbu_games WHERE submission_id = 7").fetchall()
    assert [tuple(r) for r in rows] == [(1, 1000, 0), (2, 3000, 1)]


def test_fit_variants_are_deterministic_and_shaped():
    import fit
    a = fit.make_games(3, 1, 0.1, "bottom_row")
    assert a == fit.make_games(3, 1, 0.1, "bottom_row")
    assert all(y == 3 for g in a for _x, y in g["search_from"])
    assert all(t == 2 for g in fit.make_games(2, 1, 0.0, "uniform") for t in g["next_tiles"])


def test_original_2048_placement_fills_an_empty_cell():
    import fit
    g = fit.make_games(1, 5, 0.1, "original_2048")[0]
    board = [[2, 4, 2, 4], [4, 2, 4, 2], [2, 4, 2, 4], [4, 2, 4, 0]]
    sim.place_tile(board, g, 0)
    assert board[3][3] == g["next_tiles"][0]


def test_fit_distance_is_zero_on_target():
    import fit
    target = {"x": (10.0, 2.0)}
    assert fit.distance({"x": (10.0, 0.0)}, target)[0] == 0
    assert fit.distance({"x": (14.0, 0.0)}, target)[0] == 4


def test_pattern_escape_is_the_unused_direction():
    assert sim.escape_moves("", "LULDLULDLU") == ["RIGHT"]
    assert sim.escape_moves("", "DRURDRURDR", "URDRURDRUR") == ["LEFT"]
    assert sim.escape_moves("", "LDLDLDLDLD") == ["RIGHT"]
    assert sim.escape_moves("UR", "LDLDLDLDLD") == ["UP", "RIGHT"]
    assert sim.escape_moves("", "LRUDLRUDLR") == []


def test_named_patterns_play_like_the_prompt_rules():
    for g in make_games(5, 21):
        assert sim.play(sim.get_rule("pat:LULDLULDLU"), g) == sim.play(sim.left_escape, g)
        assert sim.play(sim.get_rule("pat:RURDRURDRU"), g) == sim.play(sim.blind_escape, g)
        assert sim.play(sim.get_rule("cell:r4c3:DRURDRURDR:URDRURDRUR"), g) == sim.play(sim.cell_escape, g)


def test_tree_with_one_cell_plays_like_left_cell():
    for g in make_games(5, 22):
        tree = sim.get_rule("tree:c1=r1c1,E=DLLULDLLUL,F=LULDLULDLU")
        assert sim.play(tree, g) == sim.play(sim.get_rule("left_cell"), g)


def test_tree_second_cell_splits_one_branch():
    rule = sim.get_rule("tree:c1=r1c1,E=DDDDDDDDDD,c2=r1c2,FE=UUUUUUUUUU,FF=LLLLLLLLLL")
    board = [[0, 0, 0, 0] for _ in range(4)]
    assert rule(board, None, 0)[0] == "DOWN"
    board[0][0] = 2
    assert rule(board, None, 1)[0] == "UP"
    board[0][1] = 4
    assert rule(board, None, 2)[0] == "LEFT"
    assert rule.esc == ["RIGHT"]


def test_tree_alternation_skips_escapes_and_post_follows_escape():
    rule = sim.get_rule("tree:c1=r1c1,E=UUUUUUUUUU,F=UUUUUUUUUU/DDDDDDDDDD,esc=RL,post=LLLLLLLLLL")
    a = [[2, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]
    b = [[2, 4, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0], [0, 0, 0, 0]]
    assert rule(a, None, 0)[0] == "UP"
    assert rule(b, a, 1)[0] == "DOWN"
    assert rule(b, b, 2) == ["RIGHT", "LEFT"]
    assert rule(a, b, 3)[0] == "LEFT"
    assert rule(b, a, 4)[0] == "UP"


def test_tree_rejects_a_branch_without_its_second_cell():
    with pytest.raises(ValueError):
        sim.get_rule("tree:c1=r1c1,E=LLLLLLLLLL,FE=UUUUUUUUUU,FF=DDDDDDDDDD")
    with pytest.raises(ValueError):
        sim.get_rule("tree:c1=r1c1,E=LLLLLLLLLL")


def test_dashboard_export_shapes_calls_and_hides_sim_prompts(temp_db, tmp_path, monkeypatch):
    import dashboard

    run_id = temp_db.save_model_run(
        {"name": "m", "kind": "model", "mean": 10.0, "prompt_text": "p"},
        [{"game_id": 1, "points": 10}],
        [{"game_id": 1, "call": 1, "board": "[[2,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,4]]", "reply": "miss",
          "requested": "LEFT UP", "intended": "LEFT DOWN", "exact": 0, "moved": 1, "points": 4},
         {"game_id": 1, "call": 2, "board": "[[0,0,0,0],[0,0,0,0],[0,0,0,0],[0,0,0,0]]", "reply": "ok",
          "requested": "RIGHT", "intended": "RIGHT", "exact": 1, "moved": 0, "points": 0}])
    with temp_db.connect() as con:
        con.execute("INSERT INTO runs (kind, name, prompt_text) VALUES ('sim', 's', 'secret')")
        rows = dashboard.calls(con, run_id)
        data = dashboard.summary(con)
    assert rows[0] == [1, 1, [2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 4], "LU", "LD", 0, 1, 4, "miss"]
    assert rows[1][8] == 0
    assert [r["prompt_text"] for r in data["runs"]] == ["p", None]
    monkeypatch.setattr(dashboard, "OUT", str(tmp_path / "out"))
    monkeypatch.setattr(dashboard.db, "DB_FILE", temp_db.DB_FILE)
    dashboard.main()
    text = (tmp_path / "out" / f"calls-{run_id}.js").read_text(encoding="utf-8")
    assert text.startswith("window.RENBU_CALLS = window.RENBU_CALLS || {};")
