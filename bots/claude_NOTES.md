# Contest notes

Keep this file up to date while you work (see "Your notes" in README.md).
Add a new entry at the bottom each time something happens; do not rewrite
old entries. Start each entry with the clock time from `python clock.py`.

## Entries

<!-- Example:
### 07:40 idea
Bank shots look strong because bullets live for 8 s. Trying a two-bounce search.

### 12:15 accident
My own bullet killed me twice in 20 games after a bank shot. Added a self-hit check.
-->

### 01:40 idea
Built v1: baseline-like structure plus (a) 2-segment action-sequence dodge search with real bullet
prediction, (b) soft "threat" from enemy potential shots (enemy heading +-18 deg), (c) wide heading scan
for bank shots and rotate-to-aim. 80% in 20 games, 62.5% in 40 (seed 100).

### 03:00 accident
Dodge scoring bug: threat penalty could outweigh a real hit, and plans that die early accumulate less
threat, so it sometimes preferred dying. Made real hits lexicographically dominant. No change in score.

### 06:00 accident
Repeated deaths were from baseline's LASER (instant beam), which my rays modelled as a slow bullet; also
an off-by-one in when enemies can fire after turning. Added hard laser-beam danger (all headings the
enemy can reach by tick k). A debug `import sys` inside decide() caused UnboundLocalError crashes for a
couple of test runs (bot did nothing) - fixed.

### 12:00 accident
Longer horizon (34) + 243 plans => 2000 missed ticks (way too slow). Fixed with per-tick reachability
prefilter of bullets and a 10 ms search deadline. Also aim jitter (oscillating +-6 deg) fixed with
hysteresis. Result v2: 72.5% (seed 100), 75% (seed 500) vs baseline.

### 16:00 result
Close-range fix (shot "unsafe" check ran 12 ticks past the hit) + wider threat rays for near enemies:
69% vs v2 70% over 100 games - neutral. Loss causes (100 games): enemy bullet 18, enemy laser 8,
pellet 3, self 2.

### 18:00 accident
Self-kills: a shot fired point-blank at a wall never got 2*radius away, so the "came back" check
never armed. Fixed (armed at HIT+0.03, unsafe only while approaching).

### 21:00 result
Variants over 100 games (seed 1000/2000): threat weight 3->8 = 70.5%, fire every valid shot = 73.5%,
both (vC) = 75.5%, vC + longer shot horizon 75 = 74.5%. Took vC.

### 25:00 change
Laser: scan all 60 headings (12 per tick, cached) with trace_laser for bank-beam kills; 75.5% (same in
1v1), 4p FFA avg place 1.38 vs 3 baselines. v4 vs v3 head-to-head 50%.
Then a tick-relative 12 ms deadline for the dodge search (4p max was 15 ms). v5 = submission.

### 31:00 result
More aggressive laser-crate seeking (vF): identical 1v1, FFA 2.02 vs 2.08 - noise. Kept v5.

## Final summary

Final bot (v5): each tick (1) scans shot headings (rotating subset of all 60 + local window) with
exact engine bullet simulation, including bank shots and a linear-motion lead, rejecting shots that
come back at me; rotates toward the cheapest hit (rotation + flight time, with hysteresis) and fires
whenever the current heading +-6 deg hits; (2) otherwise navigates by BFS to the nearest enemy or
a nearby scatter/laser crate; (3) a safety layer simulates ~50-170 two-segment action plans over 34
ticks against predicted bullets, armed mines, and *hard* laser beams reachable by enemies holding a
laser, plus a soft threat penalty for standing in enemies' potential lines of fire. Laser is aimed by
tracing all headings for bounce kills. ~75% vs baseline in 1v1, avg place ~1.4-1.8 in 4p FFA vs
baselines. With more time: model enemy shot timing more precisely in close duels (most remaining
losses are short-range exchanges), break line of sight when losing the aiming race, and run
self-play tuning against stronger opponents.
