"""Compiled simulator (numba) for large rule searches. Same game as sim.py, game for game
(tests/test_fastsim.py), about 100 times faster.

A rule is a small program over what the model can read on the board, written as a string:
  LULDLULDLU                          the same reply every call
  r1c1=0[DLLULDLLUL|LULDLULDLU]       if cell r1c1 is empty, the first reply, else the second
  r1c1=0[DLLULDLULD|r4c2=0[LDLU..|LULD..]]   tests nest
  r4c1>=64[...|...]                   a cell holding 64 or more
  row4full[...|...], col1full[...|...] a row or column with no empty cell
  row4pair[...|...], col1pair[...|...] a row or column with two equal numbers next to each other
                                      (empty cells between them ignored: a merge is available)
  anyrowpair[...|...], anycolpair[...] some row (column) has such a pair: LEFT/RIGHT (UP/DOWN) merges
  r4c1max[...|...]                    that cell holds the board's largest number (ties count)
  ...!R                               the reply after a stall (default: one direction no reply uses,
                                      in L, R, D, U order, as sim.escape_moves)
Replies may be shorter than 10 moves.

Usage: import fastsim; g = fastsim.load("data/gen-7-1000.jsonl"); fastsim.scores(["LULDLULDLU"], g)
Needs numba: uv run --no-project --with numba python ...
"""

import json
import re

import numba as nb
import numpy as np

DIR = {"U": 0, "D": 1, "L": 2, "R": 3}
LINES = np.array([
    [[c, 4 + c, 8 + c, 12 + c] for c in range(4)],          # UP: toward row 1
    [[12 + c, 8 + c, 4 + c, c] for c in range(4)],          # DOWN
    [[4 * r, 4 * r + 1, 4 * r + 2, 4 * r + 3] for r in range(4)],   # LEFT
    [[4 * r + 3, 4 * r + 2, 4 * r + 1, 4 * r] for r in range(4)],   # RIGHT
], dtype=np.int64)
MAX_MOVES, MAX_CALLS, MAX_DEAD = 500, 200, 3
MAX_SEQ, MAX_NODES = 10, 20
LEAF, IS_EMPTY, AT_LEAST, ROW_FULL, COL_FULL, ROW_PAIR, COL_PAIR = 0, 1, 2, 3, 4, 5, 6
ANY_ROW_PAIR, ANY_COL_PAIR, IS_MAX = 7, 8, 9
EMPTY_LE, CAN_MOVE, NO_MOVE = 10, 11, 12   # emp<=K[: at most K empty cells; canL[ / noL[: LEFT does / does not change the board
LINE_KIND = {("row", "full"): ROW_FULL, ("col", "full"): COL_FULL, ("row", "pair"): ROW_PAIR, ("col", "pair"): COL_PAIR}


# ---------- games ----------

def load(path, limit=None):
    """Games file -> (starts [G,16], tiles [G,500], search_from cell index [G,500])."""
    with open(path, encoding="utf-8") as f:
        games = [json.loads(line) for line in f]
    games = games[:limit] if limit else games
    starts = np.array([g["start"] for g in games], dtype=np.int32)
    tiles = np.array([g["next_tiles"][:MAX_MOVES] for g in games], dtype=np.int32)
    sf = np.array([[y * 4 + x for x, y in g["search_from"][:MAX_MOVES]] for g in games], dtype=np.int32)
    return starts, tiles, sf


# ---------- rules ----------

def _escape(esc, leaves):
    if esc:
        return esc
    used = "".join(leaves)
    missing = [c for c in "LRDU" if c not in used]
    return missing[0] if missing else ""


