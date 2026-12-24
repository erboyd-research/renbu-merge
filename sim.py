"""Play prompt rules with no model ("perfect execution"), on any games file, fast.

A rule is the Python twin of a prompt: rule(board, prev_board, call) -> the moves the prompt
asks the model to reply with. prev_board is the board seen on the previous call (None on the
first), which is what a prompt's notes carry.

Usage:
  python sim.py --games-file data/gen-31337-6000.jsonl cell_escape cell blind_escape
The first rule is the baseline; others are compared with it game by game (paired).
"""

import argparse
import json
import os
import re
import statistics
from multiprocessing import Pool

from harness import MAX_CALLS, MAX_DEAD, MAX_MOVES, MOVES_PER_REPLY, apply_move
from renbu_games import DEFAULT_FILE, load_games, place_tile, start_board

DIRS = ("UP", "DOWN", "LEFT", "RIGHT")
D_FIRST = ["DOWN", "RIGHT", "UP", "RIGHT", "DOWN", "RIGHT", "UP", "RIGHT", "DOWN", "RIGHT"]
U_FIRST = ["UP", "RIGHT", "DOWN", "RIGHT", "UP", "RIGHT", "DOWN", "RIGHT", "UP", "RIGHT"]
BLIND = ["RIGHT", "UP", "RIGHT", "DOWN", "RIGHT", "UP", "RIGHT", "DOWN", "RIGHT", "UP"]
BLIND_LEFT = ["LEFT", "UP", "LEFT", "DOWN", "LEFT", "UP", "LEFT", "DOWN", "LEFT", "UP"]


def can_move(board, d):
    return apply_move(board, d)[0] != board


def empty_cells(board):
    return sum(v == 0 for row in board for v in row)


def cell_pattern(board):
    return D_FIRST if board[3][2] == 0 else U_FIRST


def stalled(board, prev):
    return prev is not None and prev == board


def blind(board, prev, call):
    return BLIND


def blind_escape(board, prev, call):
    return ["LEFT"] if stalled(board, prev) else BLIND


def left_escape(board, prev, call):
    """prompts/left_escape.txt: the blind pattern mirrored, RIGHT when the board did not change."""
    return ["RIGHT"] if stalled(board, prev) else BLIND_LEFT


def cell(board, prev, call):
    return cell_pattern(board)


def cell_escape(board, prev, call):
    return ["LEFT"] if stalled(board, prev) else cell_pattern(board)


def cell_valid(board, prev, call):
    """Escape in the same reply: LEFT when RIGHT, UP and DOWN all change nothing."""
    if not any(can_move(board, d) for d in ("RIGHT", "UP", "DOWN")):
        return ["LEFT"]
    return cell_pattern(board)


def cell_valid_escape(board, prev, call):
    """Both escapes: notes (stalled) and the same-reply check. Plays like cell_valid when perfect."""
    return ["LEFT"] if stalled(board, prev) else cell_valid(board, prev, call)


def batch(rule, length, short=None, crowded=4):
    """Cut a rule's reply to `length` moves, or to `short` when `crowded` or fewer cells are empty."""

    def cut(board, prev, call):
        moves = rule(board, prev, call)
        n = short if short is not None and empty_cells(board) <= crowded else length
        return moves if moves == ["LEFT"] else moves[:n]

    return cut


def tail_fallback(tail):
    """No notes: end every reply with fallback moves, which are skipped when they change nothing."""

    def rule(board, prev, call):
        return cell_pattern(board)[:10 - len(tail)] + tail

    return rule


def escape_with(reply):
    def rule(board, prev, call):
        return reply if stalled(board, prev) else cell_pattern(board)

    return rule


def escape_then_pattern(board, prev, call):
    return ["LEFT"] + cell_pattern(board)[:9] if stalled(board, prev) else cell_pattern(board)


class PlanRule:
    """cell_escape played a few moves per reply: the 10-move plan is cut into groups, and the groups
    not yet played are carried to the next call (in the prompt's notes). Stateful: one per game."""

    def __init__(self, groups=(3, 3, 4)):
        self.groups, self.plan = groups, []

    def split(self, moves):
        out, i = [], 0
        for n in self.groups:
            out.append(moves[i:i + n])
            i += n
        return out

    def __call__(self, board, prev, call):
        if call == 0:
            self.plan = []
        if stalled(board, prev):
            self.plan = []
            return ["LEFT"]
        if not self.plan:
            self.plan = self.split(cell_pattern(board))
        return self.plan.pop(0)


