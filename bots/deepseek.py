"""Ricochet Rumble bot.

Strategy
--------
* Safety first: every tick we predict all bullets for the next ~20 ticks.  The
  preferred ("navigation") move is checked; if it gets us killed we search a
  large set of escape plans (first action x compass heading to run to) and take
  the one that survives longest.  Armed mines are treated the same way.
* Shooting: a bullet is only fired when its real path -- bounces included --
  passes through a predicted enemy position before it can come back at us.
  Aiming leads the target using its observed velocity.
* Power-ups: laser only if it kills without killing us, scatter at close range,
  mines dropped as retreating traps.  Crates are collected when we can beat the
  enemies to them.
"""
from __future__ import annotations

import math
import sys
import time
import traceback

from ricochet.bot import run
from ricochet.engine import (
    BULLET_R, BULLET_SPEED, MAX_BULLETS, SCATTER_LIFE, SCATTER_OFFSETS, SCATTER_SPEED,
    TANK_R, TURN_STEP, Bullet, bullet_substep, direction, heading_to, predict_bullets,
    shot_path, tank_move, turn_toward,
)

HIT = TANK_R + BULLET_R            # 0.28
SAFE_MARGIN = 0.05                 # extra clearance kept from bullets
SAFE2 = (HIT + SAFE_MARGIN) ** 2   # avoid bullets this close
SHOT_SAFE2 = (HIT + 0.14) ** 2     # a returning shot this close to us is dangerous
MINE2 = 0.80 ** 2                  # armed mine danger radius
HORIZON = 22                       # dodge look-ahead, ticks
URGENT = 15                        # only dodge when a hit comes this soon
MAX_SHOT = 100                     # longest bullet path we search, ticks
FIRE_SHOT = 48                     # a shot worth taking now must hit within this
FIGHT_MODE = 0                     # 0 approach/retreat, 1 stop, 2 always approach, 3 standoff 4
ESCAPE_BACK = 0                    # also consider reversing escapes
SUPPRESS = 1                       # speculative shots at visible enemies
ESCAPE_STANDOFF = 0                # when dodging, also prefer distance from enemies
LEAD = 1                           # 1 lead the target, 0 aim at its current position
ITEM_RANGE = 18                    # BFS cells we will walk for a crate
FIGHT_LOS = 10.0                   # engage an enemy in plain sight at this range
MINE_DROP = 4.5                    # drop a held mine when an enemy is this close
EXPOSE = 0                         # penalise escape plans ending in enemy line of sight
BANK = 0                           # search bounce angles when nothing is hittable
TRACK_HEADING = 0                  # predict enemy motion from its heading
TRACK_TURN = 0                     # also extrapolate an enemy's turn rate

S = {"hist": {}, "last": None, "last_say": None, "bank": None}


def cell(x, y):
    return int(x), int(y)


def angle_diff(a, b):
    """Signed difference b - a in (-180, 180]."""
    return (b - a + 180) % 360 - 180


# ---------------------------------------------------------------------------
# observations and simple prediction
# ---------------------------------------------------------------------------
def update_hist(turn):
    hist = S["hist"]
    for t in turn.tanks:
        if t["alive"]:
            tr = hist.setdefault(t["id"], [])
            tr.append((t["x"], t["y"], t["h"]))
            if len(tr) > 6:
                del tr[0]
        else:
            hist[t["id"]] = []


def velocity(tid):
    """(heading, drive) estimate from the last ticks, or None."""
    tr = S["hist"].get(tid) or []
    if len(tr) < 3:
        return None
    dx2, dy2 = tr[-1][0] - tr[-3][0], tr[-1][1] - tr[-3][1]
    dx1, dy1 = tr[-1][0] - tr[-2][0], tr[-1][1] - tr[-2][1]
    d2 = math.hypot(dx2, dy2) / 2.0
    d1 = math.hypot(dx1, dy1)
    if d1 < 0.018 and d2 < 0.022:
        return (0, 0)
    hd = heading_to(0.0, 0.0, dx2, dy2) if d2 > 0.008 else heading_to(0.0, 0.0, dx1, dy1)
    if d2 > 0.05 or d1 > 0.05:
        return (hd, 1)
    if d2 > 0.03 or d1 > 0.03:
        return (hd, -1)
    return (0, 0)


