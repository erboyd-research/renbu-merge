"""Local copy of Renbu's "Merge" game for testing prompts against Gemma 4 26B.

Rules follow https://renbu.ai/competitions/t0srm4o9bge (About and Data tabs): up to 10
moves per reply from the last <moves> block, moves that change nothing are skipped, new tile
after each move that changes the board, game ends when no move works, after 500 moves, after
200 calls, or after 3 replies in a row that change nothing. Games are Renbu's 20 public ones
(data/public-v1.jsonl), so the same moves give exactly the same game as on Renbu.

Usage:
  python harness.py prompt.txt --games 5             # public games 1-5
  python harness.py prompt.txt --fake "DOWN LEFT"     # no API calls, checks the engine
Env: GEMINI_API_KEY (Google AI Studio, thinking turned off like Renbu), or --base-url and
API_KEY for an OpenAI-compatible provider such as OpenRouter (check its thinking setting).
"""

import argparse
import http.client
import json
import os
import re
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from renbu_games import DEFAULT_FILE, load_games, place_tile, start_board

ALIASES = {"U": "UP", "D": "DOWN", "L": "LEFT", "R": "RIGHT",
           "UP": "UP", "DOWN": "DOWN", "LEFT": "LEFT", "RIGHT": "RIGHT"}
MAX_MOVES, MAX_CALLS, MAX_DEAD, MOVES_PER_REPLY, OUTPUT_LIMIT = 500, 200, 3, 10, 2000
BLOCKED_MARK = "[blocked by API: "
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".gemini_key")
OPENROUTER_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".openrouter_key")
OPENROUTER_URL = "https://openrouter.ai/api/v1"


def slide_left(row):
    tiles = [v for v in row if v]
    out, points, i = [], 0, 0
    while i < len(tiles):
        if i + 1 < len(tiles) and tiles[i] == tiles[i + 1]:
            out.append(tiles[i] * 2)
            points += tiles[i] * 2
            i += 2
        else:
            out.append(tiles[i])
            i += 1
    return out + [0] * (4 - len(out)), points


def apply_move(board, direction):
    flip = lambda b: [r[::-1] for r in b]
    transpose = lambda b: [list(r) for r in zip(*b)]
    pre, post = {
        "LEFT": (lambda b: b, lambda b: b),
        "RIGHT": (flip, flip),
        "UP": (transpose, transpose),
        "DOWN": (lambda b: flip(transpose(b)), lambda b: transpose(flip(b))),
    }[direction]
    rows, points = [], 0
    for row in pre(board):
        new_row, p = slide_left(row)
        rows.append(new_row)
        points += p
    return post(rows), points


def render(board):
    lines = ['Board 4x4, top row first ("." is empty):']
    lines += ["".join(f"{v if v else '.':>4}" for v in row) for row in board]
    return "\n".join(lines)


def last_block(tag, text):
    found = re.findall(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
    return found[-1] if found else None


def google_request(prompt, args):
    # Renbu runs with thinking off; on the Gemini API, Gemma 4 turns it off only with
    # thinkingLevel "minimal" (a thinkingBudget is rejected).
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": OUTPUT_LIMIT,
                                 "thinkingConfig": {"thinkingLevel": "minimal"}}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{args.model}:generateContent"
    headers = {"Content-Type": "application/json", "x-goog-api-key": args.key}
    return urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)


def google_reply(data):
    candidate = data["candidates"][0]
    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    reason = candidate.get("finishReason", "STOP")
    if not text and reason not in ("STOP", "MAX_TOKENS"):
        # Google's own output filter (e.g. RECITATION), which Renbu's provider may not have.
        text = f"{BLOCKED_MARK}{reason}]"
    usage = data.get("usageMetadata", {})
    return text, usage.get("promptTokenCount", 0), usage.get("candidatesTokenCount", 0), 0


def openai_request(prompt, args):
    body = {"model": args.model, "messages": [{"role": "user", "content": prompt}],
            "temperature": 0, "max_tokens": OUTPUT_LIMIT}
    if "openrouter.ai" in args.base_url:
        # Renbu runs Gemma with thinking off.
        body["reasoning"] = {"enabled": False}
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {args.key}"}
    return urllib.request.Request(args.base_url.rstrip("/") + "/chat/completions",
                                  data=json.dumps(body).encode(), headers=headers)