RULES = {"blind": blind, "blind_escape": blind_escape, "left_escape": left_escape, "cell": cell,
         "cell_escape": cell_escape, "cell_valid": cell_valid,
         "cell_valid_escape": cell_valid_escape}
RULES.update({"cell_tail_L": tail_fallback(["LEFT"]), "cell_tail_LR": tail_fallback(["LEFT", "RIGHT"]),
              "cell_tail_LRDU": tail_fallback(["LEFT", "RIGHT", "DOWN", "UP"]),
              "cell_escape_LR": escape_with(["LEFT", "RIGHT"]),
              "cell_escape_LRDU": escape_with(["LEFT", "RIGHT", "DOWN", "UP"]),
              "cell_escape_Lpattern": escape_then_pattern})
RULES["cell_plan3"] = PlanRule((3, 4, 3))
for _n in (2, 3, 4, 5, 6, 7, 8, 9):
    RULES[f"cell_escape_len{_n}"] = batch(cell_escape, _n)
for _short in (2, 4, 6):
    RULES[f"cell_escape_crowded{_short}"] = batch(cell_escape, 10, short=_short)


def play(rule, game, max_calls=MAX_CALLS, start=None, first_reply=None):
    """One game with perfect execution. Returns the same fields the harness reports.

    start: a state from the middle of a game (board, prev, points, moves, calls, dead), to play
    on from there; first_reply: the reply to play first instead of the rule's.
    """
    s = start or {"board": start_board(game), "prev": None, "points": 0, "moves": 0, "calls": 0, "dead": 0}
    board, prev = [row[:] for row in s["board"]], s["prev"]
    points, moves, calls, dead, near_misses = s["points"], s["moves"], s["calls"], s["dead"], 0
    end = "no move can change the board"
    while any(can_move(board, d) for d in DIRS):
        if moves >= MAX_MOVES or calls >= max_calls:
            end = f"limit reached ({moves} moves, {calls} calls)"
            break
        reply = first_reply if first_reply is not None else rule(board, prev, calls)
        first_reply = None
        prev, moved = [row[:] for row in board], 0
        calls += 1
        for d in reply[:MOVES_PER_REPLY]:
            if moves >= MAX_MOVES:
                break
            new_board, p = apply_move(board, d)
            if new_board != board:
                board, points, moves, moved = new_board, points + p, moves + 1, moved + 1
                place_tile(board, game, moves - 1)
        dead = 0 if moved else dead + 1
        near_misses += dead == MAX_DEAD - 1
        if dead >= MAX_DEAD:
            end = "3 replies in a row moved nothing"
            break
    return {"game": game["id"], "points": points, "best": max(max(r) for r in board),
            "moves": moves, "calls": calls, "dead": dead, "near_misses": near_misses, "end": end}


LETTERS = {"R": "RIGHT", "L": "LEFT", "U": "UP", "D": "DOWN"}
ESCAPE_ORDER = "LRDU"


def escape_moves(escape, *patterns):
    """The reply after a stall: the escape letters given, or else one move in the first direction
    (L, R, D, U order) that no pattern uses. A stall means every direction the pattern plays is
    blocked, so only a direction it never plays can move the board."""
    if escape:
        return [LETTERS[c] for c in escape]
    missing = [c for c in ESCAPE_ORDER if all(c not in p for p in patterns)]
    return [LETTERS[missing[0]]] if missing else []


def pattern_rule(letters, escape=""):
    """'pat:LULDLULDLU' (escape RIGHT, the only unused direction) or 'pat:LDLDLDLDLD:R': the same
    reply every call, and the escape when the board did not change."""
    moves, esc = [LETTERS[c] for c in letters], escape_moves(escape, letters)
    return lambda board, prev, call: esc if stalled(board, prev) else moves


