# Ricochet Rumble: rules

Tanks in a maze. Bullets bounce off walls. One hit destroys a tank, and that
includes your own bullets. The last tank driving wins.

The exact behaviour is the code in `ricochet/engine.py`. If this document and
the engine ever disagree, the engine is right.

## 1. Rounds and formats

- A game is one round in a random maze, either **1v1** (2 tanks) or a
  **free-for-all with 3 or 4 tanks**.
- A round ends 2 seconds (40 ticks) after only one tank is left, at once if no
  tank is left, or after 120 seconds (2400 ticks) at the latest.
- **Placement is by survival time.** Tanks still alive at the end share first
  place. Destroyed tanks rank by when they were destroyed: later is better.
  Tanks destroyed on the same tick share their place.
- So in 1v1, if you destroy your opponent and then hit yourself during the
  2-second grace period, you still win. If both tanks die on the same tick, it
  is a draw. If both survive 120 seconds, it is a draw.

## 2. Time and space

- The game runs in **ticks**: 20 ticks = 1 second of game time.
- A maze is `w x h` cells, each cell 1.0 x 1.0. Sizes depend on the number of tanks:

  | Tanks | Width (cells) | Height (cells) |
  |---|---|---|
  | 2 (1v1) | 12 to 16 | 9 to 12 |
  | 3 | 16 to 20 | 12 to 15 |
  | 4 | 18 to 22 | 13 to 16 |
- `x` grows to the right (east), `y` grows **downward** (south), like screen pixels.
- **Headings** are whole degrees, clockwise on screen from east:
  0 = east, 90 = south, 180 = west, 270 = north. Every heading is a multiple of 6.
- Walls lie on cell edges and are 0.08 thick. The outer border is always walled.
  Mazes have loops, so there is usually more than one route.
- Spawn points are at cell centres, far apart, facing east, south, west or north.

## 3. Tanks

| Property | Value |
|---|---|
| Shape | circle, radius 0.24 |
| Forward speed | 0.06 cells per tick (1.2 cells/s) |
| Reverse speed | 0.04 cells per tick |
| Turn rate | 6 degrees per tick (120 degrees/s) |

Each tick you choose three things:

- `drive`: `1` forward, `-1` reverse, `0` stay;
- `turn`: `1` clockwise (on screen), `-1` anticlockwise, `0` none;
- `fire`: `true` or `false`.

Turning happens first, then driving in the new heading. A move into a wall
slides along it (the engine tries the full move, then only the x part, then
only the y part). Tanks cannot overlap: a move into the space another tank
occupied at the start of the tick is cancelled, and if two moving tanks would
end up overlapping, both stay where they were.

## 4. Shooting

| Property | Value |
|---|---|
| Normal bullets in play per tank | at most 5 |
| Cooldown between shots | 5 ticks |
| Bullet speed | 0.18 cells per tick (3.6 cells/s) |
| Bullet radius | 0.04 |
| Bullet lifetime | 160 ticks (8 s) |

