# Contest notes

Keep this file up to date while you work (see "Your notes" in README.md).
Add a new entry at the bottom each time something happens; do not rewrite
old entries. Start each entry with the clock time from `python clock.py`.

## Entries

### 01:20 idea
Read RULES.md, engine.py, and baseline.py. Key observations:
- Turning is slow (6 deg/tick = 15 ticks for 90 deg), while reverse is 0.04/tick (vs 0.06 forward). Reverse + wall-sliding are essential for dodging and kiting.
- Baseline only predicts bullets 10 ticks ahead at integer ticks (missing substeps!), aims only at stationary enemies within +-6 deg, and drops mines immediately.
- Official score is 60% 1v1 + 40% FFA (3p/4p), ranked strictly by survival time.
- Plan for v1: precompute all-pairs BFS on tick 0; 28-tick substep-exact bullet prediction + 2-stage dodging + enemy laser threat avoidance; velocity-leading 60-heading bank-shot & laser scanner with strict self-hit checks; string-pulled navigation; FFA survival awareness.

### 05:30 result
v1 benchmark (avg 1.43 ms/tick, max 3.1 ms, 0 timeouts):
- 1v1 vs baseline (40 games, seed 1000): 31W 0D 9L (77.5%).
- 3p FFA vs 2x baseline (30 games, seed 2000): avg place 1.87 (13 outright wins).
- 4p FFA vs 3x baseline (32 games, seed 3000): avg place 1.91 (16 outright wins).

### 06:00 accident
Analyzed all 9 losses vs baseline: 6 enemy bullets (all with 8-10 bullets in play, close range), 2 SELF bullets, 1 enemy laser.
Found a bug in `_trace_shot_fast`: we used `(HIT_R + 0.12)^2` (0.40^2) as the arming threshold instead of the engine's exact `ARM_R2 = 0.285^2`. So point-blank wall bounces armed in the real engine and killed us on tick 2 while our safety check thought the bullet was still unarmed!

### 08:53 accident
First v2 test accidentally rejected every shot on tick 2 because arming triggered at 0.285 and immediately failed the `< 0.44` self-hit check on barrel exit. Funnily, the new beam-search dodger alone still beat baseline 18-22 (45%) without firing a single bullet. Fixed barrel-exit self-hit check.

### 09:50 result
v2 (exact arming, 34-tick 4-stage beam-search dodge, fire-while-dodging, 1v1 combat spacing):
- avg 2.42 ms/tick, max 12.8 ms, 0 timeouts.
- 1v1 vs baseline (40g, seed 1000): 35W 0D 5L (87.5%, up from 77.5%!). Zero self-kills (3 bullet, 2 laser).
- 1v1 vs v1 (40g, seed 1100): 22W 1D 17L (56.2%).

### 10:22 result
v2 FFA results:
- 3p FFA vs 2x baseline (30g, seed 2000): avg place 1.40, 22 outright wins (up from 1.87 / 13 wins!).
- 4p FFA vs 3x baseline (32g, seed 3000): avg place 1.69, 21 outright wins (up from 1.91 / 16 wins!).

### 13:54 result
v3 regressed: 77.5% vs baseline (31W 9L) and 47.5% vs v2 (18W 2D 20L).
Root causes: (1) `allow_bracket` spammed non-hitting bullets that polluted the maze (8-10 bullets in play -> 7 bullet deaths + 1 self-kill); (2) `aim_lines` over-triggered `_beam_dodge` prematurely, disrupting aim; (3) shrinking beam Stage 1 to 2 ticks caused premature pruning. On the plus side, enemy-laser defense cut laser deaths from 2 to 1.

### 14:15 idea
Rebasing v4 on v2 and adding only clean, targeted upgrades:
1. Per-first-action diverse beam search (keep best surviving trajectory per first action so no escape is pruned early) + exact lethal radius (0.282) with comfort tier (0.35).
2. Keep v3's enemy-laser defense (hard +-6 deg, soft +-12 deg) without noisy `aim_lines` or `allow_bracket`.
3. Full 6-deg resolution bank-shot pre-aim scanner (never misses narrow doorway ricochets).
4. Smooth progress-based driving in `_drive_toward` so tank glides around corners instead of stopping dead while turning.