def cell_pair_rule(cell, if_empty, if_full, escape=""):
    """'cell:r4c3:DRURDRURDR:URDRURDRUR': one reply when that cell is empty, the other when not."""
    r, c = int(cell[1]) - 1, int(cell[3]) - 1
    a, b = [LETTERS[x] for x in if_empty], [LETTERS[x] for x in if_full]
    esc = escape_moves(escape, if_empty, if_full)

    def rule(board, prev, call):
        if stalled(board, prev):
            return esc
        return a if board[r][c] == 0 else b

    return rule


RULES["left_cell"] = cell_pair_rule("r1c1", "DLLULDLLUL", "LULDLULDLU")   # prompts/left_cell.txt

TREE_KEYS = {"c1", "c2", "E", "F", "EE", "EF", "FE", "FF", "esc", "post"}


class TreeRule:
    """'tree:c1=r1c1,E=...,F=...[,c2=rRcC,FE=...,FF=...][,esc=...][,post=...]', one per game.

    c1 empty picks leaf E, else F. With c2, a leaf given as two keys (FE/FF or EE/EF) is split
    again by whether c2 is empty. A leaf 'A/B' alternates A and B on successive calls (a phase
    the prompt carries in its notes; escapes don't advance it). esc is the reply after a stall
    (default: one unused direction); post, if given, is the reply on the call right after an
    escape.
    """

    def __init__(self, spec):
        kv = dict(part.split("=", 1) for part in spec.split(","))
        if not set(kv) <= TREE_KEYS or "c1" not in kv:
            raise ValueError(f"bad tree spec {spec!r}")
        self.c1, self.c2 = self._cell(kv["c1"]), self._cell(kv["c2"]) if "c2" in kv else None
        self.leaves = {k: [[LETTERS[x] for x in p] for p in kv[k].split("/")]
                       for k in ("E", "F", "EE", "EF", "FE", "FF") if k in kv}
        for side in "EF":
            split = {side + "E", side + "F"} & set(self.leaves)
            if split and (len(split) < 2 or self.c2 is None or side in self.leaves):
                raise ValueError(f"leaf {side} needs c2 and both {side}E and {side}F in {spec!r}")
            if not split and side not in self.leaves:
                raise ValueError(f"no leaf for {side} in {spec!r}")
        letters = [p for k in self.leaves for p in kv[k].split("/")] + [kv.get("post", "")]
        self.esc = escape_moves(kv.get("esc", ""), *letters)
        self.post = [LETTERS[x] for x in kv["post"]] if "post" in kv else None
        self.phase, self.escaped = 0, False

    @staticmethod
    def _cell(text):
        return int(text[1]) - 1, int(text[3]) - 1

    def leaf(self, board):
        side = "E" if board[self.c1[0]][self.c1[1]] == 0 else "F"
        if side in self.leaves:
            return self.leaves[side]
        r, c = self.c2
        return self.leaves[side + ("E" if board[r][c] == 0 else "F")]

    def __call__(self, board, prev, call):
        if call == 0:
            self.phase, self.escaped = 0, False
        if stalled(board, prev):
            self.escaped = True
            return self.esc
        if self.escaped and self.post is not None:
            self.escaped = False
            return self.post
        self.escaped = False
        patterns = self.leaf(board)
        self.phase += 1
        return patterns[(self.phase - 1) % len(patterns)]


RULES["left_cell2"] = TreeRule("c1=r1c1,E=DLLULDLULD,c2=r4c2,FE=LDLULDLULD,FF=LULDLULDLU")   # prompts/left_cell2.txt


def corner32(board, prev, call):
    """Wave 7 rule (fastsim r3c3>=32[col4full[UUUUUUUUUU|LULDLULULD]|r2c1>=256[LDLULDLULD|LULDLULDLU]]!RDLD).
    A 32 or more at row 3 cell 3 means the big tiles have drifted right: with the right column full,
    UP packs it; otherwise a LEFT-heavy reply pulls them back. Else row 2 cell 1 holding 256 or more
    (the largest tile sits there) picks the LEFT DOWN order that keeps it."""
    if stalled(board, prev):
        return [LETTERS[c] for c in "RDLD"]
    if board[2][2] >= 32:
        letters = "UUUUUUUUUU" if all(row[3] for row in board) else "LULDLULULD"
    else:
        letters = "LDLULDLULD" if board[1][0] >= 256 else "LULDLULDLU"
    return [LETTERS[c] for c in letters]


