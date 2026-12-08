"""Renbu's fixed games: starting boards and the list of new tiles, from the public data file.

From the Data tab: each new tile goes on its listed cell (search_from: [x, y] from the top
left), or if that's taken, on the next empty cell after it, left to right and top to bottom.
Wrapping back to the top left when the scan passes the last cell is assumed, not documented.
"""

import json
import os

DEFAULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "public-v1.jsonl")


def load_games(path=DEFAULT_FILE):
    with open(path, encoding="utf-8") as f:
        return {g["id"]: g for g in map(json.loads, f)}


def start_board(game):
    n = game["size"]
    return [game["start"][r * n:(r + 1) * n] for r in range(n)]


def place_tile(board, game, index):
    """Put the index-th new tile of the game on the board, as Renbu does."""
    n = game["size"]
    x, y = game["search_from"][index]
    first = y * n + x
    for step in range(n * n):
        cell = (first + step) % (n * n)
        r, c = divmod(cell, n)
        if not board[r][c]:
            board[r][c] = game["next_tiles"][index]
            return
