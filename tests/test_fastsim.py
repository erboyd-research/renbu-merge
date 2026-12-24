import json

import pytest

numba = pytest.importorskip("numba")

import fastsim
import sim

GAMES = "data/gen-7-1000.jsonl"
PAIRS = [  # fastsim rule string, sim.py rule
    ("r1c1=0[DLLULDLLUL|LULDLULDLU]", "left_cell"),
    ("r1c1=0[DLLULDLULD|r4c2=0[LDLULDLULD|LULDLULDLU]]", "left_cell2"),
    ("r4c3=0[DRURDRURDR|URDRURDRUR]!L", "cell_escape"),
    ("RURDRURDRU!L", "blind_escape"),
    ("LULDLULDLU!R", "left_escape"),
    ("LDLDLDLDLD", "pat:LDLDLDLDLD"),
    ("r3c3>=32[col4full[UUUUUUUUUU|LULDLULULD]|r2c1>=256[LDLULDLULD|LULDLULDLU]]!RDLD", "corner32"),
    ("r3c3>=32[ULULDLULUL|r2c1>=256[LDLULDLULD|LULDLULDLU]]!RDLD", "corner32b"),
    ("r3c3>=32[DLULULDLUL|r2c2>=64[LDLULDLULD|LULDLULDLU]]!RDLD", "corner64"),
    ("r3c3>=32[DLULUL|r2c2>=64[LDLULD|LULDLU]]!RDLD", "corner64_6"),
    ("r3c3>=32[LULUL|r2c2>=64[LDLULLDL|LLULLDLU]]!RDLLD", "corner64s"),
    ("r3c3>=32[LULUL|r2c2>=64[LDLULLDL|LLULLDLU]]!RDLLD", "dl:r3c3>=32[LULUL|r2c2>=64[LDLULLDL|LLULLDLU]]!RDLLD"),
    ("r1c1=0[DLLULDL|r4c2>=8[ULDLUL|LULDLULD]]!RDLD", "dl:r1c1=0[DLLULDL|r4c2>=8[ULDLUL|LULDLULD]]!RDLD"),
]


@pytest.fixture(scope="module")
def games():
    with open(GAMES, encoding="utf-8") as f:
        raw = [json.loads(line) for _, line in zip(range(300), f)]
    return raw, fastsim.load(GAMES, limit=300)


@pytest.mark.parametrize(("text", "name"), PAIRS)
def test_matches_sim_game_for_game(games, text, name):
    raw, arrays = games
    fast = fastsim.results([text], arrays)[0]
    for g, row in zip(raw, fast, strict=True):
        ref = sim.play(sim.get_rule(name), g)
        assert (row[0], row[1], row[2], row[3]) == (ref["points"], ref["moves"], ref["calls"], ref["best"])


def test_short_replies_and_thresholds_parse():
    nodes, seqs = fastsim.parse("r4c1>=64[LD|r2c2=0[U|LUL]]!R")
    assert [n[0] for n in nodes] == [fastsim.AT_LEAST, fastsim.LEAF, fastsim.IS_EMPTY, fastsim.LEAF, fastsim.LEAF]
    assert nodes[0][2] == 64 and seqs == ["LD", "U", "LUL", "R"]


@pytest.mark.parametrize("bad", ["", "LULX", "r1c1=0[LU|", "r5c1=0[L|U]", "LULDLULDLUL", "r1c1=0[L|U]D"])
def test_bad_rules_rejected(bad):
    with pytest.raises(ValueError):
        fastsim.parse(bad)


def test_default_escape_is_unused_direction():
    assert fastsim.parse("LULD")[1][-1] == "R"
    assert fastsim.parse("LURD")[1][-1] == ""


@pytest.mark.parametrize(("test", "board", "expect"), [
    ("row4full", [0] * 12 + [2, 4, 8, 16], "yes"),
    ("row4full", [0] * 12 + [2, 0, 8, 16], "no"),
    ("col1full", [2, 0, 0, 0, 4, 0, 0, 0, 8, 0, 0, 0, 16, 0, 0, 0], "yes"),
    ("row4pair", [0] * 12 + [2, 0, 2, 16], "yes"),   # empty cell between: LEFT merges them
    ("row4pair", [0] * 12 + [2, 4, 2, 4], "no"),
    ("col2pair", [0, 8, 0, 0, 0, 8, 0, 0, 0, 2, 0, 0, 0, 4, 0, 0], "yes"),
    ("col2pair", [0, 8, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 8, 0, 0], "no"),
])
def test_line_tests(test, board, expect):
    import numpy as np
    nodes, _, _, _ = fastsim.compile_rules([f"{test}[U|D]"])
    seq = fastsim._choose(np.array(board, dtype=np.int32), nodes[0])
    assert ("yes" if seq == 0 else "no") == expect