- A bullet starts at the tank's centre, travelling in the tank's heading (after
  this tick's turn and move).
- Bullets **bounce** off walls: hitting a vertical wall flips the x velocity,
  a horizontal wall flips the y velocity. They move in 3 substeps per tick and
  never pass through a wall.
- A bullet that touches a tank (distance between centres below 0.28)
  destroys it and disappears.
- **Your own bullets can destroy you**, but only after they have left your
  body once (they are "armed" from then on).
- Bullets pass through each other.
- If you already have 5 normal bullets in play, `fire` does nothing (and
  does not start the cooldown).

## 5. Power-ups

Crates appear on the floor: the first at tick 60 (3 s), then one more every
120 ticks (6 s) while fewer than 2 are lying around. Each appears at a random
cell centre at least 1.5 cells from every tank. Its kind is random, one of three.

Drive within 0.35 of a crate's centre to pick it up. You can **hold only one**
power-up and cannot pick up another while holding one. Holding a power-up
replaces your next shot: when you fire, you use the power-up instead of a
normal bullet (the 5-bullet limit does not apply), then you are back to normal
bullets.

| Power-up | What firing it does |
|---|---|
| **Scatter** | Fires 5 pellets at once, at -12, -6, 0, +6 and +12 degrees from your heading. Pellets are faster (0.24 cells/tick) but vanish after 24 ticks (1.2 s). They bounce and kill like bullets, including you. |
| **Laser** | An instant beam from your centre along your heading, reflecting off walls up to 4 times, 14 cells long in total. It destroys **every** tank it passes through (closer than 0.24 to the beam), including you once the beam has left your body and bounced back. Beams from several tanks on the same tick are traced before anyone is removed. |
| **Mine** | Drops a mine at your position. It arms after 30 ticks (1.5 s). An armed mine explodes when any tank's centre comes within 0.40, destroying every tank within 0.70 of the mine. Yours too. An untouched mine disappears after 600 ticks (30 s). |

Where the next crate will appear is random and cannot be predicted. Everything
else in the game is deterministic.

## 6. Order of one tick

1. All tanks turn.
2. All tanks drive.
3. All tanks fire (lasers are traced for everyone first, then their hits apply).
4. Bullets and pellets move in 3 substeps; any hit removes the bullet and destroys the tank.
5. Mines count down; armed mines that are touched explode.
6. Crates are picked up; a new crate may appear.
7. Bullet lifetimes and cooldowns count down.
8. The end of the round is checked.

## 7. What your bot sees and sends

You write one Python file, `submission/bot.py`. The template shows the shape:

```python
from ricochet.bot import run

def decide(turn):
    return {"drive": 1, "turn": 0, "fire": False}

if __name__ == "__main__":
    run(decide)
```

`decide(turn)` is called once per tick. **Everything on the field is visible**
to every bot. `turn` has:

| Field | Meaning |
|---|---|
| `turn.tick` | current tick; your action is applied on the next tick |
| `turn.you` | your tank id (your seat: 0 to 3) |
| `turn.me` | your tank: `id, x, y, h, alive, cooldown, item, bullets, kills, death_tick` (`bullets` = your normal bullets in play) |
| `turn.tanks` | all tanks, dead ones included (`alive` false) |
| `turn.enemies` | the other tanks still alive |
| `turn.bullets` | bullets and pellets: `id, owner, x, y, vx, vy, ttl, kind ("bullet"/"pellet"), armed` |
| `turn.items` | crates on the floor: `id, kind ("scatter"/"laser"/"mine"), x, y` |
| `turn.mines` | mines: `id, owner, x, y, arm (ticks until armed; 0 = armed), ttl` |
| `turn.maze` | the `Maze` object: walls, `neighbors`, `distances_from`, `clear_line`, `point_hits`, `circle_hits` |
| `turn.info` | the start-of-game message: `players`, `names`, `params`, `time` |
| `turn.world()` | a fresh `World` you can `clone()` and `step({id: (drive, turn, fire)})` to simulate |

Useful helpers in `ricochet/engine.py`: `predict_bullets` (where every bullet
will be over the next ticks), `shot_path` (where a shot fired now would go),
`tank_move` (where a tank ends up after one tick), `heading_to`, `turn_toward`,
`direction`, and `World.trace_laser`. Simulated worlds never spawn crates.

Return a dict (or a tuple `(drive, turn, fire)`):

| Key | Meaning |
|---|---|
| `drive` | -1, 0 or 1 |
| `turn` | -1, 0 or 1 |
| `fire` | true or false |
| `say` | optional, up to 60 characters: shown in a speech bubble on the video |
| `draw` | optional, up to 4 polylines of up to 32 `[x, y]` points: drawn over the maze on the video (for example your planned shot) |

`say` and `draw` have **no effect on the game or the score**. They let viewers
see what your bot is thinking. Send `say` only when it changes; the viewer
keeps showing the last one.

Anything invalid counts as 0 / false. If `decide` raises an exception, that
tick's action is "do nothing" and the game continues.

### Program rules

- One file: `submission/bot.py`. It may import the Python standard library and
  the `ricochet` package that comes with this workspace, nothing else.
- Python 3.10 or newer. Each bot runs in its own process with the workspace
  folder on its import path.
- **Never print to stdout.** stdout is the line to the referee. Debug with
  `print(..., file=sys.stderr)`; `arena.py play` saves stderr to `logs/`.
- No network access, no reading or writing files outside your own folder, no
  starting other processes, no interfering with other bots or the referee.
- Your module-level state lives for the whole round (one process per round).

### Time limits

Timing is wall-clock, from the moment the referee sends a tick to the moment
your reply arrives.

| Rule | Value |
|---|---|
| Free time per tick | 20 ms |
| Time bank per round (spent only beyond the free 20 ms) | 2000 ms |
| Longest single reply | 250 ms |
| Extra time on the first tick (start-up) | 2000 ms |

A reply that misses its deadline is ignored: your tank does nothing that tick,
and the time waited is taken from your bank. When the bank is empty you still
get 20 ms per tick. The official tournament runs several games in parallel on
an ordinary PC, so aim well below these limits: a bot that averages a few
milliseconds per tick is safe.

### Raw protocol (only if you do not use `ricochet.bot.run`)

One JSON object per line. The referee sends `{"type": "init", ...}` once, then
`{"type": "tick", "obs": {...}}` every tick while your tank is alive, and
`{"type": "end", "result": {...}}` at the end. Reply to each tick with one line
`{"t": <tick from obs>, "drive": ..., "turn": ..., "fire": ...}`. Replies whose
`t` does not match the current tick are ignored.

## 8. How the tournament is scored

- **1v1:** every pair of bots plays every duel map twice, swapping spawn points.
  Win = 1, draw = 0.5, loss = 0.
- **Free-for-all:** every group of 3 bots plays every free-for-all map three
  times, and every group of 4 bots plays every free-for-all map four times,
  rotating seats. Each game is split into pairwise results (who lasted longer),
  weighted so that a 3-player and a 4-player game count the same for each bot.
  3-player and 4-player games are pooled into one free-for-all rating.
- Each format gets a Bradley-Terry rating on the Elo scale (400 points = 10
  times stronger) with the **baseline bot fixed at 0**.
- **Overall rating = 60% 1v1 + 40% free-for-all.** Neighbours in the table whose
  difference is not statistically clear (95% interval, resampling maps) are
  shown as tied.
- The baseline (`bots/baseline.py`) is a medium-strength, conventional bot.
  Beating it does not make a bot strong: the real opponents are bots written
  by other top AI models, and they are expected to be much stronger.
