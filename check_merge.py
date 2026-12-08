"""Check the model's "DOWN merge: X, LEFT merge: Y" line against the real board in a call log."""

import json
import re
import sys

from harness import slide_left

LINE = re.compile(r"DOWN merge:\s*(\d+)\s*,\s*LEFT merge:\s*(\d+)", re.IGNORECASE)


def true_values(board, rows):
    down = sum(board[2][k] for k in range(4) if board[2][k] and board[2][k] == board[3][k])
    left = sum(slide_left(board[r])[1] // 2 for r in rows)
    return down, left


def main():
    path, rows = sys.argv[1], (2, 3) if "nicolas_b" in sys.argv[1] else (3,)
    with open(path, encoding="utf-8") as f:
        calls = [json.loads(line) for line in f]
    exact = choice_ok = parsed = 0
    for c in calls:
        m = LINE.search(c["reply"])
        if not m:
            continue
        parsed += 1
        said = int(m.group(1)), int(m.group(2))
        real = true_values(c["board"], rows)
        exact += said == real
        choice_ok += (said[0] >= said[1]) == (real[0] >= real[1])
    print(f"{path}: {len(calls)} calls, {parsed} with a merge line, "
          f"numbers exactly right {exact}/{parsed}, DOWN-vs-LEFT choice right {choice_ok}/{parsed}")


if __name__ == "__main__":
    main()