RULES["corner32"] = corner32   # prompts/corner32.txt


def corner32b(board, prev, call):
    """corner32 without the right-column read, its UP-led reply easy to tell apart from the others for
    Gemma (fastsim r3c3>=32[ULULDLULUL|r2c1>=256[LDLULDLULD|LULDLULDLU]]!RDLD)."""
    if stalled(board, prev):
        return [LETTERS[c] for c in "RDLD"]
    if board[2][2] >= 32:
        letters = "ULULDLULUL"
    else:
        letters = "LDLULDLULD" if board[1][0] >= 256 else "LULDLULDLU"
    return [LETTERS[c] for c in letters]


RULES["corner32b"] = corner32b   # prompts/corner32b.txt


def corner64(board, prev, call):
    """Wave 8 decision-list winner (fastsim r3c3>=32[DLULULDLUL|r2c2>=64[LDLULDLULD|LULDLULDLU]]!RDLD):
    row 3 cell 3 holding 32 or more, then row 2 cell 2 holding 64 or more, each with its own reply."""
    if stalled(board, prev):
        return [LETTERS[c] for c in "RDLD"]
    if board[2][2] >= 32:
        letters = "DLULULDLUL"
    else:
        letters = "LDLULDLULD" if board[1][1] >= 64 else "LULDLULDLU"
    return [LETTERS[c] for c in letters]


RULES["corner64"] = corner64   # prompts/corner64.txt


def corner64_6(board, prev, call):
    """corner64 with each reply cut to its first 6 moves (Wave 10): the board is read about 80 times
    a game instead of 46 (fastsim r3c3>=32[DLULUL|r2c2>=64[LDLULD|LULDLU]]!RDLD)."""
    if stalled(board, prev):
        return [LETTERS[c] for c in "RDLD"]
    return corner64(board, prev, call)[:6]


RULES["corner64_6"] = corner64_6   # prompts/corner64_6.txt


def corner64s(board, prev, call):
    """Wave 10 winner: corner64's two checks with short replies found by search
    (fastsim r3c3>=32[LULUL|r2c2>=64[LDLULLDL|LLULLDLU]]!RDLLD)."""
    if stalled(board, prev):
        letters = "RDLLD"
    elif board[2][2] >= 32:
        letters = "LULUL"
    else:
        letters = "LDLULLDL" if board[1][1] >= 64 else "LLULLDLU"
    return [LETTERS[c] for c in letters]


RULES["corner64s"] = corner64s   # prompts/corner64s.txt


class DecisionList:
    """A fastsim decision list such as r3c3>=32[LULUL|r2c2>=64[LDLULLDL|LLULLDLU]]!RDLLD: cell checks
    ("=0" empty, ">=N" N or more, "=rXcY" the same number as another cell, neither empty) in priority
    order, each with its reply, then the default reply, then the reply after a stall. Portfolio rules
    (data/portfolio.json) are played through this. A pair check's at_least is the other cell (row, col);
    "<N" (holds a number below N; empty is no) is stored as -N, "<=N" (empty or at most N) as ("le", N)."""

    def __init__(self, text):
        body, _, self.esc = text.partition("!")
        self.tests = []
        while "[" in body:
            m = re.fullmatch(r"r(\d)c(\d)(=0|>=\d+|<=\d+|<\d+|==?r\dc\d)\[([LRUD]+)\|(.*)\]", body)
            if not m:
                raise ValueError(f"not a decision list: {text!r}")
            r, c, check, reply, body = m.groups()
            if check == "=0":
                at_least = 0
            elif "r" in check:
                at_least = (int(check[-3]) - 1, int(check[-1]) - 1)
            elif check.startswith("<="):
                at_least = ("le", int(check[2:]))
            elif check.startswith("<"):
                at_least = -int(check[1:])
            else:
                at_least = int(check[2:])
            self.tests.append((int(r) - 1, int(c) - 1, at_least, reply))
        if not re.fullmatch(r"[LRUD]+", body) or not re.fullmatch(r"[LRUD]+", self.esc):
            raise ValueError(f"not a decision list: {text!r}")
        self.default = body

    @staticmethod
    def holds(board, r, c, at_least):
        if isinstance(at_least, tuple) and at_least[0] == "le":
            return board[r][c] <= at_least[1]
        if isinstance(at_least, tuple):
            return board[r][c] != 0 and board[r][c] == board[at_least[0]][at_least[1]]
        if at_least < 0:
            return 0 < board[r][c] < -at_least
        return board[r][c] >= at_least if at_least else board[r][c] == 0

    def letters(self, board):
        for r, c, at_least, reply in self.tests:
            if self.holds(board, r, c, at_least):
                return reply
        return self.default

    def trap(self, board):
        """Boards where a check is easy to get wrong: the cell holds a number just under its threshold."""
        return any(isinstance(at_least, int) and at_least > 0 and 0 < board[r][c] < at_least
                   and board[r][c] >= at_least // 8 for r, c, at_least, _ in self.tests)

    def __call__(self, board, prev, call):
        letters = self.esc if stalled(board, prev) else self.letters(board)
        return [LETTERS[x] for x in letters]


PORTFOLIO_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "portfolio.json")