def build_tracks(turn, length=MAX_SHOT + 4):
    """For every enemy: predicted position at each future tick (constant motion)."""
    maze = turn.maze
    out = {}
    for e in turn.enemies:
        v = velocity(e["id"])
        pts = [(e["x"], e["y"])]
        if v is not None and v[1] != 0:
            hd, drive = (e["h"], v[1]) if TRACK_HEADING else v
            tr = S["hist"].get(e["id"]) or []
            dtr = 0
            if TRACK_TURN and len(tr) >= 2:
                dtr = (tr[-1][2] - tr[-2][2] + 180) % 360 - 180
                dtr = max(-TURN_STEP, min(TURN_STEP, dtr))
            x, y = e["x"], e["y"]
            for _ in range(length):
                hd = (hd + dtr) % 360
                x, y = tank_move(maze, x, y, hd, drive)
                pts.append((x, y))
        else:
            pts = pts * (length + 1)
        out[e["id"]] = pts
    return out


def intent_track(x, y, h, target, length, maze):
    """Track of a tank that turns toward target and drives there (prediction variant)."""
    pts = []
    for _ in range(length):
        want = heading_to(x, y, target[0], target[1])
        err = angle_diff(h, want)
        t = 0 if err == 0 else (1 if err > 0 else -1)
        h = (h + t * TURN_STEP) % 360
        d = 1 if abs(err) <= 36 else 0
        x, y = tank_move(maze, x, y, h, d)
        pts.append((x, y))
    return pts


# ---------------------------------------------------------------------------
# movement simulation / safety
# ---------------------------------------------------------------------------
def simulate(maze, x, y, h, first, cont, horizon):
    """Simulate one movement plan.

    first = (drive, turn) for this tick.  cont = (target_heading, drive) for the
    following ticks, or None to keep repeating `first`.
    Returns (positions after each tick, final heading).
    """
    pos = []
    hh = h
    for k in range(horizon):
        if k == 0:
            d, t = first
        elif cont is None:
            d, t = first
        else:
            th, cd = cont
            err = angle_diff(hh, th)
            t = 0 if err == 0 else (1 if err > 0 else -1)
            d = cd if abs(err) <= 42 else 0
        hh = (hh + t * TURN_STEP) % 360
        x, y = tank_move(maze, x, y, hh, d)
        pos.append((x, y))
    return pos, hh


def danger(pos, bullets, mines, horizon):
    """Earliest tick (0-based) at which the plan is hit; horizon if safe."""
    for k in range(horizon):
        x, y = pos[k]
        for bx, by in bullets[k]:
            if (bx - x) * (bx - x) + (by - y) * (by - y) < SAFE2:
                return k
        for mx, my, arm in mines:
            if arm <= k + 1 and (mx - x) * (mx - x) + (my - y) * (my - y) < MINE2:
                return k
    return horizon


# ---------------------------------------------------------------------------
# shooting
# ---------------------------------------------------------------------------
def shot_check(maze, x, y, heading, my_pos, tracks, maxt=MAX_SHOT):
    """Trace a shot exactly like the engine.  Returns (hit_tick, enemy_id) or (None, None).

    A shot is rejected if the bullet, once armed, passes close to where we will be.
    """
    dx, dy = direction(heading)
    b = Bullet(0, -1, x, y, dx * BULLET_SPEED, dy * BULLET_SPEED, maxt, "bullet")
    n = len(my_pos)
    armed = False
    for k in range(maxt):
        for _s in range(3):
            bullet_substep(maze, b)
            if not armed:
                mx, my = my_pos[k] if k < n else my_pos[-1]
                if (b.x - mx) ** 2 + (b.y - my) ** 2 > 0.285 ** 2:
                    armed = True
        mx, my = my_pos[k] if k < n else my_pos[-1]
        if armed and (b.x - mx) ** 2 + (b.y - my) ** 2 < (HIT + 0.03) ** 2:
            return None, None
        for tid, tr in tracks.items():
            ex, ey = tr[k] if k < len(tr) else tr[-1]
            if (b.x - ex) ** 2 + (b.y - ey) ** 2 < (HIT - 0.02) ** 2:
                return k, tid
    return None, None