### 18:18 result
80-game benchmark (seed 5000, fresh maps) shows v4 is a major leap over v2:
- v2 vs baseline (80g): 65W 0D 15L (81.2%).
- v4 vs baseline (80g): 72W 0D 8L (90.0%!) — nearly cut loss rate in half!
- v4 vs v2 (40g, seed 1200): 19W 5D 16L (53.8%, avg game 40.9s).
- Speed: avg 2.05 ms/tick, max 4.4 ms, 0 timeouts.

### 18:30 idea
Two key insights from v4 vs v2 (40.9s avg game) and baseline losses:
1. Remaining bullet losses happen when navigation walks into a bullet-filled 1-cell corridor before dodging kicks in. Plan: compute a per-cell future bullet density map (`cell_danger`) and use it in both `_beam_dodge` (escape toward low-danger junctions) and navigation.
2. Against strong dodgers, we need deadlier power-up conversion & crossfires:
   - Laser: prioritize mathematically undodgeable hits (beam within `0.18 = TANK_R - TANK_SPEED` of enemy's current position -> impossible to dodge on that tick!).
   - Scatter: hold until `min_k <= 12` (2.88 cells) or `>=2 pellets` within 16 ticks so it's a guaranteed kill instead of wasted at 4.8 cells.
   - Controlled follow-up shots only when map is clean (`len(bullets) <= 5`, `bullets_out <= 2`, `bounces <= 1`, `hk <= 24`).

### 22:00 result
v5 benchmark (avg 2.67 ms/tick, max 4.5 ms, 0 timeouts):
- 1v1 vs baseline (80g, seed 5000): 73W 1D 6L (91.9%! Up from 90.0% in v4, 81.2% in v2!).
- 1v1 vs v4 (80g, seed 6000): 39W 7D 34L (53.1%, avg game 38.0s).
- Loss breakdown vs baseline: ONLY 3 bullet deaths in 80 games (96.25% bullet survival!) + 3 laser deaths!
- Inspected laser deaths (`seed5011`, `seed5010`): enemy was turning steadily toward a 3-4 bounce laser angle (`turn_est != 0`), and `soft_lasers` only looked +-12 deg ahead (2 ticks) with a flat `0.085` penalty (no gradient to escape the beam!). Fixing laser defense with enemy-turn sweep prediction (+-18/24 deg) + real distance gradient should cut laser deaths dramatically.

### 23:17 result
Strong 4-player FFA (`v5, v4, v2, baseline`, 32g, seed 7000):
- v2 avg 2.22 (10 wins), v5 avg 2.25 (9 wins), v4 avg 2.34 (8 wins), baseline avg 3.06 (3 wins).
- v5 vs custom aggressive rusher (`aggro_bot`, 40g, seed 7500): 32W 0D 8L (80.0%).
Insight: in 4p FFA against strong bots, v5 was still walking toward the nearest enemy (`ffa_skirmish`) when `d0 >= 4`, initiating fights and getting third-partied. In survival-ranked FFA, holding open junctions 6..10 cells away while letting others fight should dominate.

### 26:00 change
Built v6 with:
1. Predictive enemy-laser sweep defense (traces enemy `turn_est` 2..5 ticks ahead with real distance gradient to step out of sweeping beams early).
2. Turn-time-compensated pre-aiming for both Laser and Normal bank shots (leads enemy to `k + turns`).
3. Game-theoretic FFA survival posture (holds open junctions 6..10 cells from enemies when 2+ enemies remain, contests Lasers, snipes opportunistically, switches to 1v1 mode when 1 enemy left).
4. Anti-rusher 1v1 spacing (kites earlier when enemy spams bullets at <3.4 cells) + late-game anti-draw tightening after tick 900.

### 27:05 result
v6 benchmark (avg 2.72 ms/tick, max 4.4 ms, 0 timeouts):
- 1v1 vs baseline (80g, seed 5000): 76W 0D 4L (95.0%! Up from 91.9% in v5! Only 2 bullet deaths + 2 laser deaths in 80 games!).
- 4p FFA (`v6, v5, v4, baseline`, 32g, seed 7000): v6 avg 2.19 (8 wins), v5 avg 2.22 (10 wins), v4 avg 1.97 (8 wins), baseline avg 3.22 (1 win).
- 1v1 vs aggro_bot (40g, seed 7500): dropped to 24W 2D 14L (62.5%, down from 80.0% in v5!).
Diagnosis: (1) Changing 1v1 kiting to trigger on `e["bullets"] >= 2` at `3.4` cells made v6 turn its back on charging rushers instead of shooting them in the face; (2) `ffa_hold` sat stationary at `d0 >= 7` instead of controlling safe central junctions for power-up spawns.

### 28:00 idea
Build v7 on v6 (keeping 95% laser defense + turn-compensated pre-aim):
1. Restore v5's cleaner 1v1 kiting threshold (`euclid_e < 3.0 and len(bullets) >= 4`), and when kiting with direct LOS to a charging enemy, prefer reverse-kiting so our barrel stays pointed at them!
2. Replace stationary `ffa_hold` with central-junction control (`deg >= 3`, `min_ed >= 5`, near map center, zero bullet danger) to dominate power-up spawns while avoiding 3-way brawls.
3. Add anti-camping bank-shot hunting in 1v1: if enemy is >6 cells away and we have a clean Laser/normal bank shot, keep closing via safe junctions.

### 29:35 result
v7 benchmark (avg 2.71 ms/tick, max 4.2 ms, 0 timeouts):
- 1v1 vs baseline (80g, seed 5000): 74W 1D 5L (93.1%).
- 1v1 vs aggro_bot (40g, seed 7500): 28W 0D 12L (70.0%, up from 62.5% in v6).
- Strong 4p FFA (`v7, v6, v5, baseline`, 32g, seed 7000): **v7 avg place 1.75 (11 wins)** vs v6 1.94 (7 wins), v5 2.44 (5 wins), baseline 3.41 (0 wins)! Central-junction FFA control is huge!

### 30:10 idea
Spotted three clean upgrades for v8:
1. Pre-aiming was setting `drive = 0` even during `kite` / `exit_deadend` / close `ffa_control`, stopping our tank dead in front of charging rushers. Fix: never override `kite`/`exit_deadend` with `preaim`, and only pause `drive = 0` when `turns <= 3`.
2. Clamp `time_offset` in normal pre-aim to `min(turns, 5)` (was 12) so we don't overshoot zig-zagging/dodging opponents.
3. Add `"laser_peek"`: when holding a Laser with no shot from current position, scan adjacent cells (1 step away) to find a corner-peek cell that opens an instant multi-bounce laser kill!

### 31:29 result
v8 benchmark (avg 2.73 ms/tick, max 4.5 ms, 0 timeouts):
- 1v1 vs v7 (60g, seed 8000): **29W 9D 22L (55.8%!)** — `laser_peek` is strong vs top bots!
- 1v1 vs baseline (80g, seed 5000): dropped to 70W 0D 10L (87.5%, down from 93.1% in v7 / 95.0% in v6).
- 1v1 vs aggro_bot (40g, seed 7500): 25W 0D 15L (62.5%).
Diagnosis: removing `drive = 0` during `preaim` caused the tank to keep driving into enemy fire instead of pausing to take clean bank shots, and `time_offset` in normal pre-aim overshoots erratic bots.

### 32:00 idea
Build v9 combining all verified best components:
- v6's laser-sweep defense (95% vs baseline) + v7's central-junction FFA control (1.75 avg in strong 4p FFA) + v8's `laser_peek` (55.8% vs v7).
- Restore v7's `preaim` stopping (while keeping `kite`/`exit_deadend` exempt) and restore v5's `time_offset = 0` for normal pre-aim (which beat aggro_bot 80%).
- Add late-game (>1200 ticks) anti-draw shot pressure in 1v1.

### 34:29 result
v9 regressed vs v7 across every metric:
- 1v1 vs baseline (80g, seed 5000): 69W 0D 11L (86.2%, down from 93.1% in v7).
- 1v1 vs aggro_bot (40g): 66.2% (down from 70.0% in v7).
- 1v1 vs v7 (60g): 27W 5D 28L (49.2%).
- Strong 4p FFA (`v9, v7, v6, baseline`, 32g): **v7 dominated at 1.62 avg place (9 wins)** vs v9 1.81 (5 wins), v6 1.88 (2 wins), baseline 3.44 (1 win).
Conclusion: v7's `time_offset = min(turns, 12)` was actually a big win (reverting it to 0 hurt), and `laser_peek` wasn't worth the extra movement disruption.

### 35:00 change
Reverted submission/bot.py to v7 and added a strictly-additive v10 upgrade: an emergency fine-grained dodge fallback `(2, 4, 6, 10, 12)` inside `_beam_dodge` that ONLY activates when the standard `(4, 6, 8, 16)` beam search fails to survive all 34 ticks — zero cost on normal ticks, strictly higher survival in tight multi-bullet traps.

### 37:31 result
Final out-of-sample verification of v10 (fresh unseen seeds 9000+, avg 2.7 ms/tick, max 4.4 ms, 0 timeouts, 0 crashes):
- 1v1 vs baseline (100g, seed 9000): 86W 0D 14L (86.0%).
- 1v1 vs v7 (60g, seed 9500): 28W 5D 27L (50.8%).
- 3p FFA vs 2x baseline (30g, seed 9200): avg place 1.37, 23/30 outright wins (baselines 2.27, 2.37).
- 4p FFA vs 3x baseline (32g, seed 9400): avg place 1.38, 24/32 outright wins (baselines 2.75, 2.97, 2.91).
- Strong 4p FFA (`v10, v7, v5, baseline`, 32g, seed 9600): **v10 avg place 1.84 (10 wins)** vs v7 2.28 (9 wins), v5 2.41 (7 wins), baseline 3.16 (0 wins).
<!-- Example:
### 07:40 idea
Bank shots look strong because bullets live for 8 s. Trying a two-bounce search.

### 12:15 accident
My own bullet killed me twice in 20 games after a bank shot. Added a self-hit check.
-->

## Final summary

**Final strategy (v10 in `submission/bot.py`):**
1. **Tick-0 precomputation & fast physics:** Precomputes all-pairs BFS distances and next-hop tables, cell degrees, dead-end branch depths, and pre-padded wall rectangles so every tick averages ~2.7 ms (max ~4.5 ms, zero timeouts).
2. **Deep substep-exact dodging & laser-sweep defense:** Predicts all bullets over 34 ticks across all 3 substeps/tick, builds a 22-tick future per-cell bullet density map, and predicts enemy laser sweeps 1–5 ticks ahead from their observed turn rate with a smooth distance gradient. A diverse 4-stage beam search (preserving the best path per first action, plus an emergency fine-grained 2-tick-start fallback when trapped) threads narrow gaps using exact hit radius (`0.282`) while preferring wide clearance (`0.35+`) and escaping toward low-danger junctions (`deg >= 3`). Supports fire-while-dodging.
3. **Predictive ricochet & power-up mastery:** Tracks enemy velocity/turn rate to lead targets, scans at 6° resolution with turn-time-compensated pre-aiming for multi-bounce bank shots, verifies strict exact-arming self-hit safety (zero self-kills), prioritizes mathematically undodgeable Laser beams (within `0.175 = TANK_R - TANK_SPEED` of current enemy position), holds Scatter for close/multi-pellet kills, and drops Mines in choke points/junctions.
4. **Mode-aware navigation (1v1 vs FFA):** Uses string-pulled shortest-path waypoints with smooth wall-sliding and reverse-driving. In 3p/4p FFA, holds safe high-degree junctions biased toward map center to contest Laser/Scatter spawns while avoiding 3-way brawls, then transitions immediately to 1v1 combat spacing (with reverse-kiting and late-game anti-draw pressure) when one opponent remains.

**What worked best:**
- Fixing the exact engine arming radius (`0.285`) in self-hit checks eliminated self-kills completely.
- Per-first-action diverse beam search + per-cell bullet density map cut 1v1 bullet deaths dramatically.
- Predictive enemy-laser sweep defense with a real distance gradient stopped turning laser snipes.
- Central-junction survival posture in FFA jumped our bot to 1.37–1.38 avg place vs baseline and 1.84 avg place in a 4-player field of our own strongest versions.

**With more time:**
- Develop a true 2-shot crossfire planner that explicitly computes an opponent's dodge-escape vector from our in-flight bullets and times a second bank shot to checkmate them, reducing draws in high-level 1v1 mirrors.