def portfolio():
    """{name: decision list text} for the Wave 11 portfolio prompts (prompts/portfolio/NAME.txt)."""
    if not os.path.exists(PORTFOLIO_FILE):
        return {}
    with open(PORTFOLIO_FILE, encoding="utf-8") as f:
        return json.load(f)


def get_rule(name):
    """A named rule from RULES or the portfolio, or a rule written out in its name (pat:, cell:, tree:, dl:)."""
    if name in RULES:
        return RULES[name]
    if name in portfolio():
        return DecisionList(portfolio()[name])
    kind, *parts = name.split(":")
    if kind == "pat" and len(parts) in (1, 2):
        return pattern_rule(*parts)
    if kind == "cell" and len(parts) in (3, 4):
        return cell_pair_rule(*parts)
    if kind == "tree" and len(parts) == 1:
        return TreeRule(parts[0])
    if kind == "dl":
        return DecisionList(name[3:])
    raise ValueError(f"unknown rule {name!r}")


def rule_name(name):
    """argparse type: check a rule name and keep it as text."""
    try:
        get_rule(name)
    except (ValueError, KeyError, IndexError) as e:
        raise argparse.ArgumentTypeError(str(e)) from e
    return name


def _job(args):
    name, game = args
    return play(get_rule(name), game)


def run(name, games, pool=None):
    jobs = [(name, g) for g in games]
    return pool.map(_job, jobs, chunksize=50) if pool else list(map(_job, jobs))


def paired(results, base):
    """Mean difference from the baseline over the same games, and its standard error."""
    d = [a["points"] - b["points"] for a, b in zip(results, base, strict=True)]
    se = statistics.stdev(d) / len(d) ** .5 if len(d) > 1 else 0.0
    return statistics.mean(d), se


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("rules", nargs="+", type=rule_name, help="names in RULES, or pat:LETTERS[:ESCAPE], or cell:rRcC:A:B[:ESCAPE]")
    ap.add_argument("--games-file", default=DEFAULT_FILE)
    ap.add_argument("--note", default="", help="what changed, stored with each run")
    ap.add_argument("--no-db", action="store_true")
    args = ap.parse_args()
    games = list(load_games(args.games_file).values())
    base = None
    with Pool() as pool:
        for name in args.rules:
            res = run(name, games, pool)
            pts = [r["points"] for r in res]
            line = (f"{name:28s} mean {statistics.mean(pts):6.0f}  sd {statistics.pstdev(pts):5.0f}  "
                    f"moves {statistics.mean(r['moves'] for r in res):5.1f}")
            delta = None
            if base is None:
                base = res
            else:
                delta = paired(res, base)
                line += f"  vs {args.rules[0]} {delta[0]:+5.0f} +/-{delta[1]:3.0f}"
            print(line, flush=True)
            if not args.no_db:
                import db
                db.save_sim_run(name, args.games_file, res, args.note, args.rules[0], delta)


if __name__ == "__main__":
    main()
