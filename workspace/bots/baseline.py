"""Baseline: a medium-strength, conventional reference bot.

In the official ratings the baseline is the zero line. Beating it does not mean
a bot is strong: the other contestants are expected to be much stronger.

What it does each tick:
  1. Predicts every bullet 10 ticks ahead and avoids moves that run into one.
  2. Looks for a shot (straight or with bounces) that reaches an enemy's current
     position within 2.25 s without coming back at itself.
  3. Uses power-ups simply: laser if the beam hits, scatter at short range,
     mines dropped at once.
  4. Otherwise walks the maze toward a nearby power-up or the nearest enemy.
"""
import math

from ricochet.bot import run
from ricochet.engine import (
    BULLET_R, MAX_BULLETS, MINE_TRIGGER, SCATTER_LIFE, SCATTER_OFFSETS, SCATTER_SPEED, TANK_R, TURN_STEP,
    heading_to, predict_bullets, shot_path, tank_move, turn_toward,
)

LOOK = 10           # dodge horizon, ticks
SHOT_TICKS = 45     # longest shot it will plan, ticks
HIT = TANK_R + BULLET_R

last_say = [None]


def cell(x, y):
    return int(x), int(y)


def danger_time(turn, futures, drive, steer):
    """First tick (1..LOOK) at which repeating (drive, steer) gets us hit, or None if safe."""
    me = turn.me
    x, y, h = me["x"], me["y"], me["h"]
    maze = turn.maze
    m2 = (HIT + 0.06) ** 2
    mine2 = (MINE_TRIGGER + 0.08) ** 2
    for k in range(LOOK):
        h = (h + steer * TURN_STEP) % 360
        x, y = tank_move(maze, x, y, h, drive)
        for bx, by, owner, armed, kind in futures[k]:
            if owner == turn.you and not armed and k < 3:
                continue
            if (bx - x) ** 2 + (by - y) ** 2 < m2:
                return k + 1
        for m in turn.mines:
            if m["arm"] <= k + 1 and (m["x"] - x) ** 2 + (m["y"] - y) ** 2 < mine2:
                return k + 1
    return None


def plan_shot(turn, speed=None, life=None, offsets=(0,)):
    """Best (ticks_to_hit, steer, path) for firing this tick, or None."""
    me = turn.me
    best = None
    for steer in (0, -1, 1):
        h = (me["h"] + steer * TURN_STEP) % 360
        hits = []
        safe = True
        drawn = None
        for off in offsets:
            if speed is None:
                path = shot_path(turn.maze, me["x"], me["y"], h + off, SHOT_TICKS)
            else:
                path = shot_path(turn.maze, me["x"], me["y"], h + off, life, speed=speed, life=life)
            left = False
            hit_t = None
            for k, (bx, by) in enumerate(path):
                d_me = (bx - me["x"]) ** 2 + (by - me["y"]) ** 2
                if not left:
                    left = d_me > (HIT + 0.45) ** 2
                elif d_me < (HIT + 0.2) ** 2:
                    safe = False     # it would come back at us
                    break
                for e in turn.enemies:
                    if (bx - e["x"]) ** 2 + (by - e["y"]) ** 2 < (HIT - 0.04) ** 2:
                        hit_t = k
                        if drawn is None:
                            drawn = path[:k + 1]
                        break
                if hit_t is not None:
                    break        # the bullet is used up when it hits
            if hit_t is not None:
                hits.append(hit_t)
        if safe and hits and (best is None or min(hits) < best[0]):
            best = (min(hits), steer, drawn)
    return best


def plan_laser(turn):
    world = turn.world()
    me = world.tank(turn.you)
    for steer in (0, -1, 1):
        me.h = (turn.me["h"] + steer * TURN_STEP) % 360
        path, victims = world.trace_laser(turn.you)
        if turn.you not in victims and any(v != turn.you for v in victims):
            return steer, path
    return None


