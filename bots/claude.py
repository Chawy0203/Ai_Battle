"""Ricochet Rumble bot: search-based dodging, enemy line-of-fire avoidance, bank-shot scanning."""
import math
import sys
import time

from ricochet.bot import run
from ricochet.engine import (
    BULLET_R, BULLET_SPEED, MAX_BULLETS, MINE_TRIGGER, SCATTER_LIFE, SCATTER_OFFSETS, SCATTER_SPEED,
    SUBSTEPS, TANK_R, TANK_SPEED, TURN_STEP, Bullet, bullet_substep, direction, heading_to, tank_move, turn_toward,
)

HIT = TANK_R + BULLET_R
H = 34              # dodge horizon
SHOT_T = 55         # shot planning horizon
SEG1 = 4
DEBUG = False
S = {"say": None, "dist": {}, "scan": {}, "prev": {}, "tick": -1}


def cell(x, y):
    return int(x), int(y)


def dist_from(maze, c):
    d = S["dist"].get(c)
    if d is None:
        d = maze.distances_from(*c)
        S["dist"][c] = d
    return d


def sim_path(maze, x, y, h, ticks, speed=BULLET_SPEED, life=160):
    dx, dy = direction(h)
    b = Bullet(0, -1, x, y, dx * speed, dy * speed, life)
    out = []
    for _ in range(min(ticks, life)):
        for _s in range(SUBSTEPS):
            bullet_substep(maze, b)
        out.append((b.x, b.y))
    return out


def predict(maze, bullets, ticks):
    bs = [Bullet(b["id"], b["owner"], b["x"], b["y"], b["vx"], b["vy"], b["ttl"], b["kind"], b["armed"])
          for b in bullets]
    out = []
    for _ in range(ticks):
        for _s in range(SUBSTEPS):
            for b in bs:
                bullet_substep(maze, b)
        for b in bs:
            b.ttl -= 1
        bs = [b for b in bs if b.ttl > 0]
        out.append([(b.x, b.y, b.owner, b.armed) for b in bs])
    return out