def shot_path_of(maze, x, y, heading, maxt=MAX_SHOT):
    return shot_path(maze, x, y, heading, maxt)


def aim_point(track, x, y):
    """Lead a target: where it will be when the bullet gets there."""
    if not LEAD:
        return track[-1]
    tx, ty = track[-2]
    for _ in range(3):
        t = math.hypot(tx - x, ty - y) / BULLET_SPEED
        k = int(t)
        if k >= len(track):
            k = len(track) - 1
        tx, ty = track[k]
    return tx, ty


def try_laser(turn, x, y, h):
    world = turn.world()
    t = world.tank(turn.you)
    t.x, t.y, t.h = x, y, h
    path, victims = world.trace_laser(turn.you)
    if turn.you in victims:
        return None
    if not victims:
        return None
    return path


def scatter_targets(turn, x, y, h, tracks):
    """Fire the scatter gun if pellets reach enemies and none come back at us."""
    hits = 0
    for off in SCATTER_OFFSETS:
        p = shot_path(turn.maze, x, y, (h + off) % 360, SCATTER_LIFE,
                      speed=SCATTER_SPEED, life=SCATTER_LIFE)
        risk = False
        for k, (px, py) in enumerate(p):
            if k > 3 and (px - x) ** 2 + (py - y) ** 2 < SHOT_SAFE2:
                risk = True
                break
        if risk:
            continue
        for k, (px, py) in enumerate(p):
            hit = False
            for tr in tracks.values():
                ex, ey = tr[k] if k < len(tr) else tr[-1]
                if (px - ex) ** 2 + (py - ey) ** 2 < (HIT - 0.02) ** 2:
                    hit = True
                    break
            if hit:
                hits += 1
                break
    if not hits:
        return None
    return hits


# ---------------------------------------------------------------------------
# navigation
# ---------------------------------------------------------------------------
def next_cell(maze, start, goal):
    if start == goal:
        return goal
    dist = maze.distances_from(*goal)
    best = None
    for n in maze.neighbors(*start):
        d = dist.get(n, 999)
        if best is None or d < best[0]:
            best = (d, n)
    return best[1] if best else goal


def choose_goal(turn):
    """Returns (mode, aim_point, waypoint, enemy_id, standoff_drive)."""
    me = turn.me
    maze = turn.maze
    x, y = me["x"], me["y"]
    here = cell(x, y)
    enemies = turn.enemies
    ffa = turn.info["players"] > 2
    dist_here = maze.distances_from(*here)

    # power-up?
    if me["item"] is None and turn.items:
        enemy_d = [maze.distances_from(*cell(e["x"], e["y"])) for e in enemies]
        best = None
        for it in turn.items:
            ic = cell(it["x"], it["y"])
            dme = dist_here.get(ic, 99)
            if dme > ITEM_RANGE:
                continue
            den = min((d.get(ic, 99) for d in enemy_d), default=99)
            margin = 4 if ffa else 1
            if dme <= den + margin or dme <= 3:
                sc = dme + (0 if it["kind"] == "laser" else 1)
                if best is None or sc < best[0]:
                    best = (sc, it)
        if best is not None:
            it = best[1]
            nxt = next_cell(maze, here, cell(it["x"], it["y"]))
            return "item", (it["x"], it["y"]), (nxt[0] + 0.5, nxt[1] + 0.5), None, 1

    # fight or approach the nearest enemy
    ei = min(range(len(enemies)),
             key=lambda i: dist_here.get(cell(enemies[i]["x"], enemies[i]["y"]), 99))
    e = enemies[ei]
    dx, dy = e["x"] - x, e["y"] - y
    dist = math.hypot(dx, dy)
    los = maze.clear_line(x, y, e["x"], e["y"])
    if los and dist < (8.5 if ffa else FIGHT_LOS):
        return "fight", None, None, e["id"], 0
    nxt = next_cell(maze, here, cell(e["x"], e["y"]))
    return "nav", None, (nxt[0] + 0.5, nxt[1] + 0.5), e["id"], 1