def parse(text):
    """Rule string -> (nodes [MAX_NODES,5]: kind, cell, value, yes, no; seqs; lens; escape seq index)."""
    body, _, esc = text.partition("!")
    nodes, seqs = [], []

    def node(s, i):
        emp = re.match(r"emp<=(\d+)\[", s[i:])
        if emp:
            return test(s, i, emp, EMPTY_LE, 0, int(emp.group(1)))
        can = re.match(r"(can|no)([LRUD])\[", s[i:])
        if can:
            return test(s, i, can, CAN_MOVE if can.group(1) == "can" else NO_MOVE, DIR[can.group(2)], 0)
        anyp = re.match(r"any(row|col)pair\[", s[i:])
        if anyp:
            return test(s, i, anyp, ANY_ROW_PAIR if anyp.group(1) == "row" else ANY_COL_PAIR, 0, 0)
        line = re.match(r"(row|col)([1-4])(full|pair)\[", s[i:])
        mx = re.match(r"r([1-4])c([1-4])max\[", s[i:])
        if mx:
            return test(s, i, mx, IS_MAX, (int(mx.group(1)) - 1) * 4 + int(mx.group(2)) - 1, 0)
        m = re.match(r"r([1-4])c([1-4])(=0|>=(\d+))\[", s[i:])
        if line:
            return test(s, i, line, LINE_KIND[line.group(1), line.group(3)], int(line.group(2)) - 1, 0)
        if not m:
            j = i
            while j < len(s) and s[j] in DIR:
                j += 1
            if j == i or j - i > MAX_SEQ:
                raise ValueError(f"bad reply at {i} in {text!r}")
            seqs.append(s[i:j])
            nodes.append([LEAF, 0, 0, 0, len(seqs) - 1])
            return len(nodes) - 1, j
        cell = (int(m.group(1)) - 1) * 4 + int(m.group(2)) - 1
        kind, value = (IS_EMPTY, 0) if m.group(3) == "=0" else (AT_LEAST, int(m.group(4)))
        return test(s, i, m, kind, cell, value)

    def test(s, i, m, kind, cell, value):
        me = len(nodes)
        nodes.append([kind, cell, value, 0, 0])
        yes, i = node(s, i + m.end())
        if s[i] != "|":
            raise ValueError(f"expected | at {i} in {text!r}")
        no, i = node(s, i + 1)
        if s[i] != "]":
            raise ValueError(f"expected ] at {i} in {text!r}")
        nodes[me][3], nodes[me][4] = yes, no
        return me, i + 1

    root, end = node(body, 0)
    if end != len(body) or root != 0 or len(nodes) > MAX_NODES:
        raise ValueError(f"bad rule {text!r}")
    seqs.append(_escape(esc, seqs))
    return nodes, seqs


def compile_rules(texts):
    n = len(texts)
    nodes = np.zeros((n, MAX_NODES, 5), dtype=np.int32)
    seqs = np.zeros((n, MAX_NODES + 1, MAX_SEQ), dtype=np.int32)
    lens = np.zeros((n, MAX_NODES + 1), dtype=np.int32)
    esc = np.zeros(n, dtype=np.int32)
    for k, t in enumerate(texts):
        nd, sq = parse(t)
        nodes[k, :len(nd)] = nd
        for j, s in enumerate(sq):
            lens[k, j] = len(s)
            seqs[k, j, :len(s)] = [DIR[c] for c in s]
        esc[k] = len(sq) - 1
    return nodes, seqs, lens, esc


# ---------- engine ----------

@nb.njit(cache=True)
def _move(b, d, out):
    """Slide board b (int32[16], tile values) in direction d, in place. Returns (moved, points)."""
    moved, pts = False, 0
    for li in range(4):
        n = 0
        for k in range(4):
            v = b[LINES[d, li, k]]
            if v:
                out[n] = v
                n += 1
        res0 = res1 = res2 = res3 = 0
        k = i = 0
        while i < n:
            if i + 1 < n and out[i] == out[i + 1]:
                v = out[i] * 2
                pts += v
                i += 2
            else:
                v = out[i]
                i += 1
            if k == 0:
                res0 = v
            elif k == 1:
                res1 = v
            elif k == 2:
                res2 = v
            else:
                res3 = v
            k += 1
        for k, v in enumerate((res0, res1, res2, res3)):
            idx = LINES[d, li, k]
            if b[idx] != v:
                moved = True
                b[idx] = v
    return moved, pts


@nb.njit(cache=True)
def _can_move(b, d):
    for li in range(4):
        seen_empty, prev = False, -1
        for k in range(4):
            v = b[LINES[d, li, k]]
            if v == 0:
                seen_empty = True
            else:
                if seen_empty or v == prev:
                    return True
                prev = v
    return False


