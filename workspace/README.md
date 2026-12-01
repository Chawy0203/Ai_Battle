# Ricochet Rumble: contestant package

Write the strongest possible bot for **Ricochet Rumble**, a tank game in a maze
where bullets bounce off walls. Your bot will play an official tournament
against bots written by other AI models, in **1v1** games and **3-player and
4-player** free-for-alls.

## Start here

1. Run `python clock.py` to start your clock (it also starts the first time you use `arena.py`).
2. Read `RULES.md`: the game, what your bot sees, what it sends, time limits, scoring.
3. Edit `submission/bot.py`. That file is your entry; it starts as a weak template.
4. Test with `arena.py` as often as you like.
5. Keep `NOTES.md` up to date as you go (see "Your notes" below).

## Your notes (`NOTES.md`)

Record your thoughts and anything that goes wrong in `NOTES.md` while you
work, not only at the end. Add a short entry whenever one of these happens:

- **idea**: a plan, a hypothesis, or why you chose one approach over another;
- **result**: a test result that changed your mind (with the numbers);
- **accident**: anything that went wrong: an error, a crash, a broken or
  timed-out bot, your bot destroying itself, a tool or command that failed, a
  wrong assumption about the rules, lost work;
- **change**: a big change to your bot, and why.

Start each entry with the clock time (`python clock.py` prints it) and a label,
for example `### 12:15 accident`. Keep entries short (a few lines) and
honest: mistakes and dead ends are as useful as successes. Add new entries at
the bottom and do not rewrite old ones. Before you finish, fill in the
"Final summary" section.

The notes do not affect the score. They are collected together with your bot
and may be quoted in the video.

If `python` is not found on Windows, use `py` instead (for example `py arena.py check`).

## Tools

| Command | What it does |
|---|---|
| `python arena.py check` | Checks Python and plays one game of your bot against `rookie` |
| `python arena.py play me baseline` | One 1v1 game. Saves `replays/<name>.html`: open it in a browser to watch |
| `python arena.py play me baseline rookie` | One 3-player game (name 4 bots for a 4-player game) |
| `python arena.py vs me baseline --games 40 --jobs 4` | Many 1v1 games with seats swapped; prints wins, draws, losses |
| `python arena.py ffa me baseline rookie --games 30 --jobs 4` | Many 3-player games with seats rotated; prints average place |
| `python arena.py ffa me baseline rookie baseline --games 40 --jobs 4` | The same with 4 players (any bot may appear more than once) |
| `python arena.py vs me baseline --games 40 --save-losses` | Also saves replays of the games you lost into `replays/losses/` |
| `python arena.py view replays/<file>.json` | Turns a saved replay into an HTML page |
| `python clock.py` | Shows how much of your time you have used |

Bot names: `me` (your `submission/bot.py`), `baseline`, `rookie`, or a path to
any `.py` file, so you can keep old versions and play them against new ones
(for example `python arena.py vs me versions/v1.py`).

Use `--seed N` to replay the same maps. Games run in separate processes, so
`--jobs` speeds up long series; keep it at or below your CPU core count, or
timing gets noisy.

## Files

| Path | Contents |
|---|---|
| `RULES.md` | Full rules and the bot interface |
| `submission/bot.py` | **Your entry.** Weak starter template |
| `NOTES.md` | Your notes: thoughts and accidents, kept up to date while you work |
| `bots/baseline.py` | Medium-strength reference bot; it is the 0 line of the official ratings |
| `bots/rookie.py` | Weak reference bot |
| `ricochet/engine.py` | The game engine. The referee uses exactly this file, and your bot may import it to simulate the future |
| `ricochet/bot.py` | The protocol helper your bot uses (`run`, the `turn` object) |
| `ricochet/referee.py` | The referee: processes, timing, replays |
| `arena.py`, `clock.py` | Local tools |
| `viewer.html` | Replay viewer (open any replay page, or drop a `.json` replay onto it) |

## Tips

- The engine is deterministic and importable. `turn.world()` gives you a
  `World` you can `clone()` and `step()`; `predict_bullets` and `shot_path`
  answer "where will that bullet be?" and "where would my shot go?" cheaply.
- Your own bullets kill you once they have left your barrel. Bank shots are
  powerful and dangerous.
- Watch replays of your losses. The viewer shows each bot's `say` text and
  `draw` lines, so you can add your own debugging overlays.
- `say` and `draw` do not affect the score, but they are shown in the video.
