# Renbu Merge: 3rd place

**One prompt, one small AI model, one 2048-style game.** In [Renbu's Merge contest](https://renbu.ai/competitions/t0srm4o9bge), every entrant gets the same model (Gemma 4) and writes the prompt that plays the game. Mine finished [3rd in the final](https://renbu.ai/competitions/t0srm4o9bge/ranking) and won $100.

![Score history: from 3,697 points at the first recorded entry to 5,831 in the final](docs/images/score-history.png)

| Round | Games | Score | Place |
|---|---|---:|---|
| Qualifier | 75 hidden games | 5,828.1 | 4th of 17 |
| Final | 150 new games | 5,830.9 | 3rd of 7 finalists |

- The score held up on 150 games the prompt had never played.
- In the final it used about a quarter of the tokens of 1st and 2nd place (2.35M, against 9.23M and 8.86M).
- The whole project cost about $20 in API credit.

## What I learned

1. **A strategy only counts if the model can carry it out.** An earlier version followed its rule on 99.9% of calls. A cleverer one that scored better in simulation managed 78.6%, and the mistakes cost more than the strategy gained.
2. **Small, boring steps beat reasoning.** Asking the model to explain its thinking first cost about 250 points a game. Yes/no questions about single cells worked.
3. **A leaderboard score is partly luck.** One change that looked better in simulation scored 533 points lower on the qualifier. I compared prompts on the same games, with standard errors, before believing a gain.

## How the prompt works

The model never plans. It answers up to eight yes/no questions about the board, stops at the first yes, and plays the fixed moves for that answer:

```text
Row 2 second cell: 4
Row 2 second cell 8 or less: yes
<moves>LEFT DOWN LEFT UP LEFT DOWN LEFT</moves>
```

It also copies the board into its notes. If the next board is identical, nothing moved, so it plays an escape sequence instead of repeating itself forever.

Read the full prompt: [`a17beta_stop.txt`](prompts/portfolio/a17beta_stop.txt). Its weak spot was that escape check, which failed in 7 of the 75 qualifier games. A [follow-up prompt](prompts/portfolio/a18alpha_rows2.txt) fixed it (0 stalls) but scored 5,738, so the original went to the final.

## How I built it

1. **Copied the game.** `harness.py` replays Renbu's public games with the real model and logs every call to a database.
2. **Searched strategies offline.** `sim.py` plays a strategy perfectly, for free. `fastsim.py` is a compiled version, about 100 times faster, for large searches.
3. **Tested the model cheaply.** `bench.py` checks whether the model follows a prompt on recorded boards, for about $0.04 per 400 boards, before paying for full games.
4. **Submitted only what passed both.**

I worked with AI throughout. Claude helped plan, build and review the tools, and OpenAI Codex proposed several strategies, including the list of checks the final prompt is built on. I chose what to test and what to submit.

## Try it

You need Python (tested on 3.13). The simulator needs no packages or API key:

```bash
git clone https://github.com/erboyd-research/renbu-merge
cd renbu-merge
python sim.py --no-db left_cell a17beta_stop
```

This plays an early best strategy and the 3rd-place one on Renbu's 20 public games. To run the tests, with [uv](https://docs.astral.sh/uv/):

```bash
uv run --no-project --with pytest==9.2.0 --with numba python -m pytest -q tests
```

Playing with the real model needs your own key in `.openrouter_key` or `.gemini_key`. Both files are ignored by git.

## Where things are

| Path | What it is |
|---|---|
| `prompts/` | Prompts I tried; the 3rd-place one is in `prompts/portfolio/` |
| `harness.py`, `sim.py`, `fastsim.py`, `bench.py` | The tools described above |
| `search.py`, `metrics.py`, `bootstrap.py` | Strategy search, model accuracy and confidence intervals |
| `results.db` | Every logged run, game and model call up to 8 December |
| `docs/patchnotes.md` | Detailed working notes up to 8 December, including what failed |
| `data/`, `logs/` | Game sets, submission results and raw run logs |
