"""Search move patterns in the simulator (perfect play), with escapes a prompt can really play.

Stages (each writes data/search/<stage>.json):
  cycles   every repeated cycle of 1-5 moves cut to 10, with every one-move or two-move escape in
           the directions it never uses; 150 games, then the top 60 on 1,000 (gen-7-1000)
  pairs    a cell check choosing between two of the 10 best cycles, over all 16 cells; 200 games,
           then the top 40 on 1,000
  confirm  the best rules from both stages on 6,000 new games (gen-31337-6000), paired against
           cell_escape and left_escape

  tree     a tree grown from left_cell (sim tree: rules). Level 1, one family at a time:
           A a second cell check inside one branch, B the reply after a stall (escape + moves)
           and the call after it, C a branch alternating two patterns on successive calls.
           200 games, then the top 40 per family on 1,000. Level 2 merges the top 5 of each
           family (A+B, A+C, B+C, A+B+C) on 1,000.
  tree-confirm  the best tree rules on both 6,000-game sets, paired against left_cell

Usage: python search.py cycles | pairs | confirm | tree | tree-confirm [--top 12] [--extra RULE ...]
"""

import argparse
import itertools
import json
import os
import statistics as st
from multiprocessing import Pool

import sim
from renbu_games import load_games

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "search")
SEARCH = os.path.join(HERE, "data", "gen-7-1000.jsonl")
CONFIRM = os.path.join(HERE, "data", "gen-31337-6000.jsonl")
FRESH = os.path.join(HERE, "data", "gen-4242-6000.jsonl")
_games = {}


def games(path):
    if path not in _games:
        _games[path] = list(load_games(path).values())
    return _games[path]


def escapes(letters):
    """Escape options for a pattern: each unused direction alone, and both orders of two."""
    missing = [c for c in sim.ESCAPE_ORDER if c not in letters]
    return [*missing, *("".join(p) for p in itertools.permutations(missing, 2))] if missing else [""]


def cycles():
    seen = set()
    for n in range(1, 6):
        for cyc in itertools.product("RLUD", repeat=n):
            s = ("".join(cyc) * 10)[:10]
            if len(set(s)) >= 2 and s not in seen:
                seen.add(s)
                yield from (f"pat:{s}:{e}" if e else f"pat:{s}" for e in escapes(s))


def _score(args):
    name, path, n = args
    return name, st.fmean(sim.play(sim.get_rule(name), g)["points"] for g in games(path)[:n])


def two_stage(pool, names, first, keep):
    r1 = sorted(pool.map(_score, [(x, SEARCH, first) for x in names], chunksize=8), key=lambda r: -r[1])
    r2 = pool.map(_score, [(x, SEARCH, 1000) for x, _ in r1[:keep]], chunksize=1)
    return sorted(r2, key=lambda r: -r[1])


def save(stage, rows):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"{stage}.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=0)


def load(stage):
    with open(os.path.join(OUT, f"{stage}.json"), encoding="utf-8") as f:
        return json.load(f)


def _confirm(args):
    name, g = args
    return name, sim.play(sim.get_rule(name), g)["points"]


BASE = {"c1": "r1c1", "E": "DLLULDLLUL", "F": "LULDLULDLU"}   # left_cell
KEY_ORDER = ["c1", "E", "F", "c2", "EE", "EF", "FE", "FF", "esc", "post"]
CELLS = [f"r{r}c{c}" for r in range(1, 5) for c in range(1, 5) if (r, c) != (1, 1)]


def tree_name(spec):
    return "tree:" + ",".join(f"{k}={spec[k]}" for k in KEY_ORDER if k in spec)


def tree_spec(name):
    return dict(part.split("=", 1) for part in name.split(":", 1)[1].split(","))


def pool(n=20):
    out = []
    for name, _ in load("cycles"):
        pat = name.split(":")[1]
        if pat not in out:
            out.append(pat)
    return out[:n]


def family_a(pats):
    """A second cell check that splits one branch: the new pattern on one side, the old on the other."""
    for side in "EF":
        old = BASE[side]
        for c2, q in itertools.product(CELLS, [p for p in pats if p != old]):
            for when_empty in (q, old):
                spec = {k: v for k, v in BASE.items() if k != side}
                spec |= {"c2": c2, side + "E": when_empty, side + "F": old if when_empty == q else q}
                yield spec


def family_b(pats):
    """What follows a stall: RIGHT then more moves in the same reply, and/or a set reply next call."""
    tails = [p[:9] for p in pats] + ["".join(t) for n in (1, 2, 3) for t in itertools.product("LUD", repeat=n)]
    for tail in dict.fromkeys(tails):
        yield BASE | {"esc": "R" + tail}
    for post in pats:
        yield BASE | {"post": post}
        for tail in pats:
            yield BASE | {"esc": "R" + tail[:9], "post": post}


def family_c(pats):
    """A branch that alternates two patterns on successive calls (a phase kept in the notes)."""
    for side in "EF":
        old = BASE[side]
        for q in pats:
            if q != old:
                yield BASE | {side: f"{old}/{q}"}
                yield BASE | {side: f"{q}/{old}"}
    for a, b in itertools.permutations(pats[:10], 2):
        yield BASE | {"F": f"{a}/{b}"}


