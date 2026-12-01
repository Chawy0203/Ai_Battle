# Tournament tools

| Command | What it does |
|---|---|
| `python tournament.py plan entries.json` | Shows how many games the schedule has |
| `python tournament.py run entries.json --out runs/final --jobs 4` | Plays every game, saving results and replays; rerun the same command to resume |
| `python rate.py runs/final` | Ratings, intervals, head-to-head table: `runs/final/standings.md` |
| `python pick.py runs/final --pair "GPT" "Claude"` | The typical 1v1 game of a pair, as an HTML page |
| `python pick.py runs/final --group "GPT" "Claude" "DeepSeek"` | The typical 3-player game of that group (give 4 names for a 4-player group) |
| `python pick.py runs/final --highlights` | Longest game, a self-destruct, a double kill, as HTML pages (show them labelled as highlights) |
| `python pick.py runs/final --page <replay>` | An HTML page for any other replay of the run |

Pages from `pick.py` give each contestant a fixed tank colour in every game
(`TEAM_COLORS` at the top of `pick.py`: Claude red-orange, GPT green, DeepSeek
blue, Gemini purple, Baseline grey). The contestants' own viewer colours by
seat and is left unchanged, so the package stays identical.

## entries.json

`seal.py` fills this in as you collect entries. By hand it looks like
`entries.example.json`: paths are relative to the file; `baseline` and
`rookie` mean the workspace's reference bots; exactly one entry has
`"anchor": true` (the 0 line, normally the baseline).

| Setting | Default | Meaning |
|---|---|---|
| `duel_maps` | 40 | 1v1 maps; each pair plays each map twice (sides swapped) |
| `ffa_maps` | 12 | Free-for-all maps per group size; a group of 3 plays each map 3 times, a group of 4 plays it 4 times (seats rotated) |
| `ffa_sizes` | [3, 4] | Free-for-all group sizes to play (3, 4 or both) |
| `seed_base` | 20260000 | First map seed; keep it fixed so the run can be rebuilt |

With 4 contestants plus the baseline: 10 pairs x 80 = 800 duels, 10 groups of
3 x 36 = 360 three-player games and 5 groups of 4 x 48 = 240 four-player
games, 1,400 in all. Mazes are large and strong bots play long games (often
30-80 s of game time), so time a small trial first (`duel_maps: 4, ffa_maps: 2`)
and scale up from its run time.

## Fairness notes

- Time limits are wall-clock, so an overloaded PC makes bots miss ticks. Keep
  `--jobs` at or below (physical cores / 4), close other heavy programs, and
  check the "Missed ticks" column in `standings.md`. If one bot misses many
  ticks only in the tournament, rerun with fewer jobs and say so in `CONDITIONS.md`.
- The schedule, seeds and engine are deterministic. A bot that uses the clock
  or randomness may play slightly differently if a game is replayed.
- Replays shown in the video should come from `pick.py`'s typical-game rule;
  anything else is a highlight and should be labelled that way.