def openai_reply(data):
    usage = data.get("usage", {})
    return (data["choices"][0]["message"].get("content") or "",
            usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0), usage.get("cost", 0))


def call_model(prompt, args):
    if args.fake is not None:
        return f"<moves>{args.fake}</moves>", 0, 0, 0
    if args.base_url:
        req, parse = openai_request(prompt, args), openai_reply
    else:
        req, parse = google_request(prompt, args), google_reply
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                return parse(json.load(resp))
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or attempt == 5:
                raise SystemExit(f"API error {e.code}: {e.read().decode()[:500]}") from e
            problem = f"HTTP {e.code}"
        except (OSError, http.client.HTTPException) as e:  # URLError, SSL and socket errors are OSErrors
            if attempt == 5:
                raise SystemExit(f"API unreachable: {e}") from e
            problem = f"no response ({e})"
        wait = 10 * (attempt + 1)
        print(f"  [{problem}; retrying in {wait}s]", file=sys.stderr, flush=True)
        time.sleep(wait)
    raise SystemExit("API kept failing")


def bad_reply(requested, tokens_out, reply):
    if reply.startswith(BLOCKED_MARK):
        return f"Google's API blocked the reply ({reply[len(BLOCKED_MARK):-1]}), not the prompt's fault"
    if tokens_out >= OUTPUT_LIMIT - 10:
        return "reply hit the 2,000-token output limit"
    if not requested:
        return "reply had no valid moves"
    return None


def play(template, game, args, log):
    board = start_board(game)
    points = moves = calls = dead = tok_in = tok_out = 0
    notes, end = "", "no move can change the board"
    while True:
        if not any(apply_move(board, d)[0] != board for d in ("UP", "DOWN", "LEFT", "RIGHT")):
            break
        if moves >= MAX_MOVES or calls >= min(MAX_CALLS, args.max_calls):
            end = f"limit reached ({moves} moves, {calls} calls)"
            break
        prompt = template.replace("{board}", render(board)).replace("{notes}", notes)
        started = time.monotonic()
        reply, t_in, t_out, cost = call_model(prompt, args)
        secs = round(time.monotonic() - started, 1)
        calls += 1
        tok_in += t_in
        tok_out += t_out
        notes = (last_block("notes", reply) or "").strip()
        words = (last_block("moves", reply) or "").upper().split()
        requested = [ALIASES[w] for w in words if w in ALIASES][:MOVES_PER_REPLY]
        seen_board, moved = [row[:] for row in board], 0
        for d in requested:
            if moves >= MAX_MOVES:
                break
            new_board, p = apply_move(board, d)
            if new_board != board:
                board, points, moves, moved = new_board, points + p, moves + 1, moved + 1
                place_tile(board, game, moves - 1)
        dead = 0 if moved else dead + 1
        log.write(json.dumps({"game": game["id"], "call": calls, "requested": requested, "moved": moved,
                              "points": points, "board": seen_board, "secs": secs, "tokens_in": t_in,
                              "tokens_out": t_out, "cost": cost,
                              "reply": reply}) + "\n")
        log.flush()
        if dead >= MAX_DEAD:
            end = "3 replies in a row moved nothing"
            break
        problem = bad_reply(requested, t_out, reply)
        if args.fail_fast and problem:
            end = f"FAIL-FAST at call {calls}: {problem}"
            break
    result = {"type": "game", "game": game["id"], "points": points, "best": max(max(r) for r in board),
              "moves": moves, "calls": calls, "tokens_in": tok_in, "tokens_out": tok_out, "end": end}
    log.write(json.dumps(result) + "\n")
    return result


class LockedLog:
    """A log file that several games can write to at once, one whole line at a time."""

    def __init__(self, f):
        self.f, self.lock = f, threading.Lock()

    def write(self, text):
        with self.lock:
            self.f.write(text)

    def flush(self):
        with self.lock:
            self.f.flush()


