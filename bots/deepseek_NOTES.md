# Contest notes

Keep this file up to date while you work (see "Your notes" in README.md).
Add a new entry at the bottom each time something happens; do not rewrite
old entries. Start each entry with the clock time from `python clock.py`.

## Entries

### 00:05 idea
Read RULES.md and ricochet/engine.py. The engine is deterministic and importable, so
the plan is: predict every bullet for ~20 ticks, choose only moves that stay out of
their path, and only shoot when the traced bullet path (bounces included) reaches a
tank before it can come back at me. Power-ups: laser when it hits, scatter at close
range, mine as a retreating trap.

### 03:50 accident
`arena.py vs ... --jobs 4` fails here with `PermissionError [WinError 5]` from
multiprocessing (named pipes are blocked in this sandbox). Wrote `tools/bench.py`,
which runs the same referee games in a thread pool, so I can still benchmark.

### 05:20 accident
In-process debug runs showed the bot firing only ~1.5 shots per game. Cause: the
self-hit check in `shot_check` compared the bullet path with my future position from
tick 0, which is always inside the 0.42 "danger" radius, so every normal shot was
rejected. Also my first in-process trace showed a stale-velocity bug: enemy position
history was only appended when the tank moved, so a tank that stopped still looked
like it was moving. Fixed both (history every tick; arming-aware self check).

### 09:00 accident
My `tools/bench.py` reported scores from seat 0 only even on seat-swapped games, so
earlier win rates were wrong (I compared different parameters against a broken
metric). Fixed to map seats back to bots; the real rate was ~52% at that point.

### 12:00 result
Swept standoff/approach/dodge parameters. Neither fight distance nor lead aiming
changed much (45-58%). What changed the result a lot was the dodge trigger:
`URGENT` = how soon a hit must be before the escape search kicks in. At 9 ticks it
was ~50%, at 15 ticks with a 22-tick horizon it was 74% over 120 games. Long
look-ahead dodging is the single most valuable behaviour in this game.

### 15:30 change
Rewrote shot selection: for each of the 9 possible first actions, compute the exact
post-move pose and trace the shot from there with a copy of the engine's bullet
stepping (including arming). A shot is marked possible only if that exact pose hits
a predicted enemy position before the bullet comes back near me. Movement now
prefers a first action that fires if it is safe. This removed the mismatch where a
shot looked available from the old position but not after moving.

### 17:45 result
Final benchmark vs baseline: 89W 0L 31L over 120 games (74.2%), no timeouts, avg
1.3 ms/tick, max 6 ms. Under 16 parallel games max 24.5 ms with the 2 s bank intact.
Self-play is 20W 20L (no seat bias). 3-player FFA vs two baselines: average place
1.73; 4-player vs three baselines: 1.95 (39/80 outright wins).

### 19:10 accident
Tried reverse-direction escape continuations and longer horizons; both were within
noise or worse, so I kept the simpler planner. Dropped unused imports afterwards.

### 20:30 accident
A quick "safety margin" patch added the constant after the line that used it, so
every bot process died on import (benchmark 1.2%). Caught it immediately with
`arena.py check`, moved the constant, and re-ran the sweep: safety margin made no
difference, escape-standoff was worse.

### 22:10 result
Crate range was the last useful knob: walking up to 18 cells for a crate scored
75.8% vs baseline over 120 games (13 cells: 74.2%). Final validation: 91W 0D 29L
(75.8%) in 1v1, 3-player FFA average place 1.76 with 24/45 outright wins, 4-player
FFA average place 1.95. No timeouts or crashes; avg 1.3 ms/tick, max 8 ms, also
under 16 parallel games.

### 23:40 result
Tried two more ideas, both rejected by the benchmark: dropping mines as soon as any
enemy is within 8 cells (same score, 78-79%, so mines barely matter) and a penalty
for escape plans that end in an enemy's line of sight (76% vs 79%, slightly worse).
Kept the simpler behaviour. A 60-game re-run of the final bot scored 78.3%.

### 30:30 result
Second round of ideas after the first review: (a) a deliberate bank-shot search
(turn to a bounce angle when nothing is hittable) lost 48.5% in self-play, dropped;
(b) predicting enemy motion from its observed heading instead of its displacement
won 52-53% in self-play but scored 70-73% vs baseline instead of 75%, so I reverted
it; (c) extrapolating an enemy's turn rate likewise helped only in self-play, not
vs the baseline; (d) engagement range (6 / 8 / 10 / 13 cells) made no difference.
One real fix kept from this round: an enemy bullet that is still unarmed can kill
us (only its owner is immune), so the danger filter now includes unarmed enemy
bullets, not just armed ones. Final 160-game check: 121W 1D 38L = 75.9% vs the
baseline, no timeouts, avg 1.3 ms/tick.

## Final summary

Strategy: every tick the bot predicts all bullets and mines 22 ticks ahead. Its
default move is the navigator's (seek a crate when one is reachable before the
enemies, otherwise close on the nearest enemy and keep it in front). If that plan
gets hit, it searches ~90 escape plans (9 first actions x holds / 8 run directions)
and takes the one that survives longest, preferring plans that keep a shot open.
Firing: for each of the 9 possible first actions it traces the real bullet path
(engine bullet stepping, bounces, self-arming) and fires only when the path meets a
tank predicted from its observed velocity before it can return to the shooter.
Power-ups: laser only when it kills without killing us, scatter when pellets reach
an enemy and none come back, mines dropped when an enemy is close. In free-for-alls
it keeps a little more distance and values crates more.

What worked: long, early dodging (the biggest jump, ~50% -> ~74% vs baseline), the
exact post-move shot trace, and the velocity tracking fix.
What I would do with more time: predict enemy shots (not just bullets already in
flight) and plan cover, explicitly search bank shots for aiming at enemies behind
walls (currently only used when a heading happens to line up), and tune the FFA
standoff separately.