def desired(turn, goal, tracks):
    """(want_heading, base_drive, goal_point_for_progress)."""
    me = turn.me
    maze = turn.maze
    x, y, h = me["x"], me["y"], me["h"]
    mode, aim, wp, eid, stand = goal
    if mode == "fight":
        tr = tracks.get(eid)
        if tr is None:
            e = next(t for t in turn.enemies if t["id"] == eid)
            return heading_to(x, y, e["x"], e["y"]), 1, (e["x"], e["y"])
        ax, ay = aim_point(tr, x, y)
        want = heading_to(x, y, ax, ay)
        dist = math.hypot(ax - x, ay - y)
        ffa = turn.info["players"] > 2
        if FIGHT_MODE == 1:
            dv = -1 if dist < 2.0 else 0
        elif FIGHT_MODE == 2:
            dv = -1 if dist < 1.6 else 1
        elif FIGHT_MODE == 3:
            dv = 1 if dist > 5.0 else (0 if dist > 3.0 else -1)
        else:
            if dist < (2.4 if ffa else 1.9):
                dv = -1
            else:
                dv = 1
        return want, dv, (ax, ay)
    if mode == "item":
        want = heading_to(x, y, wp[0], wp[1])
        return want, 1, aim
    want = heading_to(x, y, wp[0], wp[1])
    return want, 1, wp