@nb.njit(cache=True)
def _place(b, tile, start):
    for step in range(16):
        c = (start + step) % 16
        if b[c] == 0:
            b[c] = tile
            return


@nb.njit(cache=True)
def _line_test(b, kind, line):
    """Row/column tests: full (no empty cell), or a pair (two equal numbers next to each other,
    empty cells between them ignored)."""
    prev, full, pair = 0, True, False
    for k in range(4):
        v = b[4 * line + k] if kind == ROW_FULL or kind == ROW_PAIR else b[line + 4 * k]
        if v == 0:
            full = False
        else:
            if v == prev:
                pair = True
            prev = v
    return full if kind == ROW_FULL or kind == COL_FULL else pair


@nb.njit(cache=True)
def _choose(b, nodes, eps=0.0):
    """The reply index the rule picks; with eps > 0 each read gives the wrong answer with that
    chance (the model misreading the board)."""
    i = 0
    while nodes[i, 0] != LEAF:
        kind, cell, value = nodes[i, 0], nodes[i, 1], nodes[i, 2]
        if kind == IS_EMPTY:
            hit = b[cell] == 0
        elif kind == AT_LEAST:
            hit = b[cell] >= value
        elif kind == IS_MAX:
            hit = b[cell] == b.max()
        elif kind == EMPTY_LE:
            e = 0
            for c in range(16):
                if b[c] == 0:
                    e += 1
            hit = e <= value
        elif kind == CAN_MOVE:
            hit = _can_move(b, cell)
        elif kind == NO_MOVE:
            hit = not _can_move(b, cell)
        elif kind == ANY_ROW_PAIR or kind == ANY_COL_PAIR:
            line_kind = ROW_PAIR if kind == ANY_ROW_PAIR else COL_PAIR
            hit = False
            for line in range(4):
                if _line_test(b, line_kind, line):
                    hit = True
                    break
        else:
            hit = _line_test(b, kind, cell)
        if eps > 0.0 and np.random.random() < eps:
            hit = not hit
        i = nodes[i, 3] if hit else nodes[i, 4]
    return nodes[i, 4]


@nb.njit(cache=True)
def play(start, tiles, sf, nodes, seqs, lens, esc, eps=0.0):
    """One game -> (points, moves, calls, best tile). eps: chance each board read is wrong
    (0 = perfect execution)."""
    b = start.copy()
    out = np.zeros(4, dtype=np.int32)
    points = moves = calls = dead = 0
    last = -1
    while True:
        alive = False
        for d in range(4):
            if _can_move(b, d):
                alive = True
                break
        if not alive or moves >= MAX_MOVES or calls >= MAX_CALLS:
            break
        s = esc if last == 0 else _choose(b, nodes, eps)
        calls += 1
        moved = 0
        for k in range(lens[s]):
            if moves >= MAX_MOVES:
                break
            m, p = _move(b, seqs[s, k], out)
            if m:
                points += p
                moves += 1
                moved += 1
                _place(b, tiles[moves - 1], sf[moves - 1])
        dead = 0 if moved else dead + 1
        last = moved
        if dead >= MAX_DEAD:
            break
    return points, moves, calls, b.max()


@nb.njit(parallel=True, cache=True)
def _all(starts, tiles, sf, nodes, seqs, lens, esc, eps):
    n_r, n_g = nodes.shape[0], starts.shape[0]
    res = np.zeros((n_r, n_g, 4), dtype=np.int32)
    for job in nb.prange(n_r * n_g):
        r, g = job // n_g, job % n_g
        if eps > 0.0:
            np.random.seed(job)
        p, m, c, best = play(starts[g], tiles[g], sf[g], nodes[r], seqs[r], lens[r], esc[r], eps)
        res[r, g, 0], res[r, g, 1], res[r, g, 2], res[r, g, 3] = p, m, c, best
    return res


def results(texts, games, eps=0.0):
    """[rules, games, 4]: points, moves, calls, best tile. eps: per-read misread chance."""
    nodes, seqs, lens, esc = compile_rules(texts)
    return _all(*games, nodes, seqs, lens, esc, eps)


def scores(texts, games, eps=0.0):
    """[rules, games] points."""
    return results(texts, games, eps)[:, :, 0]