def shot_eval(turn, x, y, h, enemies, ticks=SHOT_T, speed=BULLET_SPEED, life=160, vel=None):
    """(hit_tick, victim) or None; returns 'unsafe' if it comes back at (x,y) first / soon after."""
    path = sim_path(turn.maze, x, y, h, ticks, speed, life)
    left = False
    r_hit = (HIT - 0.03) ** 2
    r_self = (HIT + 0.22) ** 2
    hit = None
    prev = 0.0
    for k, (bx, by) in enumerate(path):
        d_me = (bx - x) ** 2 + (by - y) ** 2
        if not left:
            left = d_me > (HIT + 0.03) ** 2
        elif d_me < r_self and d_me < prev:
            return "unsafe"
        prev = d_me
        if hit is None:
            for e in enemies:
                ex, ey = e["x"], e["y"]
                if (bx - ex) ** 2 + (by - ey) ** 2 < r_hit:
                    hit = (k + 1, e["id"])
                    break
                if vel is not None and k < 30:
                    vx, vy = vel.get(e["id"], (0, 0))
                    px, py = ex + vx * (k + 1), ey + vy * (k + 1)
                    if (bx - px) ** 2 + (by - py) ** 2 < r_hit:
                        hit = (k + 1.5, e["id"])
                        break
            if hit is not None and k + 1 >= hit[0] + min(12, hit[0] // 3):
                return hit
        elif k + 1 >= hit[0] + min(12, hit[0] // 3):
            return hit
    return hit


def enemy_rays(turn):
    """Potential enemy shots: list of (delay, path)."""
    rays = []
    maze = turn.maze
    for e in turn.enemies:
        has = e["item"] is not None or e["bullets"] < MAX_BULLETS
        if not has:
            continue
        near = abs(e["x"] - turn.me["x"]) + abs(e["y"] - turn.me["y"]) < 4.5
        for k in (range(-7, 8) if near else range(-3, 4)):
            delay = max(abs(k), e["cooldown"] + 1, 1) - 1
            if e["item"] == "scatter":
                offs = SCATTER_OFFSETS
                sp, life = SCATTER_SPEED, SCATTER_LIFE
            elif e["item"] in ("laser",):
                continue
            else:
                offs = (0,)
                sp, life = BULLET_SPEED, 160
            for off in offs:
                p = sim_path(maze, e["x"], e["y"], e["h"] + k * TURN_STEP + off, H, sp, life)
                rays.append((delay, p))
    return rays


def laser_beams(turn):
    """List of (delay, segments) for enemies holding a laser."""
    out = []
    w = None
    for e in turn.enemies:
        if e["item"] != "laser":
            continue
        if w is None:
            w = turn.world()
        t = w.tank(e["id"])
        for k in range(-8, 9):
            delay = max(abs(k), e["cooldown"] + 1, 1)
            t.h = (e["h"] + k * TURN_STEP) % 360
            path, _ = w.trace_laser(e["id"])
            segs = list(zip(path[:-1], path[1:]))
            cells = set()
            for (ax, ay), (bx, by) in segs:
                n = max(1, int(math.hypot(bx - ax, by - ay) / 0.15))
                for i in range(n + 1):
                    px = ax + (bx - ax) * i / n
                    py = ay + (by - ay) * i / n
                    for ox in (-0.35, 0, 0.35):
                        for oy in (-0.35, 0, 0.35):
                            cells.add((int(px + ox), int(py + oy)))
            out.append((delay, segs, cells))
        t.h = e["h"]
    return out


def seg_d2(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    if L <= 1e-12:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = ((px - ax) * dx + (py - ay) * dy) / L
    t = 0 if t < 0 else (1 if t > 1 else t)
    qx, qy = ax + dx * t, ay + dy * t
    return (px - qx) ** 2 + (py - qy) ** 2


def filter_futures(turn, futures, rays):
    """Per tick: bullets that could possibly reach me, and threat points likewise."""
    me = turn.me
    x0, y0 = me["x"], me["y"]
    you = turn.you
    fut = []
    rk = []
    for k in range(H):
        R = HIT + 0.1 + TANK_SPEED * (k + 1)
        R2 = R * R
        lst = []
        for bx, by, owner, armed in futures[k]:
            if owner == you and not armed and k < 3:
                continue
            if (bx - x0) ** 2 + (by - y0) ** 2 < R2:
                lst.append((bx, by))
        fut.append(lst)
        rl = []
        for delay, p in rays:
            j = k - delay
            if 0 <= j < len(p):
                bx, by = p[j]
                if (bx - x0) ** 2 + (by - y0) ** 2 < R2:
                    rl.append((bx, by))
        rk.append(rl)
    return fut, rk


def evaluate(turn, futures, rays, seq, beams=()):
    """Simulate my action sequence; returns (first_hit_tick or H+1, threat).
    futures/rays here are the filtered per-tick lists."""
    me = turn.me
    maze = turn.maze
    x, y, h = me["x"], me["y"], me["h"]
    m2 = (HIT + 0.07) ** 2
    t2 = (HIT + 0.04) ** 2
    mine2 = (MINE_TRIGGER + 0.1) ** 2
    blast2 = 0.78 ** 2
    threat = 0.0
    you = turn.you
    mines = turn.mines
    for k in range(H):
        d, s = seq[k]
        h = (h + s * TURN_STEP) % 360
        x, y = tank_move(maze, x, y, h, d)
        for bx, by in futures[k]:
            if (bx - x) ** 2 + (by - y) ** 2 < m2:
                return k + 1, threat
        for bx, by in rays[k]:
            if (bx - x) ** 2 + (by - y) ** 2 < t2:
                threat += 1.0 / (1 + 0.15 * k)
        for m in mines:
            dd = (m["x"] - x) ** 2 + (m["y"] - y) ** 2
            if m["arm"] <= k + 1 and dd < mine2:
                return k + 1, threat
            if m["owner"] != you and dd < blast2:
                threat += 0.5
        if beams:
            c = (int(x), int(y))
            lr = (TANK_R + 0.08) ** 2
            for delay, segs, cells in beams:
                if delay <= k + 1 and c in cells:
                    for a, b in segs:
                        if seg_d2(x, y, a, b) < lr:
                            return k + 1, threat
    return H + 1, threat


def make_seq(a1, a2, n=SEG1):
    return [a1] * n + [a2] * (H - n)


ACTS = [(d, s) for d in (1, 0, -1) for s in (0, -1, 1)]
PLANS2 = [(a, n) for n in (3, 9) for a in ACTS] + [(a, 0) for a in ACTS]


def waypoint(turn, goal):
    me = turn.me
    here = cell(me["x"], me["y"])
    target = cell(*goal)
    if here == target:
        return goal
    dist = dist_from(turn.maze, target)
    nxt = min(turn.maze.neighbors(*here), key=lambda c: dist.get(c, 999), default=here)
    return nxt[0] + 0.5, nxt[1] + 0.5


def go_toward(turn, goal):
    me = turn.me
    tx, ty = waypoint(turn, goal)
    want = heading_to(me["x"], me["y"], tx, ty)
    steer = turn_toward(me["h"], want)
    off = abs((want - me["h"] + 180) % 360 - 180)
    if off <= 30:
        drive = 1
    elif off >= 150:
        drive = -1
        steer = turn_toward(me["h"], (want + 180) % 360)
    else:
        drive = 0
    return drive, steer


def plan_laser(turn, steers=(0, -1, 1)):
    world = turn.world()
    me = world.tank(turn.you)
    for steer in steers:
        me.h = (turn.me["h"] + steer * TURN_STEP) % 360
        path, victims = world.trace_laser(turn.you)
        if turn.you not in victims and any(v != turn.you for v in victims):
            return steer, path
    return None


T0 = [0.0]


def decide(turn):
    T0[0] = time.perf_counter()
    me = turn.me
    maze = turn.maze
    enemies = turn.enemies
    if not enemies:
        return {"drive": 0, "turn": 0, "fire": False}
    say = None
    draw = None
    # enemy velocity estimates
    vel = {}
    for e in enemies:
        p = S["prev"].get(e["id"])
        if p is not None and S["tick"] == turn.tick - 1:
            vel[e["id"]] = (e["x"] - p[0], e["y"] - p[1])
    S["prev"] = {e["id"]: (e["x"], e["y"]) for e in enemies}
    S["tick"] = turn.tick

    myc = cell(me["x"], me["y"])
    mydist = dist_from(maze, myc)
    enemy = min(enemies, key=lambda e: mydist.get(cell(e["x"], e["y"]), 99) + 0.01 * math.hypot(e["x"] - me["x"], e["y"] - me["y"]))

    drive, steer, fire = 0, 0, False
    item = me["item"]
    can_fire = me["cooldown"] == 0

    # ---- scan headings for bank shots (rotating subset + local window) ----
    scan = S["scan"]
    if item is None or item == "mine":
        hs = set()
        base = (turn.tick % 4) * 15
        for i in range(base, base + 60, 4):
            hs.add((i % 60) * 6)
        for k in range(-4, 5):
            hs.add((me["h"] + k * 6) % 360)
        for h in hs:
            r = shot_eval(turn, me["x"], me["y"], h, enemies, vel=vel)
            scan[h] = (turn.tick, r)
    best_aim = None
    for h, (t, r) in scan.items():
        if turn.tick - t > 6 or r is None or r == "unsafe":
            continue
        rot = abs((h - me["h"] + 180) % 360 - 180) // 6
        score = rot * 1.0 + r[0] * 0.5
        if S.get("aim") is not None and abs((h - S["aim"] + 180) % 360 - 180) <= 6:
            score -= 4
        if best_aim is None or score < best_aim[0]:
            best_aim = (score, h, r)
    S["aim"] = best_aim[1] if best_aim else None

    # ---- firing ----
    if can_fire and item == "laser":
        lz = plan_laser(turn)
        if lz:
            steer, fire = lz[0], True
            say, draw = "Laser!", [lz[1]]
    elif can_fire and item == "mine":
        fire = True
        say = "Mine"
    elif can_fire and item == "scatter":
        bestsc = None
        for st in (0, -1, 1):
            h = (me["h"] + st * 6) % 360
            hits = 0
            bad = False
            for off in SCATTER_OFFSETS:
                r = shot_eval(turn, me["x"], me["y"], h + off, enemies, ticks=SCATTER_LIFE,
                              speed=SCATTER_SPEED, life=SCATTER_LIFE)
                if r == "unsafe":
                    bad = True
                    break
                if r:
                    hits += 1
            if not bad and hits >= 2 and (bestsc is None or hits > bestsc[0]):
                bestsc = (hits, st)
        if bestsc:
            steer, fire = bestsc[1], True
            say = "Scatter!"
    elif can_fire and me["bullets"] < MAX_BULLETS:
        bestf = None
        for st in (0, -1, 1):
            h = (me["h"] + st * 6) % 360
            r = shot_eval(turn, me["x"], me["y"], h, enemies, vel=vel)
            if r and r != "unsafe":
                if bestf is None or r[0] < bestf[0]:
                    bestf = (r[0], st, h)
        if bestf and True:
            steer, fire = bestf[1], True
            say = "Fire %.1fs" % (bestf[0] / 20)
            p = sim_path(maze, me["x"], me["y"], bestf[2], int(bestf[0]))
            draw = [p[::3] + p[-1:]]

    # ---- movement ----
    if not fire:
        goal = (enemy["x"], enemy["y"])
        if item is None and turn.items:
            ed = dist_from(maze, cell(enemy["x"], enemy["y"]))
            near = [i for i in turn.items if i["kind"] != "mine" and
                    mydist.get(cell(i["x"], i["y"]), 99) <= min(7, ed.get(cell(i["x"], i["y"]), 99) + 1)]
            if near:
                it = min(near, key=lambda i: mydist.get(cell(i["x"], i["y"]), 99))
                goal = (it["x"], it["y"])
                say = "Get " + it["kind"]
        if item == "laser":
            # rotate toward enemy when roughly in reach
            want = heading_to(me["x"], me["y"], enemy["x"], enemy["y"])
            lscan = S.setdefault("lscan", {})
            w = turn.world()
            mt = w.tank(turn.you)
            off = turn.tick % 5
            for i in range(off, 60, 5):
                hh = i * 6
                mt.h = hh
                _, vic = w.trace_laser(turn.you)
                lscan[hh] = (turn.tick, turn.you not in vic and any(v != turn.you for v in vic))
            mt.h = me["h"]
            bestl = None
            for hh, (tk, ok) in lscan.items():
                if ok and turn.tick - tk <= 5:
                    rot = abs((hh - me["h"] + 180) % 360 - 180)
                    if bestl is None or rot < bestl[0]:
                        bestl = (rot, hh)
            if bestl is not None:
                steer, drive = turn_toward(me["h"], bestl[1]), 0
                say = "Laser aim"
            elif maze.clear_line(me["x"], me["y"], enemy["x"], enemy["y"]):
                steer, drive = turn_toward(me["h"], want), 0
            else:
                drive, steer = go_toward(turn, goal)
        elif best_aim is not None and goal == (enemy["x"], enemy["y"]) and best_aim[1] != me["h"]:
            steer = turn_toward(me["h"], best_aim[1])
            drive = 0
            say = say or "Aiming"
        else:
            edist = mydist.get(cell(enemy["x"], enemy["y"]), 99)
            sees = maze.clear_line(me["x"], me["y"], enemy["x"], enemy["y"])
            if sees and goal == (enemy["x"], enemy["y"]) and math.hypot(enemy["x"] - me["x"], enemy["y"] - me["y"]) < 5:
                want = heading_to(me["x"], me["y"], enemy["x"], enemy["y"])
                steer, drive = turn_toward(me["h"], want), 0
            elif edist <= 1 and goal == (enemy["x"], enemy["y"]):
                want = heading_to(me["x"], me["y"], enemy["x"], enemy["y"])
                steer, drive = turn_toward(me["h"], want), 0
            else:
                drive, steer = go_toward(turn, goal)
        say = say or "Hunting"

    # ---- safety search ----
    futures = predict(maze, turn.bullets, H)
    rays = enemy_rays(turn)
    beams = laser_beams(turn)
    futures, rays = filter_futures(turn, futures, rays)
    intended = (drive, steer)
    t0, th0 = evaluate(turn, futures, rays, make_seq(intended, intended), beams)
    if t0 <= H or th0 > 0.3:
        best = None
        deadline = max(T0[0] + 0.012, time.perf_counter() + 0.002)
        stop = False
        for n in (0, 4, 10):
            if stop:
                break
            for a1 in ACTS:
                if n and time.perf_counter() > deadline:
                    stop = True
                    break
                for a2 in ACTS:
                    if n == 0 and a2 != a1:
                        continue
                    if n == 10 and a2[1] != 0:
                        continue
                    t, th = evaluate(turn, futures, rays, make_seq(a1, a2, n), beams)
                    score = (t * 20 - 1000 if t <= H else 0) - th * 8 + (1.0 if a1 == intended else 0) + (0.3 if a1[0] == 1 else 0)
                    if best is None or score > best[0]:
                        best = (score, a1, t)
        own = (t0 * 20 - 1000 if t0 <= H else 0) - th0 * 8 + 1.0
        if DEBUG:
            print(turn.tick, "pos", round(me["x"], 2), round(me["y"], 2), me["h"], "int", intended, t0, round(th0, 2), "best", best, file=sys.stderr)
        if best[0] > own:
            a1 = best[1]
            if a1 != intended:
                fire = fire and a1[1] == steer and item != "mine"
                drive, steer = a1
                say = "Dodge" if t0 <= H else "Evade"

    out = {"drive": drive, "turn": steer, "fire": fire}
    if say != S["say"]:
        out["say"] = say
        S["say"] = say
    if draw and fire:
        out["draw"] = [[[round(x, 2), round(y, 2)] for x, y in line[:32]] for line in draw]
    return out


if __name__ == "__main__":
    run(decide)