def merge(*specs):
    """Combine changes to left_cell; None when two of them change the same part."""
    out = dict(BASE)
    for spec in specs:
        changed = {k: v for k, v in spec.items() if BASE.get(k) != v}
        for k, v in changed.items():
            if k in ("E", "F") and (k + "E") in out:
                for leaf in (k + "E", k + "F"):
                    if out[leaf] != BASE[k]:
                        continue
                    out[leaf] = v
                continue
            if k in ("E", "F") and out.get(k) != BASE[k]:
                return None
            if k in ("c2", "EE", "EF", "FE", "FF") and k in out and out[k] != v:
                return None
            if k in ("esc", "post") and k in out and out[k] != v:
                return None
            out[k] = v
        if any(k + "E" in out for k in "EF"):
            for side in "EF":
                if side + "E" in out:
                    out.pop(side, None)
    return out


def tree(pool_):
    pats = pool()
    levels = {}
    for fam, gen in (("A", family_a), ("B", family_b), ("C", family_c)):
        names = list(dict.fromkeys(tree_name(s) for s in gen(pats)))
        print(f"level 1 {fam}: {len(names)} rules", flush=True)
        levels[fam] = two_stage(pool_, names, 200, 40)
        save(f"tree_{fam}", levels[fam])
        for name, v in levels[fam][:5]:
            print(f"  {v:6.0f}  {name}", flush=True)
    top = {f: [tree_spec(n) for n, _ in levels[f][:5]] for f in "ABC"}
    mixes = []
    for fams in (("A", "B"), ("A", "C"), ("B", "C"), ("A", "B", "C")):
        for combo in itertools.product(*(top[f] for f in fams)):
            spec = merge(*combo)
            if spec is not None:
                mixes.append(tree_name(spec))
    mixes = [m for m in dict.fromkeys(mixes) if _valid(m)]
    print(f"level 2: {len(mixes)} merged rules", flush=True)
    rows = sorted(pool_.map(_score, [(x, SEARCH, 1000) for x in mixes], chunksize=1), key=lambda r: -r[1])
    save("tree_mix", rows)
    for name, v in rows[:5]:
        print(f"  {v:6.0f}  {name}", flush=True)


def _valid(name):
    try:
        sim.get_rule(name)
    except ValueError:
        return False
    return True


def tree_confirm(pool_, top, extra):
    rows = [r for f in ("A", "B", "C", "mix") for r in load(f"tree_{f}")]
    cands = [n for n, _ in sorted(rows, key=lambda r: -r[1])]
    names = list(dict.fromkeys(["left_cell", *extra, *cands[:top]]))
    out = []
    for path in (CONFIRM, FRESH):
        g = games(path)
        pts = {}
        for name, p in pool_.imap(_confirm, [(n, x) for n in names for x in g], chunksize=200):
            pts.setdefault(name, []).append(p)
        for name in names:
            d = [a - b for a, b in zip(pts[name], pts["left_cell"], strict=True)]
            out.append([name, os.path.basename(path), st.fmean(pts[name]), st.fmean(d),
                        st.stdev(d) / len(d) ** .5 if any(d) else 0.0])
    save("tree_confirm", out)
    for name in names:
        a, b = [r for r in out if r[0] == name]
        print(f"{a[3]:+5.0f} +/-{a[4]:3.0f}  {b[3]:+5.0f} +/-{b[4]:3.0f}   {name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["cycles", "pairs", "confirm", "tree", "tree-confirm"])
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--extra", nargs="*", default=[], type=sim.rule_name, help="more rules to confirm")
    args = ap.parse_args()
    with Pool() as pool:
        if args.stage == "tree":
            return tree(pool)
        if args.stage == "tree-confirm":
            return tree_confirm(pool, args.top, args.extra)
        if args.stage == "cycles":
            names = list(cycles())
            print(len(names), "cycle rules", flush=True)
            rows = two_stage(pool, names, 150, 60)
        elif args.stage == "pairs":
            top = []
            for name, _ in load("cycles"):
                pat = name.split(":")[1]
                if pat not in top:
                    top.append(pat)
            names = [f"cell:r{r}c{c}:{a}:{b}" for a, b in itertools.permutations(top[:10], 2)
                     for r in range(1, 5) for c in range(1, 5)]
            print(len(names), "cell-check rules", flush=True)
            rows = two_stage(pool, names, 200, 40)
        else:
            cands = sorted(load("cycles") + load("pairs"), key=lambda r: -r[1])[:args.top]
            names = list(dict.fromkeys(["cell_escape", "left_escape", *args.extra, *(n for n, _ in cands)]))
            g = games(CONFIRM)
            pts = {}
            for name, p in pool.imap(_confirm, [(n, x) for n in names for x in g], chunksize=200):
                pts.setdefault(name, []).append(p)
            rows = []
            for name in names:
                line = [name, st.fmean(pts[name])]
                for base in ("cell_escape", "left_escape"):
                    d = [a - b for a, b in zip(pts[name], pts[base], strict=True)]
                    line += [st.fmean(d), st.stdev(d) / len(d) ** .5 if any(d) else 0.0]
                rows.append(line)
            rows.sort(key=lambda r: -r[1])
            for r in rows:
                print(f"{r[0]:44s} {r[1]:6.0f}  vs cell {r[2]:+5.0f} +/-{r[3]:3.0f}  vs left {r[4]:+5.0f} +/-{r[5]:3.0f}")
            save(args.stage, rows)
            return
    save(args.stage, rows)
    for name, v in rows[:20]:
        print(f"{name:44s} {v:6.0f}")


if __name__ == "__main__":
    main()