# ---------------------------------------------------------------------------
# main decision
# ---------------------------------------------------------------------------
def _decide(turn):
    t0 = time.perf_counter()
    me = turn.me
    if not me["alive"] or not turn.enemies:
        return {"drive": 0, "turn": 0, "fire": False}
    update_hist(turn)
    maze = turn.maze
    x, y, h = me["x"], me["y"], me["h"]
    ffa = turn.info["players"] > 2

    # bullets and mines we must avoid
    fut = predict_bullets(turn.world(), HORIZON)
    # an unarmed bullet cannot hurt its owner, but it can still kill us
    bullets = [[(b[0], b[1]) for b in fut[k] if b[3] or b[2] != turn.you] for k in range(HORIZON)]
    mines = [(m["x"], m["y"], m["arm"]) for m in turn.mines]

    tracks = build_tracks(turn)
    goal = choose_goal(turn)
    want, base_drive, progress_pt = desired(turn, goal, tracks)

    # --- pose after every possible first action -------------------------
    poses = {}
    for dd in (-1, 0, 1):
        for tt in (-1, 0, 1):
            hh = (h + tt * TURN_STEP) % 360
            px, py = tank_move(maze, x, y, hh, dd)
            poses[(dd, tt)] = (px, py, hh)

    # --- which first actions give a hit right now? ----------------------
    item = me["item"]
    can_fire = me["cooldown"] == 0
    fire_actions = {}
    if can_fire and item is None and me["bullets"] < MAX_BULLETS:
        for act, (px, py, hh) in poses.items():
            ht, _ = shot_check(maze, px, py, hh, [(px, py)] * HORIZON, tracks, FIRE_SHOT)
            if ht is not None:
                fire_actions[act] = ht

    # --- bank-shot aiming: nothing hittable, look for a bounce angle -----
    if BANK and not fire_actions and can_fire and item is None and me["bullets"] < 4:
        ah = S.get("aim_h")
        if ah is not None and (S.get("aim_until", 0) < turn.tick or abs(angle_diff(h, ah)) > 90):
            ah = S["aim_h"] = None
        if ah is None and turn.tick % 5 == 0 and time.perf_counter() - t0 < 0.010:
            best = None
            for hh in range(0, 360, 6):
                off = abs(angle_diff(h, hh))
                if off > 84:
                    continue
                ht, _tid = shot_check(maze, x, y, hh, [(x, y)] * HORIZON, tracks, 40)
                if ht is not None and ht <= 34:
                    sc = ht + 0.20 * off
                    if best is None or sc < best[0]:
                        best = (sc, hh)
            if best is not None:
                S["aim_h"] = best[1]
                S["aim_until"] = turn.tick + 14
        if S.get("aim_h") is not None:
            want = S["aim_h"]
            base_drive = 0

    err = abs(angle_diff(h, want))
    nav_turn = turn_toward(h, want)
    nav_drive = base_drive if err <= 42 else 0
    nav_first = (nav_drive, nav_turn)
    nav_pos, nav_h = simulate(maze, x, y, h, nav_first, (want, base_drive), HORIZON)
    d = danger(nav_pos, bullets, mines, HORIZON)

    choice = nav_first
    pos = nav_pos
    urgent = d < URGENT
    if not urgent and fire_actions and nav_first not in fire_actions:
        # a shot is available: turn onto it if that move stays safe
        order = sorted(fire_actions, key=lambda a: (abs(a[1] - nav_turn), a[0] != nav_drive))
        for act in order:
            p, ph = simulate(maze, x, y, h, act, (want, base_drive), HORIZON)
            if danger(p, bullets, mines, HORIZON) >= URGENT:
                choice, pos = act, p
                break
    if urgent and time.perf_counter() - t0 < 0.014:
        # danger: search escape plans, preferring ones that keep a shot open
        best = None
        dirs = list(range(0, 360, 45))
        firsts = [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]
        conts = [None] + [(dd, 1) for dd in dirs]
        if ESCAPE_BACK:
            conts += [(dd, -1) for dd in dirs]
        for first in firsts:
            for cont in conts:
                p, ph = simulate(maze, x, y, h, first, cont, HORIZON)
                dk = danger(p, bullets, mines, HORIZON)
                prog = -math.hypot(p[-1][0] - progress_pt[0], p[-1][1] - progress_pt[1])
                if ESCAPE_STANDOFF:
                    ed = min((math.hypot(p[-1][0] - e["x"], p[-1][1] - e["y"]) for e in turn.enemies), default=9.0)
                    prog += 1.5 * min(ed, 6.0)
                bonus = 0.8 if first in fire_actions else 0.0
                if EXPOSE:
                    ex = p[-1]
                    for e in turn.enemies:
                        if math.hypot(e["x"] - ex[0], e["y"] - ex[1]) < 7.0 and \
                                maze.clear_line(ex[0], ex[1], e["x"], e["y"]):
                            bonus -= 0.45
                sc = (dk, prog + bonus + (0.05 if first == S["last"] else 0.0))
                if best is None or sc > best[0]:
                    best = (sc, first, p, ph)
        _, choice, pos, _ = best

    # where we are after this tick's move
    x1, y1 = pos[0]
    h1 = (h + choice[1] * TURN_STEP) % 360
    my_pos = pos

    fire = False
    draw = None
    say = None
    aim_enemy = goal[3]

    if can_fire:
        if item == "laser":
            path = try_laser(turn, x1, y1, h1)
            if path is not None:
                fire = True
                say = "Laser!"
                draw = [path[::3] + [path[-1]]]
        elif item == "scatter":
            hits = scatter_targets(turn, x1, y1, h1, tracks)
            if hits:
                fire = True
                say = "Scatter!"
        elif item == "mine":
            near = min((math.hypot(e["x"] - x1, e["y"] - y1) for e in turn.enemies), default=99)
            if near < MINE_DROP:
                fire = True
                say = "Mine!"
        elif choice in fire_actions and me["bullets"] < MAX_BULLETS:
            fire = True
            S["aim_h"] = None
            say = "Fire!"
            ht = fire_actions[choice]
            draw = [shot_path_of(maze, x1, y1, h1)[:max(2, ht + 1)][::3]]
        elif SUPPRESS and me["bullets"] < 3 and aim_enemy is not None:
            e = next((t for t in turn.enemies if t["id"] == aim_enemy), None)
            if e is not None and maze.clear_line(x1, y1, e["x"], e["y"]):
                if abs(angle_diff(h1, heading_to(x1, y1, e["x"], e["y"]))) <= 8:
                    fire = True
                    say = "Suppress"

    out = {"drive": choice[0], "turn": choice[1], "fire": fire}
    if say is not None and say != S["last_say"]:
        out["say"] = say
        S["last_say"] = say
    if draw:
        out["draw"] = [[[round(px, 2), round(py, 2)] for px, py in line] for line in draw]
    S["last"] = choice
    return out


def decide(turn):
    try:
        return _decide(turn)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return {"drive": 0, "turn": 0, "fire": False}


if __name__ == "__main__":
    run(decide)
