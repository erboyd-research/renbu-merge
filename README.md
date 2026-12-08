# Renbu Merge

Tools for the Renbu "Merge" prompt contest (renbu.ai/competitions/t0srm4o9bge). Each entry is a prompt. Gemma 4 26B (temperature 0, 10 moves per reply) plays 2048 with it. The qualifier closes 2026-12-18 14:59 UTC; the final plays the top 5 entrants' best submissions on 150 new games.

The current finalist is `prompts/left_cell.txt` (submission #13, 5,460.2, rank 1 of 8). The full history of what was tried and why is in `docs/patchnotes.md`; start there.

## Layout

| Path | What it is |
|---|---|
| `harness.py` | Plays a prompt with the real model (Google AI Studio or OpenRouter) on Renbu's 20 public games or generated ones, and records every call in `results.db` |
| `sim.py` | Plays rules (Python versions of prompts) perfectly, about 3 ms a game; `RULES` holds every rule |
| `search.py` | Searches rule families and confirms winners on new games |
| `metrics.py`, `bootstrap.py` | Fidelity, per-slip replay cost and paired confidence intervals |
| `fit.py`, `fit5.py`, `fingerprint.py` | Comparisons between Renbu's hidden results and the simulator |
| `gen_games.py`, `renbu_games.py` | Game generation, and Renbu's tile placement rule |
| `db.py`, `results.db` | SQLite log of every run, game, call, submission, Try and decision |
| `dashboard.py`, `dashboard/index.html` | Visual dashboard: `python dashboard.py`, then serve `dashboard/` (for example `python -m http.server 8790 --directory dashboard`) |
| `report.py`, `viewer.py` | Static HTML report and per-run viewers (generated, not committed) |
| `prompts/` | Every prompt tried |
| `data/` | Public games, generated game sets, Renbu submission results (`data/renbu/`) and search results |
| `logs/` | Raw model-run logs |

## Running

Only Python's standard library is needed (tested on 3.13). Tests need pytest:

```
uv run --no-project --with pytest==9.2.0 python -m pytest -q tests
python sim.py --help
python harness.py prompts/left_cell.txt --fake "LEFT UP" --games 1 --no-db   # engine check, no API calls
```

Model runs need a key in `.openrouter_key` or `.gemini_key` (both gitignored). An OpenRouter run of 100 games costs about $0.27.

## Ground rules for anyone (or any agent) working here

- Never print, commit or move the API keys.
- The owner submits on Renbu themselves (3 a day). Don't submit, and don't click "Submit this prompt" on the Try page. Tries are free (5 a day, reset at 15:00 UTC).
- Use only public pages and your own submissions; don't try to read other entrants' prompts.
- Log what you run in `results.db` and add an entry to `docs/patchnotes.md`.
- Simulator gains under about 400 points can't be confirmed with one Renbu submission: each rule's qualifier score is its luck on a fixed set of 75 games (see Wave 6 in the patch notes).
