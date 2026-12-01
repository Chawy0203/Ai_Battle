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

### 01:05 accident
Neither python nor py was on PATH. Invoking the bundled local Python executable worked. A PowerShell range expression for reading engine.py also failed and was replaced.

### 01:05 idea
Search headings for bank shots and lasers. Plan escapes against observed bullet paths and potential enemy fire. In crowded games, favor safe power-up routes while the other tanks fight.

### 02:23 change
Copied the working reference bot to the entry while assembling the planner in a staging file. Wrote a substep-quantized ray tracer to scan firing angles cheaply.

### 04:18 change
First complete planner. It scans bank angles against stationary and moving opponents, predicts incoming fire, and searches four blocks of driving and steering for an escape. FFA navigation initially avoids the nearest fight.

### 05:18 accident
Replay 73 showed no shots in 302 ticks. The forecast marked the whole arming tick dangerous, including an earlier substep where the outgoing bullet was still inside its owner. That vetoed many viable shots. Randomized ray test matched engine positions for all 643 starting poses.

### 06:34 result
First version scored 33.3% over 60 baseline duels. The arming fix reached 48.8% over 80 different duels. In 24 four-player games with two baselines and rookie it averaged 1.58 with 15 outright wins.

### 06:34 accident
A partial edit left an indentation error in the new shooting logic. The check reported a crash; removed the stale line and reran compile and the referee check.

### 06:34 change
Now tests all nine shoot-and-move combinations, plans dodging before firing and requires a viable escape with the first action fixed.

### 08:26 result
Allowing fire from all nine move/turn combinations raised the baseline score to 78/100. Of 22 losses, 10 were to lasers, 10 to bullets and 2 to pellets. No missed ticks or crashes.

### 08:26 idea
Use the first crates and subsequent laser races as map objectives. Avoid closing range during the 160-tick normal-ammo reload; keep an escape corridor available and let far opponents waste shots.

### 12:52 result
The first distance-based navigation variant scored 76.1% over 140 baseline duels and 53.3% over 60 games against the prior bot. Modelling all enemy laser headings raised the same baseline score to 78.2%. Earlier retreat and faster crate routes still look important.

### 12:52 change
Now routing over a maze graph with costs for proximity to opponents and mines. The path follower looks ahead across several cell edges when a tank-sized corridor is clear.

### 17:56 result
Weighted routes cut ordinary enemy-bullet losses to 5 in 160 duels, but 28 losses came from enemy lasers. The escape-path coverage version scored 75.9%; a more aggressive approach scored 77.1%, and staying very far away scored only 66.8% on the 140-game block.

### 17:56 change
Added a laser planner that searches moving and turning together, then verifies the actual beam. Now testing whether misses can be baited or avoided as the enemy approaches a firing angle.

### 22:00 accident
A 2400-tick draw on seed 432 exposed a navigation oscillation. At a corner the pilot alternated between its own cell center and the next one as clearance changed, undoing the previous move. It now commits to recentering and aligns before driving.

### 22:00 change
The pilot can cycle unwanted scatter and mine pickups to free the two crate slots. Laser cover maps count how many reflected angles reach each cell from nearby enemy positions.

### 26:11 result
The corner and item-cycling fixes converted the seed 432 draw into a win. The resulting version scored 87.5% over 160 baseline duels and 57.5% over 60 against v4. Extending bullet range and adding reactive opponent-route predictions raised the same baseline score to 90.6%.

### 26:11 idea
A faraway dead end is a poor escape if a laser carrier can herd us into it. Solving a finite-horizon pursuit game on the maze graph should distinguish sustainable shelters from temporary cover.

### 29:55 result
The minimax shelter model alone lost ground on the fixed baseline set (88.7% versus 90.6%). Adding a forward/reverse arrival-time comparison and territory scoring improved the v4 matchup to 69.5% over 64 games, with first laser pickups 38 to 18. The baseline score fell to 83.1%, so this favors stronger evasive opposition.

### 29:55 change
Trying a graded laser threat model and movement plans that preserve the preferred route when evasion permits it. Testing separately against an opponent that starts the round holding a laser.

### 38:50 result
In 60 duels v14 scored 49.2% versus v11. Head-to-head games between capable dodgers are mostly decided by laser ownership. Counterfiring at a laser carrier helped slightly in the isolated stress test, but losing the laser race remains dangerous.

### 38:50 accident
The first continuous visibility-graph route follower failed 63 of 80 navigation-only races, despite healthy referee checks. It could reselect a corner it had just passed. Reverted the submission to a working grid-route variant and am testing explicit corner sequences separately.

### 41:15 accident
Two staged road-integration versions missed Navigator initialization. The referee check misleadingly printed Check passed after per-tick exceptions; stderr exposed the problem. Restored v11 immediately, fixed initialization in a separate candidate, and discarded scores from the broken variants.

### 42:47 result
The corrected visibility graph, with corner commitment and a grid fallback when progress stalls, completed all 80 navigation races. Mean arrival fell from 279 to 242 ticks, and it was faster on 66 of 80 routes.

### 42:47 change
Staged the validated graph follower for laser races, with conservative duel decisions and inverse rays to propose mobile laser shots. Each proposed beam is checked from the actual muzzle.

### 44:07 result
Final candidate v21 scored 50% in 64 duels against v11. In 28 four-player games with v4, v11 and baseline it averaged place 1.61, with pairwise scores of 73.2%, 62.5% and 85.7%. No timeouts in either series.

### 44:29 result
The final 32-game duel set against v4 finished 19 wins, 2 draws and 11 losses. In 18 three-player games against v11 and baseline it averaged place 1.83. Both series had zero missed ticks. Separate three- and four-player replay runs had empty stderr.

## Final summary

The entry traces bank shots at the engine's discrete bounce times. It compares shots from moving and stationary muzzle positions against several possible enemy routes, including drivers trying to avoid bullets already in flight. Its escape search uses all three observed bullet substeps and rejects a shot if it cannot find a viable continuation after firing.

Laser pickups decided most games between strong dodgers. The pilot uses maze routes and a visibility graph around wall ends to race for them. It checks moving laser setups in the forward direction and uses rays traced from the target to suggest bank angles. In free-for-alls it favors separation and uncontested crates while several opponents remain.

The final candidate scored 100 wins, one draw and 19 losses over 120 fresh baseline duels, with zero missed ticks. Its navigation-only test completed all 80 routes. With more time I would focus on denying the first laser when it spawns closer to an opponent. Elaborate forecasts of every possible enemy laser angle did less for survival than getting there first.
