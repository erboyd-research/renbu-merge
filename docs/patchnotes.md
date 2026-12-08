# Renbu Merge: patch notes

Scores are Renbu's qualifier average over 75 hidden games unless noted. "Local" means the harness on Renbu's 20 public games. "New games" means generated games that use the same tile rule.

## Before (state at the start of today's wave)

**Score history:** 3,697.1 (rule-based, was 2nd, fell to 5th) → 4,064.1 (3rd) → 4,170.8.

**Tooling**
- `harness.py` emulates Renbu's Merge game. Since switching to Renbu's published tile rule (`renbu_games.py`, `data/public-v1.jsonl`) it matches Renbu exactly. Replaying the real game #12 reproduced 528 points, and the 4,064 prompt scored the same locally (4,453) as in simulation.
- Calls Gemma 4 26B through the Gemini API with thinking off. Retries on errors and logs every call.
- **Fail-fast screen:** stops a prompt at its first reply with no moves, a reply that hits the 2,000-token limit, or a reply blocked by the API. This makes broken prompts cheap.
- **Tournament plan:** screen at 10 calls, compare survivors at 60 calls on points and on how often the first move matches the rule (`check.py`), then full games only for the top one or two. The screen and the 60-call comparison were run by hand; the automated bracket script (`bracket.py`) was designed but not built.
- `sim.py` plays move strategies with no model, for fast strategy searches.

**Prompts on Renbu**
- `blind_rurd.txt`: ignore the board and always play `RIGHT UP RIGHT DOWN RIGHT UP RIGHT DOWN RIGHT UP`. Renbu 4,064.1 (local 4,453).
- `blind_escape.txt`: the same pattern, plus a stall escape. The model copies the board into its notes, and if the next board is identical it plays LEFT once. Renbu 4,170.8 (local 4,644.6).

## After (today's wave, updated as we go)

**Tooling**
- **OpenRouter support:** `harness.py --openrouter` reads the key from the gitignored `.openrouter_key` and turns thinking off. Results matched Google's free tier.
- **Parallel games:** `--workers N` plays N games at once. A full 20-game run now takes minutes and costs under $1, against 10+ hours on the free tier.
- **Testing method:** search candidates on one set of generated games, then confirm on 6,000 others, comparing each candidate with the current prompt on the same games (about ±34 points precision). 20 public games alone are too noisy (about ±600).

**Prompts**
- `cell_escape.txt` (not yet submitted): keeps the stall escape, then reads one cell. If the bottom row's third cell is empty it plays `DOWN RIGHT UP RIGHT…`, otherwise `UP RIGHT DOWN RIGHT…`.
  - +180 ± 34 over `blind_escape.txt` on 6,000 independent new games.
  - Local 5,057.2, and the model followed the rule on 809 of 810 calls.
  - Expected on Renbu: about 4,300–4,350, just above Haru's 4,298.8.

**Tested and rejected**
- Lookahead prompts, where the model compares plans by working out boards: about 84% right on sample boards, about 1,900 points in real games.
- Longer blind cycles, second board facts, shorter replies, one-move lookahead facts, and early/late-game switches: none beat `cell_escape.txt` on independent games.
- Nicolas's described rule (compare row 3/row 4 merges, DOWN-LEFT vs LEFT-DOWN): about 2,400–3,600 in simulation under either reading, so his 5,209.8 needs more than that rule.

**Score:** pending the `cell_escape.txt` submission.

## Wave 2 (Dec 7, from the plan: metrics, 2x2, sweep, bloat, bootstrap, log)

