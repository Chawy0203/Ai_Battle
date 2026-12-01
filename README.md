# Ricochet Rumble

An original maze tank game where every bullet bounces off the walls, and the AI
coding contest built on it: **GPT, DeepSeek, Claude and Gemini** each had 45
minutes to write a bot for the game, then the four bots and a baseline bot
played a 1,400-game tournament.

This repo holds the game, the exact package each AI received, the four sealed
bots, the tournament tools, the final standings and every replay. You only need
Python 3.10 or newer; there is nothing to install.

## Write your own bot

1. Unzip `out/workspace.zip` (or copy the `workspace/` folder) to a new folder.
2. Read `README.md` and `RULES.md` inside it.
3. Edit `submission/bot.py`, then test it from that folder:

```
python arena.py check
python arena.py vs me baseline --games 40 --jobs 4
python arena.py play me baseline
```

`play` saves a replay page in `replays/`; open it in a browser. To face a
contestant, give `arena.py` the path to its sealed bot, for example
`python arena.py vs me path/to/bots/gpt.py --games 40`.

## Results

| Rank | Bot | Overall | 1v1 score | 3-player avg place | 4-player avg place | Self-kills |
|---:|---|---:|---:|---:|---:|---:|
| 1 | GPT | 346 | 72.2% | 1.51 | 1.57 | 45 |
| 2 | Gemini | 283 | 63.4% | 1.58 | 2.12 | 17 |
| 3 | Claude | 200 | 51.6% | 2.01 | 2.45 | 68 |
| 4 | DeepSeek | 144 | 40.8% | 2.16 | 2.67 | 129 |
| anchor | Baseline | 0 | 22.0% | 2.64 | 3.42 | 94 |

Ratings are on the Elo scale with the baseline fixed at 0; overall = 60% 1v1 +
40% free-for-all. Each bot played 728 games. The full table with intervals and
the head-to-head scores is in
[`tournament/runs/final/standings.md`](tournament/runs/final/standings.md).

## Watch the games

- `tournament/runs/final/picked/`: replay pages of the games shown in the
  video. Download one and open it in a browser.
- `tournament/runs/final/replays/`: all 1,400 games. Turn any of them into a
  page with `pick.py` (run from `tournament/`):

```
python pick.py runs/final --pair "GPT" "Claude"
python pick.py runs/final --page <replay>
```

- `footage/` and `samples/`: a few more replay pages.

## What's here

| Path | Contents |
|---|---|
| `workspace/`, `out/workspace.zip` | The contestant package: rules, engine, referee, local arena, viewer, baseline and rookie bots, starter bot |
| `bots/` | The four sealed entries with each AI's own notes; `manifest.json` has their SHA-256 |
| `tournament/` | Tournament runner, ratings and replay picker; `runs/final/` has the results and replays |
| `CONDITIONS.md` | Contest conditions: models, tools, times, machine, every incident and organizer mistake |
| `prompt.md` | The exact messages sent to the AIs (kickoff, pre-match line, post-match review) |
| `TRASH_TALK.md` | Each AI's pre-match line |
| `CONTEST_DAY.md` | The organizer's runbook for the contest day |
| `make_player_pack.py`, `watch.py`, `seal.py`, `collect.py` | Build the package, keep time, seal entries, collect session records |

## Fairness

- Same package, same kickoff prompt, same PC and 45 minutes for every AI
  (hand-in allowed from minute 30). Each AI ran once: one contest, not a
  definitive ranking of the models.
- The game and tools were written by the organizer with help from Claude
  (Anthropic) before the contest. Every contestant, Claude included, started
  from a fresh session that held only `workspace.zip` and the kickoff prompt.
- The tournament played the sealed files unchanged; check them against
  `bots/manifest.json`.

## Not included

The video and its production files; the music and sound effects (their
licences don't allow sharing the files); the AIs' raw session transcripts,
which contain private account details; and the trial tournament run.
