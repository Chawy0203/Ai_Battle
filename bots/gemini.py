"""Ricochet Rumble bot - Gemini final submission (v10).

Strategy overview:
- Tick-0 maze precomputation: all-pairs BFS distances & next-hop table, cell
  degrees, dead-end branch depths, and pre-padded wall rectangles for fast physics.
- 34-tick substep-exact bullet prediction + per-cell future bullet density map,
  mine hazard tracking, and predictive enemy-laser sweep defense (tracking enemy
  turn rate 1..5 ticks ahead with a smooth distance gradient).
- Diverse 4-stage beam-search dodger (with an emergency fine-grained 2-tick-start
  fallback when trapped) using exact hit radius (0.282) + comfort clearance (0.35),
  junction escape guidance, and fire-while-dodging.
- Predictive multi-bounce offense: velocity-leading 6-deg bank-shot scanner with
  turn-time-compensated pre-aiming, mathematically undodgeable Laser sniping
  (within 0.175 of current enemy pos), close-range Scatter hold-for-kill discipline,
  smart choke-point Mine deployment, and strict exact-arming self-hit verification.
- Mode-aware positioning: game-theoretic central-junction survival control in
  3/4-player FFA (avoiding 3-way brawls while contesting power-ups), switching to
  1v1 combat spacing with reverse-kiting and late-game anti-draw pressure.
"""
from __future__ import annotations

import math

from ricochet.bot import run
from ricochet.engine import (
    BULLET_R,
    BULLET_SPEED,
    DIRS,
    LASER_BOUNCES,
    LASER_LENGTH,
    LASER_STEP,
    MAX_BULLETS,
    MINE_BLAST,
    MINE_TRIGGER,
    SCATTER_LIFE,
    SCATTER_OFFSETS,
    SCATTER_SPEED,
    SUBSTEPS,
    TANK_BACK_SPEED,
    TANK_R,
    TANK_SPEED,
    TURN_STEP,
    heading_to,
    turn_toward,
)

HIT_R = TANK_R + BULLET_R            # 0.28
EXACT_HIT_R2 = (HIT_R + 0.002) ** 2  # 0.282^2 (exact lethal threshold)
COMFORT_R2 = (HIT_R + 0.07) ** 2     # 0.35^2 (comfortable gap)
SAFE_R2 = (HIT_R + 0.14) ** 2        # 0.42^2 (wide clearance)
ARM_R2 = (HIT_R + 0.005) ** 2        # 0.081225 (exact engine arming radius)
TANK_R2 = TANK_R * TANK_R            # 0.0576
LASER_SURE_R2 = (TANK_R - TANK_SPEED - 0.005) ** 2  # 0.175^2 (mathematically undodgeable!)
TANK_COLLIDE2 = (2.0 * TANK_R) ** 2  # 0.2304

DODGE_TICKS = 34
SHOT_TICKS = 54
PRED_TICKS = 72
SELF_CHECK_TICKS = 68

_STATE = {
    "init": False,
    "w": 0,
    "h": 0,
    "near_b": None,
    "near_l": None,
    "near_raw": None,
    "dist": None,
    "nxt": None,
    "deg": None,
    "dead_depth": None,
    "prev_tanks": {},
    "vel": {},
    "last_say": None,
    "last_fire_h": None,
    "last_fire_tick": -99,
}


def _init_maze(maze):
    w, h = maze.w, maze.h
    n = w * h

    near_b = []
    near_l = []
    near_raw = maze.near
    bp = BULLET_R
    lp = 0.01
    for rects in near_raw:
        near_b.append(tuple((r[0] - bp, r[1] - bp, r[2] + bp, r[3] + bp) for r in rects))
        near_l.append(tuple((r[0] - lp, r[1] - lp, r[2] + lp, r[3] + lp) for r in rects))

    adj = [[] for _ in range(n)]
    deg = [0] * n
    for j in range(h):
        for i in range(w):
            u = j * w + i
            nb = []
            for ni, nj in maze.neighbors(i, j):
                nb.append(nj * w + ni)
            adj[u] = tuple(nb)
            deg[u] = len(nb)

    dist = [None] * n
    nxt = [None] * n
    for s in range(n):
        d = [-1] * n
        first = [-1] * n
        d[s] = 0
        first[s] = s
        q = [s]
        qi = 0
        while qi < len(q):
            u = q[qi]
            qi += 1
            du = d[u] + 1
            fu = first[u]
            for v in adj[u]:
                if d[v] == -1:
                    d[v] = du
                    first[v] = v if u == s else fu
                    q.append(v)
        dist[s] = d
        nxt[s] = first

    rem_deg = list(deg)
    dead_depth = [0] * n
    peel_q = [u for u in range(n) if rem_deg[u] <= 1]
    layer = 1
    while peel_q:
        next_q = []
        for u in peel_q:
            if dead_depth[u] == 0:
                dead_depth[u] = layer
                for v in adj[u]:
                    rem_deg[v] -= 1
                    if rem_deg[v] == 1 and dead_depth[v] == 0:
                        next_q.append(v)
        peel_q = next_q
        layer += 1

    _STATE["init"] = True
    _STATE["w"] = w
    _STATE["h"] = h
    _STATE["near_b"] = near_b
    _STATE["near_l"] = near_l
    _STATE["near_raw"] = near_raw
    _STATE["dist"] = dist
    _STATE["nxt"] = nxt
    _STATE["deg"] = deg
    _STATE["dead_depth"] = dead_depth


def _cell_idx(x: float, y: float, w: int, h: int) -> int:
    i = int(x)
    j = int(y)
    if i < 0:
        i = 0
    elif i >= w:
        i = w - 1
    if j < 0:
        j = 0
    elif j >= h:
        j = h - 1
    return j * w + i


def _circle_hits_fast(x: float, y: float, r2: float, w: int, h: int, near_raw) -> bool:
    i = int(x)
    j = int(y)
    if i < 0:
        i = 0
    elif i >= w:
        i = w - 1
    if j < 0:
        j = 0
    elif j >= h:
        j = h - 1
    for x0, y0, x1, y1 in near_raw[j * w + i]:
        cx = x0 if x < x0 else (x1 if x > x1 else x)
        cy = y0 if y < y0 else (y1 if y > y1 else y)
        dx = x - cx
        dy = y - cy
        if dx * dx + dy * dy < r2:
            return True
    return False