**Tooling**
- `results.db` (SQLite) records every run, game and model call, plus Renbu submissions, leaderboard snapshots and submit decisions. `python report.py` turns it into `report.html`, one page with where we stand and a row per version.
- Every model run now reports fidelity (model's moves vs the rule's intended moves), points lost (perfect execution on the same games minus the model's score), dead replies and near misses (two dead in a row), moves survived, tokens per call and cost. Prompts are paired with their Python twin in `sim.py` through `--rule`.
- `gen_games.py` writes generated games in Renbu's format: `data/gen-2026-500.jsonl` (500 seeds for model runs) and `data/gen-31337-6000.jsonl` (the 6,000 confirm seeds).
- `bootstrap.py`: chance of beating a score on Renbu's 75 hidden games, from game-by-game differences against an already submitted prompt.
- Budget: the OpenRouter key has a $10 limit ($8.88 left at the start of the wave), so the 6,000-game confirm is done with perfect execution in the simulator, and model mistakes are measured on the 500-seed model runs.

**Findings**
- Moves per call (perfect execution, 6,000 seeds): 10 is best. 8: −128, 6: −177, 4: −120, 9: −871, 7: −1,605, 5: −1,740, 3: −3,232, 2: −3,052. Odd lengths end the cycle on UP or DOWN; at length 2, DOWN RIGHT / UP RIGHT alone fills the board (only 0.3% of games reach the 200-call limit). Short batches when 4 or fewer cells are empty: −113.
- Fallback: ending every reply with LEFT (no notes) loses 2,800–3,500, because LEFT is then played every call. As the stall reply, LEFT, LEFT RIGHT, LEFT RIGHT DOWN UP and LEFT plus the pattern all score the same (±8). The single LEFT escape stays.
- Notes escape is worth +154 ± 10 over the same rule with no notes (perfect execution).
- Reasoning lines (screen on 3 games): with corner/empty/valid/safe lines only 58% of calls (38% with notes) asked for the intended moves; the model guessed the Safe move by copying the example. Adding an explicit "Bottom row third cell:" line raised it to 92% (79% with notes). Empty-cell counts were right only about 35% of the time.
- Bootstrap, `cell_escape` against the submitted `blind_escape`: expected 4,353 on Renbu (90% range 3,839–4,857). P(beat 4,170.8) 72%, P(beat Haru 4,298.8) 57%, P(beat Sika 4,894.6) 4%.
- Two-direction corner cycles (RIGHT DOWN…) score about 2,100: the RIGHT UP RIGHT DOWN family stays.
- Leaderboard tokens are total output tokens over the 75 games: Sika writes about 57 tokens per call, Haru about 15, Nicolas about 240, us about 71.

- Short replies lose only because each reply restarts the cycle. If notes carried the position in the cycle, replies of 3 to 8 moves score the same as the 10-move blind cycle (about −180 vs `cell_escape`, 3,000 seeds), and checking the cell only at the start of each 10-move block with 5–6 moves per reply ties `cell_escape` (+6 ± 8). At 3 moves per reply that is about 123 calls per game, close to Nicolas's 117.
- How `cell_escape` games end (perfect play, 500 seeds): 16% reach the 500-move limit. The biggest tile sits in the right column 97% of the time but in a corner only 3%: the UP/DOWN alternation keeps it in the middle rows. At death the left two columns are mostly 2s, 4s and 8s (6.3 of 8 cells).
- Decision-tree search (side session): adding one more cell check to `cell_escape` won on training games but lost on 3,000 new games (−29 ± 30). No new rule.
- Per-mismatch cost: each mismatch is replayed from the same state, once with the rule's reply and once with the model's, then perfect play. On the old `cell_escape` log the one mismatch cost −48, equal to the whole-game difference. The first `blind_escape` wording missed the rule on 12% of calls yet scored the same in every game: a reply with no moves only costs a call.
- Tests: `tests/` (pytest 9.2.0, run with `uv run --no-project --with pytest==9.2.0 python -m pytest -q tests`), 35 tests over the engine, rules, replays, metrics, bootstrap and database. Each session is recorded in `results.db` (table `test_runs`). Deliberate bugs: 7 of 8 caught; the one missed (a call-count off-by-one in replays) only matters at the 200-call limit.
- Old model logs (Dec 6–7) are now in `results.db` too (runs 34–54), labelled; logs from the old tile engine are marked as not comparable.

- 3-move prompt with the plan carried in notes (`prompts/plan3.txt`, rule `cell_plan3`). In the simulator, splitting the 10-move plan 3-3-4 or 3-4-3 plays exactly the same games as `cell_escape` with about 116 calls per game (3-3-3-1 loses, because lone 1-move replies stall). With the model, six versions were screened on 5 games x 30 calls (about $0.06 in all): groups split by "|" (23% of calls on the intended moves), one Next: line per group (38%), last moves plus a lookup table (25%; the first 8 calls were perfect, then "UP RIGHT DOWN" clashed with "UP RIGHT DOWN RIGHT"), named steps D1-D3 (23%), last moves with 3-4-3 groups (39%), step letters (18%). The common failure: the model copies the previous notes forward instead of advancing the step, or repeats the last moves. Against its own notes it followed the table on 81 of 150 calls. Not pursued further: Gemma cannot keep a step counter across calls reliably.

- Oracle ceiling (150 games): at each call, play whichever of five 10-move patterns (DOWN-first, UP-first, LEFT then DOWN-first, RIGHT-DOWN, RIGHT-UP) gives the best final score when the rest is played by `cell_escape`. It scores 8,409 against 4,859 (+3,550 ± 172) and every game reaches the 500-move limit. It agrees with the cell rule on 87% of decisions and picks UP-first three times as often as DOWN-first. Caveat: the oracle knows the future tiles, which no prompt can, so this is an upper bound. Follow-up (search for board rules that predict it): the +3,550 was almost all knowledge of the future tiles. Labelling 19,575 states from 500 games with random futures instead (8 per pattern), then picking with half the futures and scoring with the other half, the honest gain over the cell rule is +1 per decision (DOWN-first vs UP-first) and +16 (five patterns); with 40 futures per pattern, +34 ± 16 and +73 ± 22 per decision. Decision trees of depth 1–3 over single cells (empty, 32+, 128+) and over row/column features (equal neighbours, full, 2+ empties, where the biggest tile is, 4 or fewer empty cells) never beat the cell rule on held-out states (best 2,778 vs 2,783 per state). Conclusion: choosing between our patterns from the board is already near its ceiling; catching Sika needs different move patterns, not better choices among these.

- Pattern search (simulator, perfect play; search on `gen-7-1000`, confirm on the 6,000 seeds). `sim.py` now takes patterns by name: `pat:LULDLULDLU`, `cell:r4c3:DRURDRURDR:URDRURDRUR`.
  - All 1,332 repeated cycles of 1–5 moves over the four directions: the best are the left-stacking mirrors of our pattern. Confirmed: blind `LULDLULDLU` scores 4,736 vs 4,534 for blind `RURDRURDRU` (+202), and ties `cell_escape` (+7 ± 34) with no board read. Renbu's tile scan (left to right, top to bottom) is not symmetric, so orientation matters.
  - Mirrored cell rule (`cell:r4c2:DLUL…:ULDL…`): −55 ± 34. Stacking at the top is much worse (−368 to −598): bottom-left and bottom-right are the good corners.
  - Cell checks over pairs of the 10 best patterns (1,440 rules): the best scored +204 on training games, but the top 8 landed between −80 and +8 vs `cell_escape` on new games.
  - Evolutionary search over non-repeating 10-move patterns (12 generations): best `LULDLULULD`, +10 ± 34 on new games.
  - `prompts/left_escape.txt` (the `blind_escape` prompt mirrored: `LEFT UP LEFT DOWN…`, RIGHT when the board did not change), with the model on 100 seeds: 4,944 (sd 1,834), 99.1% exact fidelity. 33 of its 42 mismatches are the RIGHT escape scored against the simulator's escape list, which plays the same move; 9 are real, and mismatches cost nothing on average. Against `cell_escape` on the same 100 games: −102 ± 246, consistent with the tie on 6,000 games. Tokens: 348 in / 71 out per call.
  - Every search lands at about 4,730–4,740: this looks like the ceiling of single-pattern-per-call strategies.
  - Useful for the qualifier: `cell_escape` and the left blind pattern are equally strong but play the hidden games differently (their 75-game averages differ by about ±307). Submitting both and keeping the best: P(beat 4,170.8) 86% (72% for either alone), P(beat Haru) 73% (56–57%), P(beat Sika) 7% (4%). Only equal-strength variants should be used this way, because the final plays the best submission on new games.

**Why notes never carried a plan**
- Notes have been used since `blind_escape`, but only to carry the previous board, so the model can see a stall (same board twice) and play LEFT. They have never carried a plan.
- The rules we play need no plan: each reply is chosen from the board alone (one cell read), and the only memory that paid off was "did the last reply change anything" (+154 ± 10 points, 6,000 seeds).
- The plans we could have carried were tested in the simulator first and gave nothing: alternating the cycle's phase between replies, a 3-reply cycle, and early/late-game switches were all within noise.
- A model-maintained plan also adds a step the model must get right every call. Long or computed notes (lookahead boards) were exactly where Gemma failed (about 84% right, about 1,900 points).
- So in the 2x2, "notes on" means "escape on", and the notes result measures the escape, not a plan. A real plan-in-notes arm is still untested.

**2x2 result (500 paired seeds, paired against `cell_escape`)**
- No notes/no escape: −219 ± 44. Reasoning lines: −271 ± 102 without notes, −257 ± 118 with notes.
- The notes (escape) effect is +219 ± 44 without reasoning and +14 ± 126 with it: the Valid line already gives an in-reply escape, when it is right.
- The reasoning lines cost about 250 points a game through mismatches. Single-cell reads stay reliable (corner 99.6%, third cell behind Safe 91–96%); counting empty cells (52–57%) and listing valid moves (55–59%) are near coin flips.
- Winner: `cell_escape`, unchanged. Its 6,000-seed confirm is the perfect-execution run (+180 ± 34 over `blind_escape`), and with the model its mismatches cost nothing on average (−13 per game).

**Block ablation (100 paired seeds, same games as the 2x2)**
- No example: −0 ± 70, fidelity 99.8%, 80 fewer input tokens per call. One-line format: −10 ± 75 (99.6%). One-line format and no example: −83 ± 88 (99.4%; mismatches cost 128 points per game against 45).
- The example adds nothing measurable; the format bullets carry the fidelity. Fewer tokens only matter for Renbu's tie-break, so `cell_escape` stays as it is.

**Infrastructure fixes**
- An SSL error from OpenRouter was not caught by the retry loop and stopped all four 2x2 arms and one ablation arm in their last games. The harness now retries on any network (OSError) or HTTP protocol error. The unfinished games (1–5 per arm) were rerun on their own and the logs recorded with `metrics.py --save`.

**Submit decision (recorded in results.db)**
- Submit `cell_escape.txt` first after the reset: expected about 4,366 on Renbu (90% range 3,851–4,870); P(beat 4,170.8) 74%, P(beat Haru 4,298.8) 59%, P(beat Sika 4,894.6) 4%. Hold the other two until something beats it in the simulator.

**Versions** (model runs on the generated seeds `gen-2026-500`)

| Version | What changed | Average | Spread (sd) | Fidelity | Lost to mismatches | Moves | Tokens in / out per call |
|---|---|---|---|---|---|---|---|
| `cell_escape` (run 66, 500 seeds) | current best: cell rule + notes escape (2x2 R0N1) | 4,793 | 1,842 | 99.8% | -13 | 359 | 427 / 79 |
| `cell_only` (run 64, 500 seeds) | no notes, no escape (2x2 R0N0) | 4,574 | 1,959 | 100.0% | +4 | 344 | 238 / 25 |
| `reason_cell` (run 65, 500 seeds) | corner/empty/valid/third-cell/safe lines, no notes (2x2 R1N0) | 4,522 | 1,974 | 95.5% | +258 | 342 | 366 / 46 |
| `reason_cell_notes` (run 67, 500 seeds) | reasoning lines + notes escape (2x2 R1N1) | 4,536 | 1,984 | 87.3% | +245 | 344 | 508 / 98 |
| `abl_no_example` (run 63, 100 seeds) | cell_escape without the example | 5,046 | 1,794 | 99.8% | +45 | 371 | 347 / 79 |
| `abl_no_format` (run 62, 100 seeds) | one-line format instead of bullets, example kept | 5,036 | 1,799 | 99.6% | +54 | 371 | 402 / 79 |
| `abl_bare` (run 61, 100 seeds) | one-line format, no example | 4,963 | 1,858 | 99.4% | +128 | 365 | 321 / 79 |
| `plan3 (screen)` (run 59, 5 seeds) | 3-4-3 moves per call, plan in notes (best of 6 screens, 5 games x 30 calls) | 934 | 38 | 39.3% | +4 | 92 | 536 / 75 |

Perfect-execution (simulator) rows, 6,000 seeds: `cell_escape` 4,729 (sd 1,871, 356 moves); `cell` 4,574 (345 moves); `blind_escape` 4,549 (345 moves).

**Spend:** about $4.50 today; $4.45 of the $10 key limit is left.

## Wave 3 (Dec 7 evening): Renbu results and the simulator gap — open iteration

`cell_escape` scored **5,293.8 (1st place)** and `left_escape` 5,238.7 on Renbu's 75 hidden games, both about 1,100 above `blind_escape` (4,170.8). The simulator predicted about +180. Finding out why stays on the list as a further iteration, kept after reaching 1st place.

**Data**
- Per-game results copied from each submission's Renbu page (points, best tile, output tokens, moves, calls, replies without moves). Renbu hides the boards and replies, so per-game totals are all there is.
- Saved in `data/renbu/sub8_blind_escape.raw`, `sub9_cell_escape.raw`, `sub10_left_escape.raw`, and in results.db table `renbu_games` (`python db.py games SUBMISSION_ID FILE`). Each file's average equals Renbu's score exactly. The report's submissions table now shows moves, calls, moves per call, games reaching 500 moves and games with a 512 tile.

**Hidden games vs the simulator (perfect play)**

| Rule | Renbu hidden (75) | Simulator, 6,000 generated | Simulator, 20 public |
|---|---|---|---|
| `blind_escape` | 4,171; 9.01 moves/call; 15% reach 500 moves | 4,549; 9.01; 15% | 4,645; 9.04; 15% |
| `cell_escape` | 5,294; 9.12; 31% | 4,729; 9.13; 18% | 5,055; 9.16; 35% |
| `left_escape` | 5,239; 8.17; 28% | 4,927; 8.13; 21% | 4,736; 8.14; 25% |
| `cell` minus `blind` (paired) | +1,123 ± 295 | +180 ± 34 | +410 ± 662 |

**Ruled out**
- Model execution: moves per call on Renbu match perfect play to two decimals for all three rules, and no reply in 225 games failed to move.
- Tile data: the 20 public games match our generator on every test tried — share of 4s (10.0%), search_from spread over all 16 cells, row-to-row and column-to-column transitions, where 4s land, and runs of 4s (all chi-square within 95%).
- Luck: drawing 75 games at random from the 6,000 simulated, a `cell` − `blind` gap of 1,123 or more comes up in 0.07% of draws. Both gaps (cell and left over blind) together come up in 0.02%.

- Renbu's engine and Renbu's model (engine check on the Try page, free, not counted on the leaderboard). Each Try's replies were replayed through `harness.py` and compared call by call (moves that changed the board, points gained):

  | Try | Renbu | Simulator | Calls matching |
  |---|---|---|---|
  | `cell_escape`, public #4 | 7,288 points, 500 moves, 54 calls | 7,288, 500, 54 | 54 of 54 |
  | `blind_escape`, public #11 | 7,184, 500, 54 | 7,184, 500, 54 | 54 of 54 |
  | `cell_escape`, public #8 (a Try already on the page) | 2,716, 221, 24 | 2,716, 221, 24 | 24 of 24 |

  Logged in results.db table `renbu_tries`, with each Try's calls in `data/renbu/try_*.txt`. Submissions are sent with Windows line endings (838 and 1,152 characters = our files plus one character per line), and Try uses plain newlines; both play the same.

**Still open**
- With the engine, the model and the public tile data all matching, what is left is the hidden games themselves: the 75 qualifier games are not drawn the way the 20 public games are (or as our generator draws them), or they are a 1-in-1,400 draw. Per-game totals can't show which.
- Next test: fit the generator. Try generator variants (share of 4s, how search_from is drawn, start tiles) and keep those under which the simulator reproduces all three hidden-set results at once: averages 4,171 / 5,294 / 5,239, games reaching 500 moves 15% / 31% / 28%, games with a 512 tile 29% / 56% / 56%. The final plays a new set, likely drawn like the qualifier's, so a simulator that matches it is worth more than further rule search on the current one.
- The gap favours bottom-left-ish play (`cell_escape` reads the bottom row's 3rd cell; `left_escape` stacks left) over `blind_escape`'s right stacking. A simulator that reproduces the hidden-set gap would be worth more than any further rule search on the current one.

**Correction: `left_escape` in the simulator**
- The pattern search scored `LULDLULDLU` with the generic escape list (LEFT, RIGHT, DOWN, UP), which plays RIGHT and then DOWN and UP when they move. The prompt plays RIGHT only. Scored as written, `left_escape` is **+199 ± 34 over `cell_escape`** on the 6,000 seeds (4,927 vs 4,729), not +7. The Wave 2 note that the RIGHT escape "plays the same move" as the escape list was wrong. On Renbu it came in at −55 ± 294 against `cell_escape`, which is consistent with both.

**Generator fit (`fit.py`) — no variant explains the hidden set**
- `fit.py` draws games under a variant, plays `blind_escape`, `cell_escape` and `left_escape` perfectly (`left_escape` is now rule `left_escape` in `sim.py`), and scores the variant against the hidden results on 11 stats (three averages, two paired gaps, games reaching 500 moves, games with a 512 tile). Distance = sum of squared gaps in standard errors; with 11 stats a good fit is around 11–20.
- 44 variants × 2,000 games: share of 4s (0–20%) × how search_from is drawn (uniform, fixed top-left or bottom-right, sequential, top/bottom/left/right half, top/bottom row, corners), plus the original 2048 rule (a uniformly random empty cell, as in github.com/gabrielecirulli/2048).

  | Variant | Distance | Averages blind / cell / left | cell − blind |
  |---|---|---|---|
  | Hidden set (target) | – | 4,171 / 5,294 / 5,239 | +1,123 |
  | `top_row`, 20% 4s (best) | 39.5 | 4,863 / 5,387 / 5,801 | +524 |
  | `right_half`, 10% | 42.2 | 4,505 / 4,630 / 5,084 | +125 |
  | `top_half`, 20% | 42.9 | 4,426 / 4,774 / 5,348 | +348 |
  | `uniform`, 10% (our generator) | 55.3 | 4,555 / 4,691 / 4,781 | +136 |
  | original 2048, 10% | 131.7 | 4,155 / 4,290 / 4,135 | +135 |

- No variant gets the gap above +626. The 75 hidden games are all distinct (no repeated game inflating the gap).
- Where this leaves it: engine, model, public tile data, simple generator changes and repeated games are all ruled out. What's left is an unusual draw (0.07% under our generator) or a property of the qualifier set we can't see from per-game totals. Kept open: if Renbu publishes the qualifier games after the deadline, replay all three submissions on them with `harness.py` and this resolves at once.
- For the final: `cell_escape` stays the best submission. If the hidden set was a fluke, the final looks like our simulator, where `left_escape` is +199 ± 34 better. But the final plays each finalist's best qualifier submission, and `left_escape` scored 55 below `cell_escape` here.

## Wave 4 (Dec 7 night): pattern search redone with real escapes

**Fix**
- `sim.py` pattern rules (`pat:…`, `cell:…`) now escape the way a prompt does: one move in the first direction the pattern never uses (L, R, D, U order), or the escape written in the name (`pat:LDLDLDLDLD:R`). Before, they played LEFT, RIGHT, DOWN, UP in turn, which added up to three extra moves and held left-stacking patterns back. Tests check that `pat:LULDLULDLU`, `pat:RURDRURDRU` and `cell:r4c3:DRURDRURDR:URDRURDRUR` play exactly like `left_escape`, `blind_escape` and `cell_escape` (41 tests pass).
- `search.py` runs the search in stages (`cycles`, `pairs`, `confirm`); results in `data/search/*.json`.

**Search (perfect play; search on gen-7-1000, confirm on gen-31337-6000, fresh check on new gen-4242-6000)**
- Cycles (2,232 rules: every repeated cycle of 1–5 moves, every escape option): the left-stacking family still leads. Best `ULDLULDLUL` (4,903 on the search games) and `LULDLULDLU` (4,857), both with RIGHT as escape. Nothing new.
- Cell checks between the 10 best cycles (1,440 rules): best 5,049 on the search games.
- Confirmed, paired on the same games:

  | Rule | 6,000 confirm games vs `left_escape` | 6,000 fresh games vs `left_escape` | vs `cell_escape` (fresh) |
  |---|---|---|---|
  | `cell:r1c1:DLLULDLLUL:LULDLULDLU` | **+100 ± 32** | **+150 ± 32** | +284 |
  | `cell:r4c2:DLULDLULDL:ULDLULDLUL` (`cell_escape` mirrored) | +32 ± 34 | +116 ± 34 | +250 |
  | `pat:ULDLULDLUL` | −83 ± 31 | – | – |

- The new rule, `left_cell`: if the **top-left cell** is empty, play `DOWN LEFT LEFT UP LEFT DOWN LEFT LEFT UP LEFT`; otherwise play `left_escape`'s pattern `LEFT UP LEFT DOWN…`; RIGHT when the board did not change. About +125 over `left_escape` and +290 over `cell_escape` across the two independent sets. Reading the top-left cell is the easiest read on Renbu's board (the first number in the first row).
- Qualifier odds (bootstrap of 75 games, paired against `cell_escape`'s 5,293.8): expected 5,577 and P(beat 5,293.8) 82% if the simulator holds; 5,323 and 53% if the hidden set's penalty on left-stacking (`left_escape` −55 there against +199 here) applies to it too. It only reaches the final if it beats 5,293.8.
- Not yet done: a prompt for it and the model's fidelity (100-game OpenRouter run, about $0.21; free Try check on a public game).

**`prompts/left_cell.txt` built and checked**
- The prompt is `cell_escape`'s, changed in three places: the escape is RIGHT, the cell read is the top row's first cell (line `Top-left cell:`), and the two move lists are `DOWN LEFT LEFT UP LEFT DOWN LEFT LEFT UP LEFT` (empty) and `LEFT UP LEFT DOWN LEFT UP LEFT DOWN LEFT UP` (a number). 1,082 characters (1,108 with Windows line endings). Rule `left_cell` in `sim.py`.
- Where the gain comes from (6,000 fresh games): the empty branch fires on the first call and again in about a third of games, usually right after a RIGHT escape empties the top-left corner. The opening reply alone is worth +40 ± 33; the later checks add the rest (+150 in all).
- Screen (5 games × 30 calls): 150 of 150 calls exactly as intended.
- Model run (run 98, first 100 seeds of gen-2026-500, $0.25): 4,986.7 (sd 1,845), **99.9% exact fidelity**, 17 points a game lost to slips, 0.43 dead replies a game, 426 in / 80 out tokens per call. Against the other prompts on the same 100 games: +42 ± 256 vs `left_escape`, −59 ± 268 vs `cell_escape`. That sample is simply unfavourable (perfect play ranks the three 5,004 / 5,026 / 5,091 on it), and ±260 is too wide to measure a 125–290 gain. The run shows execution, not strength.
- Renbu Try (free), public game #19: 7,336 points, 500 moves, 63 calls, the same as the simulator on all 63 calls, including a RIGHT escape and a later empty-corner reply (+924). Logged in `renbu_tries`; calls in `data/renbu/try_left_cell_game19.txt`.
- Recommendation: submit `left_cell.txt` next. If it scores under 5,293.8 nothing changes (Renbu keeps the best). If it scores higher it becomes the finalist, and its expected score on new games is above `cell_escape`'s (+290 in the simulator; about +30 even with the hidden set's left-stacking penalty).

**Submitted: `left_cell.txt` scored 5,449.8 (submission #11, 1st of 8)**
- New best, 156 above `cell_escape`. The final now plays `left_cell` unless a later submission beats 5,449.8.
- Per-game data in `data/renbu/sub11_left_cell.raw` and results.db (`renbu_games`, submission 6). Moves per call 8.17 (perfect play 8.11), no dead replies, 17 of 75 games reached 500 moves, 49.0 calls a game, 294K output tokens.
- On the same hidden games: +156 ± 300 vs `cell_escape` (simulator +290, or about +30 with the left-stacking penalty), +211 ± 289 vs `left_escape` (simulator +125), +1,279 ± 256 vs `blind_escape`. Both match the simulator within noise; the 5,449.8 landed inside the forecast range (5,323–5,577).
- Leaderboard (Dec 7, 22:30 UTC, saved in results.db): you 5,449.8; Nicolas 5,209.8; Sika 4,894.6; Haru 4,702.0 (up from 4,298.8); Arpit 4,002.0; Madhu 3,862.6. Top 5 advance.
- Final placing odds (simulation, final set assumed 75 games, standings held): 1st 44%, 2nd 32%, 3rd 18%, 4th–5th 6% (scores at face value: 67/25/7/1; final like the simulator: 20/40/29/11).
- Spend: $4.89 recorded across all model runs.

## Wave 5 (Dec 8): search tree from `left_cell`

**Tooling**
- `sim.py`: new `tree:` rules, the simulator twin of a prompt with up to two cell reads. `c1` picks branch E (empty) or F (full); `c2` can split one branch again; a branch written `A/B` alternates two patterns on successive calls (a phase the prompt would keep in its notes; escapes don't advance it); `esc` is the reply after a stall and `post` the reply on the call after an escape. `tree:c1=r1c1,E=DLLULDLLUL,F=LULDLULDLU` plays exactly like `left_cell` (test). 4 new tests, 45 pass.
- `search.py tree` and `search.py tree-confirm`: level 1 tests each family on top of `left_cell` (200 games, then the top 40 on 1,000 of gen-7-1000); level 2 merges the top 5 of each family; confirm plays the best on both 6,000-game sets, paired against `left_cell`. Results in `data/search/tree_*.json`. About 9 minutes in all, free.

**Level 1 (search games; `left_cell` scores 5,049 there)**

| Family | Rules | Best on 1,000 search games |
|---|---|---|
| A: second cell check inside one branch | 1,140 | 5,168 (+119) |
| B: reply after a stall (RIGHT + more moves) and the call after it | 479 | 5,057 (+8) |
| C: a branch alternating two patterns | 148 | 5,185 (+136) |

**Level 2:** 200 merged rules; none beat the best single family (best 5,167). The gains don't stack.

**Confirmed on new games (paired against `left_cell`)**

| Rule | gen-31337-6000 | gen-4242-6000 |
|---|---|---|
| **A: `c2=r4c2`, F branch: empty → `LDLULDLULD`, else `LULDLULDLU`** | **+111 ± 34** | **+78 ± 34** |
| A winner + escape `RIGHT DOWN` | +79 ± 34 | +89 ± 34 |
| B: escape `RIGHT DOWN` alone | +18 ± 14 | +12 ± 14 |
| C: `F=LULDLULDLU/LDLULLDLUL` (best alternation on new games) | +34 ± 34 | +41 ± 34 |
| C: search winner `F=DLULLDLULL/ULDLULDLUL` | −28 ± 34 | −6 ± 34 |

- **Winner, `left_cell` + bottom-row check:** if the top-left cell is empty, play `DOWN LEFT LEFT UP LEFT DOWN LEFT LEFT UP LEFT` (as now). Otherwise look at the bottom row's second cell: empty → `LEFT DOWN LEFT UP LEFT DOWN LEFT UP LEFT DOWN`, a number → `LEFT UP LEFT DOWN…` (as now). RIGHT when the board did not change. About **+95 ± 24** over `left_cell` across the two sets. Both branches are the same LEFT-UP-LEFT-DOWN cycle; the check only chooses whether to go DOWN or UP first.
- Alternation (C) looked best on the search games but fell to zero on new games: picking the top of 1,767 rules on 1,000 games favours lucky ones. It also needs the model to advance a phase in its notes, which Gemma failed at in Wave 2.
- Escapes (B): `RIGHT DOWN` instead of `RIGHT` is worth about +15 ± 10, too small to justify a longer prompt.
- Fidelity risk: two cell reads per reply. Gemma read the bottom row's third cell correctly on 809 of 810 calls (`cell_escape`), so a bottom-row read is proven; doing two reads in one reply is not.
- Not yet done: the prompt, a 100-game OpenRouter fidelity run (about $0.25) and a free Try check. Submit only if fidelity holds: a submission that beats 5,449.8 becomes the finalist.

**`prompts/left_cell2.txt` built and checked with Gemma**
- `left_cell.txt` plus a step 4 and a reply line `Bottom row second cell:`. If the top-left cell holds a number, read the bottom row's second cell: empty → `LEFT DOWN LEFT UP LEFT DOWN LEFT UP LEFT DOWN`, a number → `LEFT UP LEFT DOWN…` (as before). 1,397 characters. Rule `left_cell2` in `sim.py`.
- Screen (5 games × 30 calls): 146 of 150 calls exact. Three misses were the same drift: with the corner empty, Gemma wrote `DOWN LEFT LEFT UP LEFT DOWN LEFT UP LEFT DOWN` instead of `…LEFT LEFT UP LEFT`. In the simulator that drift is worth the same or more (+129 / +92 vs `left_cell`, against +78 / +111 for the written version), so the prompt now uses it: one less clash between move lists.
- Model run (run 105, the same 100 seeds of gen-2026-500 as run 98, $0.27): **5,114.3** (sd 1,791), 98.8% exact, 99.6% first move, 0.51 dead replies a game, 510 in / 88 out tokens per call. Same games, model against model: **+128 ± 248 vs `left_cell`** (run 98, 4,986.7).
- Slips (54 of 4,593 calls): the new branch fired on 959 calls and was played right on 924 (96%); the 35 misses played `left_cell`'s pattern instead. 11 calls read a full top-left cell as empty; 5 of 50 stalls were missed (as with `left_cell`).
- The harness's "points lost" (357 a game, model against perfect play on the same games) is inflated: any slip re-rolls the rest of a game, and perfect play was lucky on these 100 games (+468 vs `left_cell`, against about +95 expected), so re-rolled games fall back.
- Fair check: the rule with Gemma's slip rates built in, on 6,000 + 6,000 new games: **+91 ± 35 and +70 ± 34 vs `left_cell`** (perfect play +129 / +92). About **+80 a game** after slips.
- Next: a free Renbu Try on a public game, then submit. A score above 5,449.8 makes it the finalist; below, `left_cell` stays.

**Dashboard (Dec 8)**
- `python dashboard.py` exports results.db to `dashboard/data/` (a summary plus every call of every Gemma run). `dashboard/index.html` shows it in four views:
  - **Overview:** Renbu submissions over time, and every 20+-game Gemma run against perfect play on the same games.
  - **Gemma runs:** per-run tiles, a per-game scatter (Gemma against perfect play), and a game list. A **replay** steps through a game call by call: the board Gemma saw, the moves it asked for against the moves the rule intended (slips in red), Gemma's reply on slips, and a "Next slip" button.
  - **Simulator runs:** per game set, each rule's difference from its baseline with ± 2 standard error whiskers.
  - **Compare:** two Gemma runs on the same games, game by game.
- To view it: run the `renbu-dashboard` entry in the Claude preview (it serves `dashboard/` on http://localhost:8790), or `python -m http.server 8790 --directory dashboard`. Opening the file directly in a normal browser should also work (data loads as script files), but only the served version was checked. Rerun `python dashboard.py` after new runs. 1 new test, 46 pass.

**Renbu Try: `left_cell2.txt` on public game #18 (Dec 8)**
- 7,140 points, 500 moves, 61 calls, the same as the simulator. All 61 calls matched our engine (tiles moved and points per call), and all 61 replies were exactly the rule's moves: empty corner 4 times, the new bottom-row check 13 times, the usual pattern 43 times, and 1 RIGHT escape. Logged in `renbu_tries`; calls in `data/renbu/try_left_cell2_game18.txt`.
- Ready to submit. Expected qualifier score about 5,450 + 80 ≈ 5,530 (one submission's swing on 75 games is about ±300), roughly a 60% chance of beating 5,449.8. A lower score changes nothing; a higher one makes `left_cell2` the finalist.

**Submitted: `left_cell2.txt` scored 4,916.5 (submission #12, Dec 8; "rank today" #2 of 8)**
- Below `left_cell`'s 5,449.8, so **`left_cell` stays the best and the finalist**. Per-game data in `data/renbu/sub12_left_cell2.raw` and results.db (`renbu_games`, submission 7).
- Execution was clean: 8.30 moves per call, no calls without moves, 44.4 calls a game, 291K output tokens, 15 of 75 games reached 500 moves (`left_cell` 17).
- Same hidden games, game by game: **−533 ± 326 vs `left_cell`** (forecast +80), −377 ± 312 vs `cell_escape`, −322 ± 319 vs `left_escape`, +746 ± 351 vs `blind_escape`.
- **More evidence for the open iteration (hidden set ≠ our generated games).** Hidden result minus the simulator's forecast, in standard errors, over the four comparisons so far: `cell_escape − blind_escape` +3.2, `left_cell − cell_escape` −0.4, `left_escape − cell_escape` −0.8, `left_cell2 − left_cell` −1.9. Together (chi-square 14.6 on 4 degrees of freedom) that is about a 1-in-150 chance if the hidden games behaved like ours. The per-game spread of the hidden differences (about 2,800) matches the simulator's (about 2,630), so it is the averages that differ, not the noise. The 20 public games are too few to side with either (±620–690 per comparison).
- Consequence: simulator gains of about +100 don't reliably carry to Renbu's games. Only submit a rule with a much larger simulator gain, or one that targets whatever makes the hidden set different. `left_cell` also scored about 420 above its simulator average (+1.9 standard errors), so part of the current lead is a good draw.

## Wave 6 (Dec 8): why the hidden games differ — the game set is ruled out

**Before:** four hidden-vs-simulator comparisons were off by +3.2 / −0.4 / −0.8 / −1.9 standard errors (about 1 in 150). The working guess was that Renbu draws its hidden games differently from `gen_games.py`, and `fit.py` had tested 44 generator variants against the first three submissions only.

**After:**
- `fingerprint.py`: all five submissions' hidden games against perfect play on 12,000 generated games (gen-31337 + gen-4242).
  - Execution on Renbu matches perfect play for every submission: moves per call within 0.06 of the simulator, no calls without moves, and output tokens per call tightly bunched (for example 70–72 for `blind_escape`).
  - The per-game spread matches too (standard deviation 1,710–1,930 on Renbu against about 1,880 simulated). Only the averages differ: `blind_escape` −400, `cell_escape` +562, `left_escape` +341, `left_cell` +427, `left_cell2` −217.
  - **The same game played by two different rules is uncorrelated** (simulated correlation about 0.00–0.01 for every pair, 0.14 for `left_escape`/`left_cell`): games diverge within a few calls. So playing the same 75 games does not make two submissions more comparable; each submission's score is effectively its own random draw, ±217 (one standard error).
- `fit5.py`: generator variants scored against all five submissions at once, 3,000 games each. "Shape" removes a common offset, so it asks whether a variant reproduces the order of the five rules on Renbu.

  | Variant | blind / cell / left_esc / left_cell / left_cell2 | Shape chi-square (4 df) |
  |---|---|---|
  | Renbu hidden | 4,171 / 5,294 / 5,239 / 5,450 / 4,917 | — |
  | ours (`base`) | 4,545 / 4,719 / 4,818 / 5,012 / 5,118 | 15.8 |
  | 4s share 0% / 20% / random per game | | 19.9 / 16.1 / 16.4 |
  | 2% 8-tiles | | 16.0 |
  | 3, 4 or 6 start tiles; start tiles up to 16 | | 17.2 / 16.5 / 16.1 / 17.4 |
  | `search_from` fixed per game / random walk / repeats / x,y swapped | | 14.8 / 15.4 / 15.6 / 17.1 |
  | original 2048 (random empty cell) | | 24.6 |

  Every variant shifts all five rules up or down together and keeps the simulator's order (blind < cell < left_escape < left_cell < left_cell2). None reproduces Renbu's order (blind < left_cell2 < left_escape < cell < left_cell). The best shape fit (14.8) is still about a 1-in-200 result.
- **Conclusion.** The mismatch is not in how the 75 games are drawn (58 generator variants tested across Waves 3 and 6). It behaves like independent noise per submission, larger than 75 games should give. What remains:
  - **Chance plus hindsight.** We started looking because the first gap was surprising. The two submissions made since then are off by +2.2 and −0.9 standard errors, about 1 in 17 together: unusual but not conclusive.
  - **Something in Renbu's run of each submission** that changes outcomes without changing moves per call (for example, if each submission gets its own 75 games, or replies differ slightly from the Try runs). The data can't separate these, because games don't correlate across rules.
- **What it means for us:**
  - A single submission's score swings about ±220 (one standard error) around its true value. Simulator gains under about 400 can't be confirmed with one submission.
  - `left_cell`'s 5,449.8 is about 430 above its simulator average. Its expected score on new final games is nearer 5,000 (minus slips). The same regression applies to every finalist's best qualifier score, so the ranking among finalists is close to a coin toss within about 400.
  - The simulator stays the best guide: `left_cell2` is still about +80 better than `left_cell` in expectation, but the final uses the best-scoring qualifier submission, which is `left_cell`.
- Logged in results.db `decisions`. Scripts: `fingerprint.py`, `fit5.py` (about 2.5 minutes for 14 variants).

**Determinism test prepared (Dec 8)**
- Renbu sends only the top-scoring submission to the final, so a new submission can only help. Resubmitting `left_cell` tests whether Renbu's runs are fixed:
  - **Same 75 scores as submission #11** (5,449.8): the hidden games are fixed and runs are deterministic, so the swings come from each rule's luck on those games.
  - **Different per-game scores:** each submission gets new games or different replies, which would explain Wave 6's excess spread. A higher score would make the same rule the finalist, so there is no risk either way.
- `prompts/left_cell_resub.txt` is `left_cell.txt` with one extra space (`else.  Example:`), in case Renbu refuses a duplicate. A Try on public #19 matched `left_cell`'s Try on all 63 calls, with the same replies, tiles moved and points (7,336). Logged in `renbu_tries`; calls in `data/renbu/try_left_cell_resub_game19.txt`.
- How to read it: compare the 75 per-game scores with `data/renbu/sub11_left_cell.raw`. A rare flipped reply would change one or two games; new games would change almost all of them.

**Result: submission #13 (`left_cell.txt` resubmitted unchanged) scored 5,460.2, rank #1 of 8 (Dec 8, 16:57 UTC)**
- **Renbu's hidden games are fixed and its runs are deterministic.** 74 of 75 games scored the same points and moves as submission #11 (`left_cell`). Only game 48 changed, 5,980 → 6,756. The prompt was identical (the user submitted `left_cell.txt` itself, not the one-space copy; the prompt shown on the submission page matches the file), so Renbu's runs are almost but not perfectly deterministic: about 1 game in 75 diverges on the same input. Output tokens differ by 1–4 in 26 games. In 21 games Renbu now reports one extra call without moves at the end (0 before), which changes no points or moves and looks like a change in how Renbu reports results.
- This is the new best submission and the finalist. It is the same rule as `left_cell`, so the expected final score doesn't change: about 5,000 on new games, before slips.
- **What it settles in Wave 6:** the "each submission gets its own games or replies" explanation is ruled out. Each rule's qualifier score is its luck on one fixed set of 75 games. Since games diverge between rules within a few calls, every new rule re-rolls that luck, while resubmitting the same rule keeps it (about 1 game in 75 diverges). What's left of the gap is chance plus hindsight, or a property of this one fixed set that none of the 58 generator variants captured. Neither changes the plan: the final uses new games.
- Practical: resubmitting the same rule to farm qualifier points is worth about ±10 a submission, and the qualifier doesn't carry into the final, so it isn't worth spending submissions on. `prompts/left_cell_resub.txt` (the one-space copy) was only used for the Try. Data in `data/renbu/sub13_left_cell_again.raw` and results.db (submission 8).