def waypoint(turn, goal):
    """Point to steer toward on the shortest maze route to goal (x, y)."""
    me = turn.me
    here = cell(me["x"], me["y"])
    target = cell(*goal)
    if here == target:
        return goal
    dist = turn.maze.distances_from(*target)
    nxt = min(turn.maze.neighbors(*here), key=lambda c: dist.get(c, 999), default=here)
    return nxt[0] + 0.5, nxt[1] + 0.5


def decide(turn):
    me = turn.me
    if not turn.enemies:
        return {"drive": 0, "turn": 0, "fire": False}
    say = None
    draw = None
    drive, steer, fire = 0, 0, False

    # --- attack ---------------------------------------------------------
    can_fire = me["cooldown"] == 0
    shot = None
    if can_fire and me["item"] == "laser":
        lz = plan_laser(turn)
        if lz:
            steer, fire = lz[0], True
            say, draw = "Laser!", [lz[1]]
    elif can_fire and me["item"] == "mine":
        fire = True
        say = "Mine down, backing off"
    elif can_fire and me["item"] == "scatter":
        shot = plan_shot(turn, speed=SCATTER_SPEED, life=SCATTER_LIFE, offsets=SCATTER_OFFSETS)
        if shot:
            steer, fire = shot[1], True
            say = "Scatter!"
    elif can_fire and me["bullets"] < MAX_BULLETS:
        shot = plan_shot(turn)
        if shot:
            steer, fire = shot[1], True
            say = "Fire! hits in %.1fs" % (shot[0] / 20)
            draw = [shot[2][::3] + [shot[2][-1]]]

    # --- movement -------------------------------------------------------
    if not fire:
        enemy = min(turn.enemies, key=lambda e: math.hypot(e["x"] - me["x"], e["y"] - me["y"]))
        goal = (enemy["x"], enemy["y"])
        if me["item"] is None and turn.items:
            mine_d = turn.maze.distances_from(*cell(me["x"], me["y"]))
            enemy_d = turn.maze.distances_from(*cell(enemy["x"], enemy["y"]))
            near = [i for i in turn.items
                    if mine_d.get(cell(i["x"], i["y"]), 99) <= min(6, enemy_d.get(cell(i["x"], i["y"]), 99))]
            if near:
                it = min(near, key=lambda i: mine_d.get(cell(i["x"], i["y"]), 99))
                goal = (it["x"], it["y"])
                say = "Going for the " + it["kind"]
        if say is None:
            say = "Hunting " + turn.info["names"][enemy["id"]]
        sees = turn.maze.clear_line(me["x"], me["y"], enemy["x"], enemy["y"])
        if sees and goal == (enemy["x"], enemy["y"]) and math.hypot(enemy["x"] - me["x"], enemy["y"] - me["y"]) < 4:
            want = heading_to(me["x"], me["y"], enemy["x"], enemy["y"])
            steer, drive = turn_toward(me["h"], want), 0
        else:
            tx, ty = waypoint(turn, goal)
            want = heading_to(me["x"], me["y"], tx, ty)
            steer = turn_toward(me["h"], want)
            off = abs((want - me["h"] + 180) % 360 - 180)
            drive = 1 if off <= 36 else 0

    # --- safety ---------------------------------------------------------
    futures = predict_bullets(turn.world(), LOOK)
    if danger_time(turn, futures, drive, steer) is not None:
        best = None
        for d in (1, 0, -1):
            for s in (steer, 0, -1, 1):
                t = danger_time(turn, futures, d, s)
                score = (LOOK + 1 if t is None else t, s == steer, d == 1)
                if best is None or score > best[0]:
                    best = (score, d, s)
        _, d, s = best
        fire = fire and s == steer
        drive, steer = d, s
        say = "Dodging!"

    out = {"drive": drive, "turn": steer, "fire": fire}
    if say != last_say[0]:
        out["say"] = say
        last_say[0] = say
    if draw and fire:
        out["draw"] = [[[round(x, 2), round(y, 2)] for x, y in line] for line in draw]
    return out


if __name__ == "__main__":
    run(decide)