def report(r):
    print(f"game {r['game']}: {r['points']} points, best tile {r['best']}, {r['moves']} moves, "
          f"{r['calls']} calls, ended: {r['end']}", flush=True)


def main():
    import sim  # imports harness, so not at the top

    ap = argparse.ArgumentParser()
    ap.add_argument("prompt_file")
    ap.add_argument("--games", type=int, default=3)
    ap.add_argument("--first-game", type=int, default=1)
    ap.add_argument("--games-file", default=DEFAULT_FILE)
    ap.add_argument("--max-calls", type=int, default=MAX_CALLS,
                    help="stop each game early, for quick comparisons")
    ap.add_argument("--fail-fast", action="store_true",
                    help="stop at the first reply with no valid moves or at the output limit")
    ap.add_argument("--fake", help="skip the API and always reply with these moves")
    ap.add_argument("--base-url", help="an OpenAI-compatible provider instead of Google's API")
    ap.add_argument("--openrouter", action="store_true",
                    help="use OpenRouter with the key in .openrouter_key (pass --model as OpenRouter names it)")
    ap.add_argument("--workers", type=int, default=1,
                    help="games played at once (for a paid provider; the free tier rate-limits)")
    ap.add_argument("--model", default="gemma-4-26b-a4b-it")
    ap.add_argument("--log", default="calls.jsonl")
    ap.add_argument("--rule", type=sim.rule_name,
                    help="the prompt's rule in sim.py, for fidelity and points lost")
    ap.add_argument("--note", default="", help="what changed in this version, stored in results.db")
    ap.add_argument("--no-db", action="store_true", help="don't record this run in results.db")
    args = ap.parse_args()
    if args.openrouter:
        args.base_url = OPENROUTER_URL
    key_file = OPENROUTER_KEY_FILE if args.openrouter else KEY_FILE
    args.key = os.environ.get("API_KEY" if args.openrouter else "GEMINI_API_KEY") or os.environ.get("API_KEY")
    if not args.key and os.path.exists(key_file):
        with open(key_file, encoding="utf-8-sig") as f:
            args.key = f.read().strip()
    if args.fake is None and not args.key:
        raise SystemExit("Set GEMINI_API_KEY (or API_KEY for another provider).")
    with open(args.prompt_file, encoding="utf-8") as f:
        template = f.read()
    results = []
    games = load_games(args.games_file)
    game_ids = list(range(args.first_game, args.first_game + args.games))
    for game_id in game_ids:
        if game_id not in games:
            raise SystemExit(f"No game {game_id} in {args.games_file}")
    with open(args.log, "w", encoding="utf-8") as f:
        log = LockedLog(f)
        if args.workers > 1:
            with ThreadPoolExecutor(args.workers) as ex:
                futures = [ex.submit(play, template, games[g], args, log) for g in game_ids]
                for future in as_completed(futures):
                    results.append(future.result())
                    report(results[-1])
        else:
            for game_id in game_ids:
                results.append(play(template, games[game_id], args, log))
                report(results[-1])
                if results[-1]["end"].startswith("FAIL-FAST"):
                    print("Stopping: this prompt failed the screen.")
                    break
    pts = [r["points"] for r in results]
    print(f"\naverage {statistics.mean(pts):.1f} points over {len(pts)} games "
          f"(Renbu ranks by this average); replies logged to {args.log}")
    if args.fake is None and not args.no_db:
        record(args, template, results)


def record(args, template, results):
    import db  # these import harness, so not at the top
    import metrics

    with open(args.log, encoding="utf-8") as f:
        calls = [r for r in map(json.loads, f) if "call" in r]
    run, game_rows, call_rows = metrics.summarize(results, calls, args.rule, args.games_file,
                                                   args.max_calls)
    run.update({"name": os.path.splitext(os.path.basename(args.prompt_file))[0], "note": args.note,
                "prompt_sha": db.sha(template), "prompt_text": template, "model": args.model,
                "games_file": os.path.basename(args.games_file), "log_file": args.log})
    run_id = db.save_model_run(run, game_rows, call_rows)
    print(metrics.describe(run))
    print(f"recorded as run {run_id} in results.db")


if __name__ == "__main__":
    main()
