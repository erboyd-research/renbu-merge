import pytest

from harness import (
    ALIASES,
    OUTPUT_LIMIT,
    apply_move,
    bad_reply,
    last_block,
    render,
    slide_left,
)
from renbu_games import place_tile, start_board


@pytest.mark.parametrize(("row", "out", "points"), [
    ([2, 2, 2, 2], [4, 4, 0, 0], 8),
    ([4, 4, 8, 0], [8, 8, 0, 0], 8),        # a merged tile doesn't merge again in the same move
    ([2, 0, 0, 2], [4, 0, 0, 0], 4),
    ([2, 4, 8, 16], [2, 4, 8, 16], 0),
    ([0, 0, 0, 0], [0, 0, 0, 0], 0),
    ([2, 2, 4, 0], [4, 4, 0, 0], 4),
])
def test_slide_left(row, out, points):
    assert slide_left(row) == (out, points)


def test_apply_move_directions():
    b = [[2, 0, 0, 2], [0, 0, 0, 0], [0, 0, 0, 0], [2, 0, 0, 0]]
    assert apply_move(b, "LEFT") == ([[4, 0, 0, 0], [0] * 4, [0] * 4, [2, 0, 0, 0]], 4)
    assert apply_move(b, "RIGHT") == ([[0, 0, 0, 4], [0] * 4, [0] * 4, [0, 0, 0, 2]], 4)
    assert apply_move(b, "UP") == ([[4, 0, 0, 2], [0] * 4, [0] * 4, [0] * 4], 4)
    assert apply_move(b, "DOWN") == ([[0] * 4, [0] * 4, [0] * 4, [4, 0, 0, 2]], 4)


def test_apply_move_does_not_change_input():
    b = [[2, 2, 0, 0], [0] * 4, [0] * 4, [0] * 4]
    apply_move(b, "LEFT")
    assert b == [[2, 2, 0, 0], [0] * 4, [0] * 4, [0] * 4]


def test_place_tile_scans_forward_and_wraps():
    game = {"size": 4, "search_from": [[3, 3]], "next_tiles": [4]}
    board = [[0] * 4 for _ in range(4)]
    board[3][3] = 2
    place_tile(board, game, 0)
    assert board[0][0] == 4                  # last cell taken: wraps to the top left


def test_place_tile_uses_its_cell_when_empty():
    game = {"size": 4, "search_from": [[1, 2]], "next_tiles": [2]}   # x=1, y=2
    board = [[0] * 4 for _ in range(4)]
    place_tile(board, game, 0)
    assert board[2][1] == 2


def test_start_board():
    game = {"size": 4, "start": [0] * 15 + [2]}
    assert start_board(game)[3][3] == 2


def test_last_block_takes_the_last():
    assert last_block("moves", "<moves>UP</moves> text <moves>LEFT</moves>") == "LEFT"
    assert last_block("moves", "no tags") is None


def test_render_format():
    b = [[0, 2, 0, 0], [0] * 4, [0] * 4, [128, 0, 0, 0]]
    lines = render(b).splitlines()
    assert lines[0] == 'Board 4x4, top row first ("." is empty):'
    assert lines[1] == "   .   2   .   ."
    assert lines[4] == " 128   .   .   ."


def test_aliases():
    assert ALIASES["U"] == "UP"
    assert "UPP" not in ALIASES


@pytest.mark.parametrize(("requested", "tokens", "reply", "problem"), [
    (["UP"], 50, "ok", None),
    ([], 50, "ok", "reply had no valid moves"),
    (["UP"], OUTPUT_LIMIT, "ok", "reply hit the 2,000-token output limit"),
])
def test_bad_reply(requested, tokens, reply, problem):
    assert bad_reply(requested, tokens, reply) == problem


def test_place_tile_on_the_last_cell():
    game = {"size": 4, "search_from": [[3, 3]], "next_tiles": [2]}
    board = [[0] * 4 for _ in range(4)]
    place_tile(board, game, 0)
    assert board[3][3] == 2