def _tank_move_fast(x: float, y: float, h_deg: int, drive: int, w: int, h: int, near_raw):
    if drive == 0:
        return x, y
    dx, dy = DIRS[(h_deg % 360) // 6]
    s = TANK_SPEED if drive > 0 else -TANK_BACK_SPEED
    nx = x + dx * s
    ny = y + dy * s
    if not _circle_hits_fast(nx, ny, TANK_R2, w, h, near_raw):
        return nx, ny
    if not _circle_hits_fast(nx, y, TANK_R2, w, h, near_raw):
        return nx, y
    if not _circle_hits_fast(x, ny, TANK_R2, w, h, near_raw):
        return x, ny
    return x, y


def _clear_tank_line(x0: float, y0: float, x1: float, y1: float, w: int, h: int, near_raw) -> bool:
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy)
    n = max(1, int(dist / 0.12))
    r2 = (TANK_R + 0.03) ** 2
    for k in range(1, n + 1):
        f = k / n
        if _circle_hits_fast(x0 + dx * f, y0 + dy * f, r2, w, h, near_raw):
            return False
    return True


def _update_enemy_tracking(turn):
    prev = _STATE["prev_tanks"]
    vel = _STATE["vel"]
    tick = turn.tick
    for t in turn.tanks:
        tid = t["id"]
        if not t["alive"]:
            prev.pop(tid, None)
            vel.pop(tid, None)
            continue
        x, y, h = t["x"], t["y"], t["h"]
        p = prev.get(tid)
        if p is not None and tick - p[3] == 1:
            px, py, ph, _ = p
            vx = x - px
            vy = y - py
            dh = ((h - ph + 180) % 360) - 180
            turn_est = 1 if dh > 0 else (-1 if dh < 0 else 0)
            dx, dy = DIRS[(h % 360) // 6]
            proj = vx * dx + vy * dy
            if proj > 0.02:
                drive_est = 1
            elif proj < -0.015:
                drive_est = -1
            else:
                drive_est = 0
            vel[tid] = (drive_est, turn_est, vx, vy)
        else:
            vel[tid] = (0, 0, 0.0, 0.0)
        prev[tid] = (x, y, h, tick)


def _predict_enemies(turn, ticks: int):
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    vel = _STATE["vel"]
    preds = {}
    for e in turn.enemies:
        eid = e["id"]
        ex, ey, eh = e["x"], e["y"], e["h"]
        drive_est, turn_est, _, _ = vel.get(eid, (0, 0, 0.0, 0.0))
        pts = []
        for k in range(ticks):
            if k < 6 and turn_est != 0:
                eh = (eh + turn_est * TURN_STEP) % 360
            if drive_est != 0 and k < 24:
                ex, ey = _tank_move_fast(ex, ey, eh, drive_est, w, h, near_raw)
            pts.append((ex, ey))
        preds[eid] = pts
    return preds


def _predict_local_bullets(turn, ticks: int):
    me = turn.me
    mx, my = me["x"], me["y"]
    me_id = turn.you
    w, h = _STATE["w"], _STATE["h"]
    near_b = _STATE["near_b"]

    reach = ticks * TANK_SPEED + HIT_R + 0.40
    reach2 = reach * reach

    bs = []
    for b in turn.bullets:
        bs.append([b["x"], b["y"], b["vx"], b["vy"], b["ttl"], b["owner"], b["armed"], False])

    out = [[] for _ in range(ticks)]
    cell_danger = [0] * (w * h)
    if not bs:
        return out, cell_danger

    for k in range(ticks):
        slot = out[k]
        sample_danger = (k < 22 and (k & 1) == 0)
        for _s in range(SUBSTEPS):
            for b in bs:
                bx, by, vx, vy = b[0], b[1], b[2], b[3]
                nx = bx + vx / 3.0
                ci = int(nx)
                cj = int(by)
                if ci < 0:
                    ci = 0
                elif ci >= w:
                    ci = w - 1
                if cj < 0:
                    cj = 0
                elif cj >= h:
                    cj = h - 1
                hit_x = False
                for x0, y0, x1, y1 in near_b[cj * w + ci]:
                    if x0 < nx < x1 and y0 < by < y1:
                        hit_x = True
                        break
                if hit_x:
                    vx = -vx
                    b[2] = vx
                    b[7] = True
                else:
                    bx = nx
                    b[0] = bx

                ny = by + vy / 3.0
                ci = int(bx)
                cj = int(ny)
                if ci < 0:
                    ci = 0
                elif ci >= w:
                    ci = w - 1
                if cj < 0:
                    cj = 0
                elif cj >= h:
                    cj = h - 1
                hit_y = False
                for x0, y0, x1, y1 in near_b[cj * w + ci]:
                    if x0 < bx < x1 and y0 < ny < y1:
                        hit_y = True
                        break
                if hit_y:
                    vy = -vy
                    b[3] = vy
                    b[7] = True
                else:
                    by = ny
                    b[1] = by

                armed = b[6]
                if not armed and b[5] == me_id:
                    if b[7] or k >= 2 or (bx - mx) ** 2 + (by - my) ** 2 > ARM_R2:
                        armed = True
                        b[6] = True

                dx = bx - mx
                dy = by - my
                if dx * dx + dy * dy <= reach2:
                    if b[5] != me_id or armed:
                        slot.append((bx, by))

            if sample_danger and _s == 2:
                for b in bs:
                    if b[5] != me_id or b[6]:
                        bi = int(b[0])
                        bj = int(b[1])
                        if 0 <= bi < w and 0 <= bj < h:
                            cell_danger[bj * w + bi] += 1

        alive_bs = []
        for b in bs:
            b[4] -= 1
            if b[4] > 0:
                alive_bs.append(b)
        bs = alive_bs
        if not bs:
            break

    return out, cell_danger


def _trace_laser_fast(x0: float, y0: float, h_deg: int, tanks_info, shooter_id: int, hit_r2: float = TANK_R2):
    w, h = _STATE["w"], _STATE["h"]
    near_l = _STATE["near_l"]
    dx, dy = DIRS[(h_deg % 360) // 6]
    x, y = x0, y0
    path = [(x, y)]
    victims = []
    armed = False
    bounces = 0
    travelled = 0.0
    step = LASER_STEP

    while travelled < LASER_LENGTH:
        bounced = False
        nx = x + dx * step
        ci = int(nx)
        cj = int(y)
        if ci < 0:
            ci = 0
        elif ci >= w:
            ci = w - 1
        if cj < 0:
            cj = 0
        elif cj >= h:
            cj = h - 1
        hit_x = False
        for rx0, ry0, rx1, ry1 in near_l[cj * w + ci]:
            if rx0 < nx < rx1 and ry0 < y < ry1:
                hit_x = True
                break
        if hit_x:
            dx = -dx
            bounced = True
        else:
            x = nx

        ny = y + dy * step
        ci = int(x)
        cj = int(ny)
        if ci < 0:
            ci = 0
        elif ci >= w:
            ci = w - 1
        if cj < 0:
            cj = 0
        elif cj >= h:
            cj = h - 1
        hit_y = False
        for rx0, ry0, rx1, ry1 in near_l[cj * w + ci]:
            if rx0 < x < rx1 and ry0 < ny < ry1:
                hit_y = True
                break
        if hit_y:
            dy = -dy
            bounced = True
        else:
            y = ny

        travelled += step
        if bounced:
            bounces += 1
            path.append((x, y))
            if bounces > LASER_BOUNCES:
                break
        if not armed and (x - x0) ** 2 + (y - y0) ** 2 > TANK_R2:
            armed = True
        for tid, tx, ty in tanks_info:
            if tid == shooter_id:
                if armed and (x - tx) ** 2 + (y - ty) ** 2 < TANK_R2:
                    if tid not in victims:
                        victims.append(tid)
            else:
                if (x - tx) ** 2 + (y - ty) ** 2 < hit_r2:
                    if tid not in victims:
                        victims.append(tid)
    path.append((x, y))
    return path, victims


def _enemy_laser_danger_segments(turn):
    """Predict enemy laser beams including turning sweeps 1..5 ticks ahead.

    Returns (hard_segs, sweep_segs):
      hard_segs: [(x0, y0, x1, y1)] — lethal on tick 1..2 (cooldown <= 1, +-6 deg)
      sweep_segs: [(x0, y0, x1, y1, arrival_k)] — predicted sweep beams at tick `arrival_k`
    """
    hard_segs = []
    sweep_segs = []
    vel = _STATE["vel"]
    mx, my = turn.me["x"], turn.me["y"]

    for e in turn.enemies:
        if e["item"] != "laser":
            continue
        cd = e["cooldown"]
        if cd > 5:
            continue
        _, turn_est, _, _ = vel.get(e["id"], (0, 0, 0.0, 0.0))

        # Immediate lethal beams (+-6 deg when cooldown <= 1)
        if cd <= 1:
            for off in (0, -6, 6):
                eh = (e["h"] + off) % 360
                path, _ = _trace_laser_fast(e["x"], e["y"], eh, (), e["id"])
                for idx in range(len(path) - 1):
                    x1, y1 = path[idx]
                    x2, y2 = path[idx + 1]
                    if _point_seg_dist2(mx, my, x1, y1, x2, y2) < 2.25:
                        hard_segs.append((x1, y1, x2, y2))

        # Predicted sweep beams 2..5 ticks ahead (gives 4-5 ticks to step out of the 0.48-wide beam!)
        if turn_est != 0:
            # Enemy is actively turning: trace their sweep direction 2..5 ticks ahead!
            for t_step in (2, 3, 4, 5):
                eh = (e["h"] + turn_est * TURN_STEP * t_step) % 360
                path, _ = _trace_laser_fast(e["x"], e["y"], eh, (), e["id"])
                arr = max(t_step, cd)
                for idx in range(len(path) - 1):
                    x1, y1 = path[idx]
                    x2, y2 = path[idx + 1]
                    if _point_seg_dist2(mx, my, x1, y1, x2, y2) < 2.25:
                        sweep_segs.append((x1, y1, x2, y2, arr))
        else:
            # Enemy not turning right now: guard +-12, +-18 deg
            for off, t_step in ((-12, 2), (12, 2), (-18, 3), (18, 3)):
                eh = (e["h"] + off) % 360
                path, _ = _trace_laser_fast(e["x"], e["y"], eh, (), e["id"])
                arr = max(t_step, cd)
                for idx in range(len(path) - 1):
                    x1, y1 = path[idx]
                    x2, y2 = path[idx + 1]
                    if _point_seg_dist2(mx, my, x1, y1, x2, y2) < 2.25:
                        sweep_segs.append((x1, y1, x2, y2, arr))

    return hard_segs, sweep_segs


def _point_seg_dist2(px: float, py: float, x0: float, y0: float, x1: float, y1: float) -> float:
    dx = x1 - x0
    dy = y1 - y0
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return (px - x0) ** 2 + (py - y0) ** 2
    t = ((px - x0) * dx + (py - y0) * dy) / l2
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    cx = x0 + t * dx
    cy = y0 + t * dy
    return (px - cx) ** 2 + (py - cy) ** 2


def _sim_segment(x, y, hd, drive, steer, start_k, dur, local_bullets, mines, hard_lasers, sweep_lasers, other_tanks):
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    m_trig2 = (MINE_TRIGGER + 0.04) ** 2
    m_blast2 = (MINE_BLAST + 0.05) ** 2
    l_hit2 = (TANK_R + 0.05) ** 2

    min_d2 = 4.0
    end_k = start_k + dur
    for k in range(start_k, end_k):
        if steer != 0:
            hd = (hd + steer * TURN_STEP) % 360
        if drive != 0:
            nx, ny = _tank_move_fast(x, y, hd, drive, w, h, near_raw)
            if k < 4 and other_tanks:
                blocked = False
                for ox, oy in other_tanks:
                    if (nx - ox) ** 2 + (ny - oy) ** 2 < TANK_COLLIDE2:
                        blocked = True
                        break
                if not blocked:
                    x, y = nx, ny
            else:
                x, y = nx, ny

        for bx, by in local_bullets[k]:
            dd = (bx - x) ** 2 + (by - y) ** 2
            if dd < min_d2:
                min_d2 = dd
            if dd < EXACT_HIT_R2:
                return k + 1, min_d2, x, y, hd

        for mx, my, arm, ttl in mines:
            if ttl > k + 1 and arm <= k + 1:
                dd = (mx - x) ** 2 + (my - y) ** 2
                if dd < m_trig2:
                    return k + 1, min(min_d2, dd), x, y, hd
                if dd < m_blast2:
                    min_d2 = min(min_d2, dd * 0.5)

        if k < 2 and hard_lasers:
            for x1, y1, x2, y2 in hard_lasers:
                ld2 = _point_seg_dist2(x, y, x1, y1, x2, y2)
                if ld2 < min_d2:
                    min_d2 = ld2
                if ld2 < l_hit2:
                    return k + 1, min_d2, x, y, hd

        if k < 6 and sweep_lasers:
            for x1, y1, x2, y2, arr in sweep_lasers:
                if arr - 1 <= k + 1 <= arr + 1:
                    ld2 = _point_seg_dist2(x, y, x1, y1, x2, y2)
                    if ld2 < l_hit2:
                        # Real distance gradient! Pulls tank smoothly OUT of sweeping laser!
                        if arr <= 2:
                            return k + 1, min(min_d2, ld2), x, y, hd
                        min_d2 = min(min_d2, ld2)

    return None, min_d2, x, y, hd


def _select_diverse_beam(candidates, limit: int):
    candidates.sort(key=lambda item: item[0], reverse=True)
    picked = []
    seen = set()
    leftover = []
    for item in candidates:
        key = (item[4], item[5])
        if key not in seen:
            seen.add(key)
            picked.append(item)
            if len(picked) >= limit:
                return picked
        else:
            leftover.append(item)
    for item in leftover:
        if len(picked) >= limit:
            break
        picked.append(item)
    return picked


def _beam_dodge(me, pref_drive, pref_steer, pref_fire, local_bullets, cell_danger, mines, hard_lasers, sweep_lasers, other_tanks):
    x0, y0, h0 = me["x"], me["y"], me["h"]
    w, h = _STATE["w"], _STATE["h"]
    dead_depth = _STATE["dead_depth"]
    deg = _STATE["deg"]

    best = None

    def _consider(surv, md2, ex, ey, fd, fs):
        nonlocal best
        end_c = _cell_idx(ex, ey, w, h)
        pen = -0.055 if dead_depth[end_c] > 0 else 0.0
        if deg[end_c] >= 3:
            pen += 0.015
        pen -= min(cell_danger[end_c], 6) * 0.008
        comfort = 1 if md2 >= COMFORT_R2 else 0
        clear = min(md2, 0.25) + pen
        match_fire = 1 if (pref_fire and fs == pref_steer and fd == pref_drive) else 0
        match_nav = 1 if (fs == pref_steer and fd == pref_drive) else 0
        sc = (surv, comfort, round(clear, 3), match_fire, match_nav, fd != 0)
        if best is None or sc > best[0]:
            best = (sc, fd, fs, surv, md2)

    for d in (1, -1, 0):
        for s in (0, -1, 1):
            dt, md2, ex, ey, _ = _sim_segment(
                x0, y0, h0, d, s, 0, DODGE_TICKS,
                local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
            )
            surv = DODGE_TICKS + 1 if dt is None else dt
            _consider(surv, md2, ex, ey, d, s)

    if best[3] > DODGE_TICKS and best[4] >= SAFE_R2:
        return best[1], best[2], best[3], best[4]

    beam = []
    for d in (1, -1, 0):
        for s in (0, -1, 1):
            dt, md2, ex, ey, eh = _sim_segment(
                x0, y0, h0, d, s, 0, 4,
                local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
            )
            if dt is not None:
                _consider(dt, md2, ex, ey, d, s)
            else:
                beam.append((md2, ex, ey, eh, d, s))
    beam = _select_diverse_beam(beam, 9)

    s2_acts = ((1, 0), (-1, 0), (1, -1), (1, 1), (-1, -1), (-1, 1), (0, -1), (0, 1))
    beam2 = []
    for md2_prev, sx, sy, sh, fd, fs in beam:
        for d, s in s2_acts:
            dt, md2, ex, ey, eh = _sim_segment(
                sx, sy, sh, d, s, 4, 6,
                local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
            )
            m = md2 if md2 < md2_prev else md2_prev
            if dt is not None:
                _consider(dt, m, ex, ey, fd, fs)
            else:
                beam2.append((m, ex, ey, eh, fd, fs))
    beam2 = _select_diverse_beam(beam2, 8)

    s3_acts = ((1, 0), (-1, 0), (1, -1), (1, 1), (-1, -1), (-1, 1))
    beam3 = []
    for md2_prev, sx, sy, sh, fd, fs in beam2:
        for d, s in s3_acts:
            dt, md2, ex, ey, eh = _sim_segment(
                sx, sy, sh, d, s, 10, 8,
                local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
            )
            m = md2 if md2 < md2_prev else md2_prev
            if dt is not None:
                _consider(dt, m, ex, ey, fd, fs)
            else:
                beam3.append((m, ex, ey, eh, fd, fs))
    beam3 = _select_diverse_beam(beam3, 7)

    s4_acts = ((1, 0), (-1, 0), (0, 0), (1, -1), (1, 1))
    for md2_prev, sx, sy, sh, fd, fs in beam3:
        for d, s in s4_acts:
            dt, md2, ex, ey, _ = _sim_segment(
                sx, sy, sh, d, s, 18, DODGE_TICKS - 18,
                local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
            )
            m = md2 if md2 < md2_prev else md2_prev
            surv = DODGE_TICKS + 1 if dt is None else dt
            _consider(surv, m, ex, ey, fd, fs)

    # Emergency fine-grained fallback: ONLY if standard beam failed to survive all DODGE_TICKS!
    if best[3] <= DODGE_TICKS:
        eb = []
        for d in (1, -1, 0):
            for s in (0, -1, 1):
                dt, md2, ex, ey, eh = _sim_segment(
                    x0, y0, h0, d, s, 0, 2,
                    local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
                )
                if dt is not None:
                    _consider(dt, md2, ex, ey, d, s)
                else:
                    eb.append((md2, ex, ey, eh, d, s))
        eb = _select_diverse_beam(eb, 9)
        for st_k, dur, acts, keep in (
            (2, 4, s2_acts, 8),
            (6, 6, s3_acts, 7),
            (12, 10, s3_acts, 6),
        ):
            nxt_eb = []
            for md2_prev, sx, sy, sh, fd, fs in eb:
                for d, s in acts:
                    dt, md2, ex, ey, eh = _sim_segment(
                        sx, sy, sh, d, s, st_k, dur,
                        local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
                    )
                    m = md2 if md2 < md2_prev else md2_prev
                    if dt is not None:
                        _consider(dt, m, ex, ey, fd, fs)
                    else:
                        nxt_eb.append((m, ex, ey, eh, fd, fs))
            eb = _select_diverse_beam(nxt_eb, keep)
            if not eb:
                break
        for md2_prev, sx, sy, sh, fd, fs in eb:
            for d, s in s4_acts:
                dt, md2, ex, ey, _ = _sim_segment(
                    sx, sy, sh, d, s, 22, DODGE_TICKS - 22,
                    local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
                )
                m = md2 if md2 < md2_prev else md2_prev
                surv = DODGE_TICKS + 1 if dt is None else dt
                _consider(surv, m, ex, ey, fd, fs)

    return best[1], best[2], best[3], best[4]


def _trace_shot_fast(x0: float, y0: float, h_deg: int, ticks: int, speed: float,
                     enemy_preds, enemy_curr, self_pos, self_check_ticks: int,
                     allow_followup: bool = False, time_offset: int = 0):
    """Trace projectile, supporting `time_offset` for turn-time-compensated pre-aiming."""
    w, h = _STATE["w"], _STATE["h"]
    near_b = _STATE["near_b"]
    dx, dy = DIRS[(h_deg % 360) // 6]
    vx = dx * speed
    vy = dy * speed
    bx, by = x0, y0

    armed = False
    bounces = 0
    hit_r2 = (HIT_R - 0.03) ** 2
    hit_curr_r2 = (HIT_R - 0.04) ** 2
    follow_r2 = (HIT_R + 0.06) ** 2
    self_near2 = (HIT_R + 0.16) ** 2
    self_far2 = (HIT_R + 0.09) ** 2
    sx0, sy0 = self_pos

    best_hit = None
    best_eid = -1
    best_bounces = 0
    best_qual = 0
    path = [(x0, y0)]

    max_k = max(ticks, self_check_ticks)
    max_pred_idx = PRED_TICKS - 1
    for k in range(max_k):
        pk = k + time_offset
        if pk > max_pred_idx:
            pk = max_pred_idx
        for _s in range(SUBSTEPS):
            nx = bx + vx / 3.0
            ci = int(nx)
            cj = int(by)
            if ci < 0:
                ci = 0
            elif ci >= w:
                ci = w - 1
            if cj < 0:
                cj = 0
            elif cj >= h:
                cj = h - 1
            hit_x = False
            for rx0, ry0, rx1, ry1 in near_b[cj * w + ci]:
                if rx0 < nx < rx1 and ry0 < by < ry1:
                    hit_x = True
                    break
            if hit_x:
                vx = -vx
                bounces += 1
            else:
                bx = nx

            ny = by + vy / 3.0
            ci = int(bx)
            cj = int(ny)
            if ci < 0:
                ci = 0
            elif ci >= w:
                ci = w - 1
            if cj < 0:
                cj = 0
            elif cj >= h:
                cj = h - 1
            hit_y = False
            for rx0, ry0, rx1, ry1 in near_b[cj * w + ci]:
                if rx0 < bx < rx1 and ry0 < ny < ry1:
                    hit_y = True
                    break
            if hit_y:
                vy = -vy
                bounces += 1
            else:
                by = ny

            dx_s = bx - sx0
            dy_s = by - sy0
            d_self = dx_s * dx_s + dy_s * dy_s
            if not armed:
                if d_self > ARM_R2:
                    armed = True
            if armed:
                if k < 4:
                    if (bounces > 0 and d_self < self_near2) or (d_self < (HIT_R + 0.06) ** 2 and (dx_s * vx + dy_s * vy) <= 0.0):
                        if best_hit is not None and best_qual >= 1 and best_hit <= 3:
                            return best_hit, best_eid, best_bounces, best_qual, True, path
                        return None, -1, 0, 0, False, None
                else:
                    lim = self_near2 if k < 32 else self_far2
                    if d_self < lim:
                        if best_hit is not None and best_qual >= 1 and best_hit <= 3:
                            return best_hit, best_eid, best_bounces, best_qual, True, path
                        return None, -1, 0, 0, False, None
            elif bounces > 0 and (dx_s * vx + dy_s * vy) < 0.0:
                return None, -1, 0, 0, False, None

            if best_hit is None and k < ticks:
                for eid, pts in enemy_preds.items():
                    ex, ey = pts[pk]
                    dd = (bx - ex) ** 2 + (by - ey) ** 2
                    if dd < hit_r2:
                        best_hit = k + 1
                        best_eid = eid
                        best_bounces = bounces
                        best_qual = 2
                        break
                    if allow_followup and k < 24 and bounces <= 1 and dd < follow_r2:
                        best_hit = k + 1
                        best_eid = eid
                        best_bounces = bounces
                        best_qual = 0
                if (best_hit is None or best_qual == 0) and k < 40:
                    for eid, (ex, ey) in enemy_curr:
                        if (bx - ex) ** 2 + (by - ey) ** 2 < hit_curr_r2:
                            best_hit = k + 1
                            best_eid = eid
                            best_bounces = bounces
                            best_qual = 1
                            break

        if best_hit is None or k < best_hit:
            if k % 2 == 0 or (best_hit is not None and k == best_hit - 1):
                path.append((bx, by))

        if best_hit is not None and k >= max(best_hit, min(self_check_ticks, 50)):
            break
        if best_hit is None and k >= ticks:
            return None, -1, 0, 0, True, None

    return best_hit, best_eid, best_bounces, best_qual, True, path


def _angle_diff_ticks(h_from: int, h_to: int) -> int:
    diff = abs(((h_to - h_from + 180) % 360) - 180)
    return diff // TURN_STEP


def _check_fire_for_move(turn, drive, steer, enemy_preds, enemy_curr):
    me = turn.me
    if me["cooldown"] > 0:
        return False, None, None
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    nh = (me["h"] + steer * TURN_STEP) % 360
    nx, ny = _tank_move_fast(me["x"], me["y"], nh, drive, w, h, near_raw)
    me_id = turn.you

    if me["item"] == "laser":
        t_pred = [(e["id"], enemy_preds[e["id"]][0][0], enemy_preds[e["id"]][0][1]) for e in turn.enemies]
        t_curr = [(e["id"], e["x"], e["y"]) for e in turn.enemies]
        path, vs = _trace_laser_fast(nx, ny, nh, t_curr + [(me_id, nx, ny)], me_id, LASER_SURE_R2)
        if vs and me_id not in vs:
            return True, "Dodge Laser!", [path]
        path, vp = _trace_laser_fast(nx, ny, nh, t_pred + [(me_id, nx, ny)], me_id)
        if vp and me_id not in vp:
            _, vc = _trace_laser_fast(nx, ny, nh, t_curr + [(me_id, nx, ny)], me_id)
            if vc and me_id not in vc:
                return True, "Dodge Laser!", [path]
        return False, None, None

    if me["item"] == "scatter":
        hits = 0
        min_k = 99
        best_path = None
        for off in SCATTER_OFFSETS:
            hk, _, _, qual, ok, path = _trace_shot_fast(
                nx, ny, (nh + off) % 360, SCATTER_LIFE, SCATTER_SPEED,
                enemy_preds, enemy_curr, (nx, ny), SCATTER_LIFE
            )
            if not ok:
                return False, None, None
            if hk is not None and qual >= 1:
                hits += 1
                if hk < min_k:
                    min_k = hk
                    best_path = path
        if hits > 0 and (min_k <= 12 or (hits >= 2 and min_k <= 16) or hits >= 3):
            return True, "Dodge Scatter!", [best_path] if best_path else None
        return False, None, None

    if me["item"] == "mine":
        return False, None, None

    if me["bullets"] < MAX_BULLETS:
        hk, _, bnc, qual, ok, path = _trace_shot_fast(
            nx, ny, nh, SHOT_TICKS, BULLET_SPEED,
            enemy_preds, enemy_curr, (nx, ny), SELF_CHECK_TICKS
        )
        if ok and hk is not None and qual >= 1:
            if me["bullets"] >= MAX_BULLETS - 1 and hk > 22:
                return False, None, None
            if me["bullets"] >= 3 and hk > 36 and bnc >= 2:
                return False, None, None
            return True, "Dodge shot!", [path] if path else None
    return False, None, None


def _plan_laser(turn, enemy_preds):
    """Plan Laser with undodgeable hit priority and turn-compensated pre-aiming."""
    me = turn.me
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    me_id = turn.you

    tanks_pred = [(e["id"], enemy_preds[e["id"]][0][0], enemy_preds[e["id"]][0][1]) for e in turn.enemies]
    tanks_curr = [(e["id"], e["x"], e["y"]) for e in turn.enemies]

    if me["cooldown"] == 0:
        best_fire = None
        for d in (0, 1, -1):
            for s in (0, -1, 1):
                nh = (me["h"] + s * TURN_STEP) % 360
                nx, ny = _tank_move_fast(me["x"], me["y"], nh, d, w, h, near_raw)
                path_s, vs = _trace_laser_fast(nx, ny, nh, tanks_curr + [(me_id, nx, ny)], me_id, LASER_SURE_R2)
                if vs and me_id not in vs:
                    return ("fire", d, s, path_s)
                path_p, vp = _trace_laser_fast(nx, ny, nh, tanks_pred + [(me_id, nx, ny)], me_id)
                if me_id in vp or not vp:
                    continue
                _, vc = _trace_laser_fast(nx, ny, nh, tanks_curr + [(me_id, nx, ny)], me_id)
                if me_id in vc:
                    continue
                tier = 2 if vc else 1
                if best_fire is None or tier > best_fire[0]:
                    best_fire = (tier, d, s, path_p)
        if best_fire is not None:
            return ("fire", best_fire[1], best_fire[2], best_fire[3])

    # Turn-compensated pre-aim: lead enemy to their predicted position after `turns` ticks!
    best_h = None
    best_turns = 999
    for deg in range(0, 360, TURN_STEP):
        turns = _angle_diff_ticks(me["h"], deg)
        if turns > 26 or turns >= best_turns:
            continue
        p_idx = min(turns, 16)
        t_lead = [(e["id"], enemy_preds[e["id"]][p_idx][0], enemy_preds[e["id"]][p_idx][1]) for e in turn.enemies]
        t_lead.append((me_id, me["x"], me["y"]))
        _, victims = _trace_laser_fast(me["x"], me["y"], deg, t_lead, me_id)
        if victims and me_id not in victims:
            best_turns = turns
            best_h = deg

    if best_h is not None:
        return ("preaim", best_h, best_turns)
    return None


def _plan_scatter(turn, enemy_preds, enemy_curr):
    me = turn.me
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]

    if me["cooldown"] == 0:
        best = None
        for d in (0, 1, -1):
            for s in (0, -1, 1):
                nh = (me["h"] + s * TURN_STEP) % 360
                nx, ny = _tank_move_fast(me["x"], me["y"], nh, d, w, h, near_raw)
                safe = True
                hits = []
                best_path = None
                for off in SCATTER_OFFSETS:
                    hk, _, bnc, qual, ok, path = _trace_shot_fast(
                        nx, ny, (nh + off) % 360, SCATTER_LIFE, SCATTER_SPEED,
                        enemy_preds, enemy_curr, (nx, ny), SCATTER_LIFE
                    )
                    if not ok:
                        safe = False
                        break
                    if hk is not None and qual >= 1:
                        hits.append((hk, bnc, qual))
                        if best_path is None:
                            best_path = path
                if safe and hits:
                    min_k = min(x[0] for x in hits)
                    if min_k <= 12 or (len(hits) >= 2 and min_k <= 16) or len(hits) >= 3:
                        score = (len(hits) * 12 - min_k, d == 0)
                        if best is None or score > best[0]:
                            best = (score, d, s, best_path)
        if best is not None:
            return ("fire", best[1], best[2], best[3])

    if any(math.hypot(e["x"] - me["x"], e["y"] - me["y"]) < 5.0 for e in turn.enemies):
        best_h = None
        best_turns = 999
        for deg in range(0, 360, 12):
            turns = _angle_diff_ticks(me["h"], deg)
            if turns > 15 or turns >= best_turns:
                continue
            hk, _, _, qual, ok, _ = _trace_shot_fast(
                me["x"], me["y"], deg, 16, SCATTER_SPEED,
                enemy_preds, enemy_curr, (me["x"], me["y"]), SCATTER_LIFE,
                time_offset=min(turns, 10)
            )
            if ok and hk is not None and qual >= 1:
                best_turns = turns
                best_h = deg
        if best_h is not None:
            return ("preaim", best_h, best_turns)

    return None


def _plan_normal_shot(turn, enemy_preds, enemy_curr, desired_drive):
    me = turn.me
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    deg_map = _STATE["deg"]
    bullets_out = me["bullets"]
    can_fire = me["cooldown"] == 0 and bullets_out < MAX_BULLETS
    allow_fu = (
        len(turn.bullets) <= 5
        and bullets_out <= 2
        and (turn.tick - _STATE["last_fire_tick"] >= 6)
        and any(math.hypot(e["x"] - me["x"], e["y"] - me["y"]) < 4.5 for e in turn.enemies)
    )

    if can_fire:
        best = None
        drives = (desired_drive, 0, -desired_drive) if desired_drive != 0 else (0, 1, -1)
        for d in drives:
            for s in (0, -1, 1):
                nh = (me["h"] + s * TURN_STEP) % 360
                nx, ny = _tank_move_fast(me["x"], me["y"], nh, d, w, h, near_raw)
                hk, eid, bnc, qual, ok, path = _trace_shot_fast(
                    nx, ny, nh, SHOT_TICKS, BULLET_SPEED,
                    enemy_preds, enemy_curr, (nx, ny), SELF_CHECK_TICKS,
                    allow_followup=allow_fu
                )
                if not ok or hk is None:
                    continue
                if qual == 0 and _STATE["last_fire_h"] == nh and turn.tick - _STATE["last_fire_tick"] < 14:
                    continue
                if bullets_out >= MAX_BULLETS - 1 and hk > 22:
                    continue
                if bullets_out >= 3 and hk > 36 and bnc >= 2:
                    continue
                # Bonus if target enemy is trapped in a narrow corridor/dead-end
                corridor_bonus = 0.0
                if eid >= 0:
                    ex, ey = enemy_preds[eid][min(hk - 1, PRED_TICKS - 1)]
                    if deg_map[_cell_idx(ex, ey, w, h)] <= 2:
                        corridor_bonus = 2.5
                score = qual * 10.0 - hk - bnc * 4.0 + corridor_bonus + (1.5 if d == desired_drive else 0.0)
                if best is None or score > best[0]:
                    best = (score, d, s, hk, bnc, path)
        if best is not None:
            return ("fire", best[1], best[2], best[3], best[4], best[5])

    # Turn-time-compensated pre-aim scan at 6-deg resolution within +-96 deg
    if bullets_out < MAX_BULLETS and me["cooldown"] <= 3:
        best_pre = None
        mx, my, mh = me["x"], me["y"], me["h"]
        for off in range(-96, 97, TURN_STEP):
            deg = (mh + off) % 360
            turns = abs(off) // TURN_STEP
            hk, _, bnc, qual, ok, _ = _trace_shot_fast(
                mx, my, deg, 40, BULLET_SPEED,
                enemy_preds, enemy_curr, (mx, my), 52,
                time_offset=min(turns, 12)
            )
            if ok and hk is not None and qual >= 1:
                total = turns * 1.4 + hk + bnc * 3.5 - (2.0 if qual == 2 else 0.0)
                if total < 46:
                    if best_pre is None or total < best_pre[0]:
                        best_pre = (total, deg, turns, hk)
        if best_pre is not None:
            return ("preaim", best_pre[1], best_pre[2], best_pre[3])

    return None


def _should_drop_mine(turn, my_cell: int) -> bool:
    me = turn.me
    if me["item"] != "mine" or me["cooldown"] > 0:
        return False
    w, h = _STATE["w"], _STATE["h"]
    dist = _STATE["dist"][my_cell]
    dead_depth = _STATE["dead_depth"]

    if _STATE["deg"][my_cell] <= 1:
        return False

    for m in turn.mines:
        if (m["x"] - me["x"]) ** 2 + (m["y"] - me["y"]) ** 2 < 1.2:
            return False

    nearest_d = 999
    has_los = False
    for e in turn.enemies:
        ec = _cell_idx(e["x"], e["y"], w, h)
        d = dist[ec]
        if d < nearest_d:
            nearest_d = d
        if d <= 5 and turn.maze.clear_line(me["x"], me["y"], e["x"], e["y"]):
            has_los = True

    if has_los:
        return True
    if nearest_d <= 5 and dead_depth[my_cell] == 0:
        return True
    if _STATE["deg"][my_cell] >= 3 and nearest_d <= 9:
        return True
    if dead_depth[my_cell] == 0 and turn.tick % 10 == 0:
        return True
    return False


def _smooth_waypoint(me_x: float, me_y: float, target_x: float, target_y: float):
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    u = _cell_idx(me_x, me_y, w, h)
    v = _cell_idx(target_x, target_y, w, h)
    if u == v:
        return target_x, target_y

    nxt = _STATE["nxt"]
    chain = []
    cur = u
    for _ in range(4):
        nc = nxt[cur][v]
        if nc == cur or nc == -1:
            break
        chain.append((nc % w + 0.5, nc // w + 0.5))
        cur = nc
        if cur == v:
            chain.append((target_x, target_y))
            break

    for px, py in reversed(chain):
        if _clear_tank_line(me_x, me_y, px, py, w, h, near_raw):
            return px, py
    return chain[0] if chain else (target_x, target_y)


def _choose_navigation_goal(turn, my_cell: int, cell_danger):
    me = turn.me
    w, h = _STATE["w"], _STATE["h"]
    dist = _STATE["dist"]
    my_dist = dist[my_cell]
    dead_depth = _STATE["dead_depth"]
    deg = _STATE["deg"]
    enemies = turn.enemies
    n_enemies = len(enemies)

    # 1. Power-up evaluation
    if me["item"] is None and turn.items:
        item_prio = {"laser": 4.5, "scatter": 2.4, "mine": 0.5}
        best_item = None
        for it in turn.items:
            ic = _cell_idx(it["x"], it["y"], w, h)
            md = my_dist[ic]
            ed = min(dist[_cell_idx(e["x"], e["y"], w, h)][ic] for e in enemies)
            max_reach = 13 if it["kind"] == "laser" else (8 if it["kind"] == "scatter" else 4)
            # In FFA, only contest scatter/mine if clearly closer and safe; always contest laser!
            if n_enemies >= 2:
                margin = 1 if it["kind"] == "laser" else -1
                if it["kind"] != "laser" and cell_danger[ic] >= 3:
                    continue
            else:
                margin = 2 if it["kind"] == "laser" else 0
                if it["kind"] != "laser" and cell_danger[ic] >= 5 and deg[ic] <= 2:
                    continue
            if md <= max_reach and md <= ed + margin:
                score = item_prio.get(it["kind"], 1.0) * 4.0 - md + (ed - md) * 0.6 - cell_danger[ic] * 0.4
                if best_item is None or score > best_item[0]:
                    best_item = (score, it)
        if best_item is not None:
            it = best_item[1]
            return it["x"], it["y"], "grab_" + it["kind"]

    # 2. Game-theoretic FFA survival positioning (2+ enemies alive)
    if n_enemies >= 2:
        e_cells = [_cell_idx(e["x"], e["y"], w, h) for e in enemies]
        e_dists = sorted((my_dist[ec], e) for ec, e in zip(e_cells, enemies))
        d0, e0 = e_dists[0]

        # If holding Laser, move within sniping range (5..8 cells) without diving into melee!
        if me["item"] == "laser" and d0 > 7:
            return e0["x"], e0["y"], "ffa_laser_hunt"

        # Always position at a safe, open high-degree junction (6..9 cells from nearest enemy),
        # biased toward map center when safe so we win power-up crate spawns without diving into 3-way brawls.
        cx_mid, cy_mid = w * 0.5, h * 0.5
        best_cell = my_cell
        best_score = -1e9
        for c in range(w * h):
            if dead_depth[c] > 0 or my_dist[c] > 7:
                continue
            eds = [dist[ec][c] for ec in e_cells]
            min_ed = min(eds)
            # Distance from map center (prefer central control when enemies are >= 5 away)
            cdist = abs((c % w + 0.5) - cx_mid) + abs((c // w + 0.5) - cy_mid)
            sc = (
                min(min_ed, 8) * 2.5
                + min(sum(eds), 20) * 0.30
                + deg[c] * 1.4
                - my_dist[c] * 0.50
                - cdist * 0.25
                - cell_danger[c] * 1.2
            )
            if sc > best_score:
                best_score = sc
                best_cell = c
        return best_cell % w + 0.5, best_cell // w + 0.5, "ffa_control"

    # 3. 1v1 combat positioning
    e = enemies[0]
    ec = _cell_idx(e["x"], e["y"], w, h)
    d_e = my_dist[ec]
    euclid_e = math.hypot(e["x"] - me["x"], e["y"] - me["y"])

    # Late-game anti-draw: after tick 900 (45s), tighten kiting so we force a win
    late_game = turn.tick > 900
    kite_dist = 2.4 if late_game else 3.0

    need_kite = (
        (e["item"] == "scatter" and d_e <= 5)
        or (me["item"] != "scatter" and euclid_e < kite_dist and len(turn.bullets) >= 4)
        or (me["item"] != "scatter" and cell_danger[my_cell] >= 5 and deg[my_cell] <= 2)
        or (e["item"] == "laser" and turn.maze.clear_line(me["x"], me["y"], e["x"], e["y"]))
    )
    if need_kite:
        best_cell = my_cell
        best_score = -1e9
        for c in range(w * h):
            if my_dist[c] > 4 or dead_depth[c] > 0:
                continue
            ed = dist[ec][c]
            cx, cy = c % w + 0.5, c // w + 0.5
            cover_bonus = 2.8 if (e["item"] == "laser" and not turn.maze.clear_line(cx, cy, e["x"], e["y"])) else 0.0
            sc = -abs(ed - 4.8) * 1.8 + deg[c] * 1.2 - my_dist[c] * 0.4 - cell_danger[c] * 0.8 + cover_bonus
            if sc > best_score:
                best_score = sc
                best_cell = c
        return best_cell % w + 0.5, best_cell // w + 0.5, "kite"

    if dead_depth[my_cell] > 0 and d_e <= 5:
        best_cell = my_cell
        best_score = -1e9
        for c in range(w * h):
            if dead_depth[c] == 0 and my_dist[c] <= 5:
                sc = -my_dist[c] * 2.0 + deg[c] * 1.0 + min(dist[ec][c], 5) * 0.5 - cell_danger[c] * 0.6
                if sc > best_score:
                    best_score = sc
                    best_cell = c
        return best_cell % w + 0.5, best_cell // w + 0.5, "exit_deadend"

    return e["x"], e["y"], "hunt"


def _drive_toward(me_x: float, me_y: float, me_h: int, tx: float, ty: float, prefer_reverse: bool = False):
    d0 = (tx - me_x) ** 2 + (ty - me_y) ** 2
    if d0 < 0.04:
        return 0, 0
    w, h = _STATE["w"], _STATE["h"]
    near_raw = _STATE["near_raw"]
    want = heading_to(me_x, me_y, tx, ty)
    diff = ((want - me_h + 180) % 360) - 180
    adiff = abs(diff)

    rev_thresh = 96 if prefer_reverse else 126
    if adiff >= rev_thresh:
        rev_want = (want + 180) % 360
        steer = turn_toward(me_h, rev_want)
        nh = (me_h + steer * TURN_STEP) % 360
        nx, ny = _tank_move_fast(me_x, me_y, nh, -1, w, h, near_raw)
        if (tx - nx) ** 2 + (ty - ny) ** 2 < d0 - 0.0005:
            return -1, steer
        return 0, steer

    steer = turn_toward(me_h, want)
    if adiff <= 66:
        nh = (me_h + steer * TURN_STEP) % 360
        nx, ny = _tank_move_fast(me_x, me_y, nh, 1, w, h, near_raw)
        if (tx - nx) ** 2 + (ty - ny) ** 2 < d0 - 0.0005:
            return 1, steer
    return 0, steer


def decide(turn):
    if not _STATE["init"]:
        _init_maze(turn.maze)

    me = turn.me
    if not turn.enemies:
        return {"drive": 0, "turn": 0, "fire": False}

    _update_enemy_tracking(turn)

    w, h = _STATE["w"], _STATE["h"]
    my_cell = _cell_idx(me["x"], me["y"], w, h)

    enemy_preds = _predict_enemies(turn, PRED_TICKS)
    enemy_curr = [(e["id"], (e["x"], e["y"])) for e in turn.enemies]
    local_bullets, cell_danger = _predict_local_bullets(turn, DODGE_TICKS)
    hard_lasers, sweep_lasers = _enemy_laser_danger_segments(turn)
    mines = [(m["x"], m["y"], m["arm"], m["ttl"]) for m in turn.mines]
    other_tanks = [(e["x"], e["y"]) for e in turn.enemies]

    gx, gy, nav_mode = _choose_navigation_goal(turn, my_cell, cell_danger)
    wx, wy = _smooth_waypoint(me["x"], me["y"], gx, gy)
    nav_drive, nav_steer = _drive_toward(me["x"], me["y"], me["h"], wx, wy, prefer_reverse=(nav_mode == "kite"))

    drive, steer, fire = nav_drive, nav_steer, False
    say = None
    draw = None

    if me["item"] == "laser":
        lz = _plan_laser(turn, enemy_preds)
        if lz is not None:
            if lz[0] == "fire":
                drive, steer, fire = lz[1], lz[2], True
                say = "Laser!"
                draw = [lz[3]]
            elif lz[0] == "preaim":
                steer = turn_toward(me["h"], lz[1])
                drive = 0 if lz[2] <= 6 else nav_drive
                say = "Aiming laser"
    elif me["item"] == "mine":
        if _should_drop_mine(turn, my_cell):
            fire = True
            say = "Mine set!"
    elif me["item"] == "scatter":
        sc = _plan_scatter(turn, enemy_preds, enemy_curr)
        if sc is not None:
            if sc[0] == "fire":
                drive, steer, fire = sc[1], sc[2], True
                say = "Scatter!"
                if sc[3]:
                    draw = [sc[3]]
            elif sc[0] == "preaim":
                steer = turn_toward(me["h"], sc[1])
                drive = nav_drive if sc[2] > 5 else 0
                say = "Lining up scatter"
    else:
        sh = _plan_normal_shot(turn, enemy_preds, enemy_curr, nav_drive)
        if sh is not None:
            if sh[0] == "fire":
                drive, steer, fire = sh[1], sh[2], True
                say = "Bank shot!" if sh[4] > 0 else "Fire!"
                if sh[5]:
                    draw = [sh[5]]
            elif sh[0] == "preaim":
                if nav_mode not in ("grab_laser", "grab_scatter"):
                    steer = turn_toward(me["h"], sh[1])
                    if sh[2] <= 5 and sh[3] <= 26:
                        drive = 0
                    elif abs(((sh[1] - me["h"] + 180) % 360) - 180) > 60:
                        drive = 0
                    say = "Pre-aiming"

    has_threats = (
        any(local_bullets)
        or bool(hard_lasers)
        or bool(sweep_lasers)
        or any((m[0] - me["x"]) ** 2 + (m[1] - me["y"]) ** 2 < 4.5 for m in mines)
    )

    if has_threats:
        death_t, min_d2, _, _, _ = _sim_segment(
            me["x"], me["y"], me["h"], drive, steer, 0, DODGE_TICKS,
            local_bullets, mines, hard_lasers, sweep_lasers, other_tanks
        )
        if death_t is not None or min_d2 < SAFE_R2:
            bd, bs, _, _ = _beam_dodge(
                me, drive, steer, fire, local_bullets, cell_danger, mines, hard_lasers, sweep_lasers, other_tanks
            )
            if bd != drive or bs != steer:
                drive, steer = bd, bs
                f_ok, f_say, f_draw = _check_fire_for_move(turn, drive, steer, enemy_preds, enemy_curr)
                fire = f_ok
                if f_ok:
                    say = f_say
                    draw = f_draw
                else:
                    say = "Dodging!"
                    draw = None

    if fire:
        _STATE["last_fire_h"] = (me["h"] + steer * TURN_STEP) % 360
        _STATE["last_fire_tick"] = turn.tick

    out = {"drive": drive, "turn": steer, "fire": fire}
    if say is None:
        say = nav_mode
    if say != _STATE["last_say"]:
        out["say"] = say
        _STATE["last_say"] = say
    if draw and fire:
        out["draw"] = [[[round(px, 2), round(py, 2)] for px, py in line] for line in draw]
    return out


if __name__ == "__main__":
    run(decide)
