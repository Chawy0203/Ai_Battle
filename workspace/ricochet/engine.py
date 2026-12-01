"""Ricochet Rumble game engine.

Pure Python, standard library only, fully deterministic: the same seed and the
same actions always give the same game, on any machine. The referee uses this
exact file, and bots may import it to simulate the future.

Coordinates: one maze cell is 1.0 x 1.0. x grows to the right (east), y grows
downward (south), like screen pixels. Headings are whole degrees, measured
clockwise on screen from east: 0 = east, 90 = south, 180 = west, 270 = north.
Every heading is a multiple of TURN_STEP (6 degrees).
"""
from __future__ import annotations

import math

# --------------------------------------------------------------------------
# Parameters (see RULES.md). Time is measured in ticks; 20 ticks = 1 second.
# --------------------------------------------------------------------------
TPS = 20                 # ticks per second of game time
MAX_TICKS = 2400         # a round lasts at most 120 seconds
GRACE_TICKS = 40         # after only one tank is left, play 2 more seconds

TANK_R = 0.24            # tanks are circles of this radius
TANK_SPEED = 0.06        # forward speed, cells per tick
TANK_BACK_SPEED = 0.04   # reverse speed, cells per tick
TURN_STEP = 6            # degrees turned per tick

BULLET_SPEED = 0.18      # cells per tick
BULLET_R = 0.04          # bullet radius
BULLET_LIFE = 160        # ticks (8 seconds)
MAX_BULLETS = 5          # normal bullets a tank may have in play at once
FIRE_COOLDOWN = 5        # ticks between two shots

WALL_HALF = 0.04         # walls are 0.08 thick, centred on cell edges
SUBSTEPS = 3             # bullets move in 3 small steps per tick

ITEM_FIRST = 60          # first power-up appears at tick 60 (3 s)
ITEM_EVERY = 120         # then one more every 120 ticks (6 s)...
ITEM_MAX = 2             # ...while fewer than 2 lie on the floor
ITEM_PICK_R = 0.35       # drive within this distance of a crate to pick it up
ITEM_KINDS = ("scatter", "laser", "mine")

SCATTER_OFFSETS = (-12, -6, 0, 6, 12)
SCATTER_SPEED = 0.24
SCATTER_LIFE = 24        # pellets vanish after 1.2 s

LASER_LENGTH = 14.0      # total beam length in cells
LASER_BOUNCES = 4        # the beam reflects at most 4 times
LASER_STEP = 0.04        # tracing resolution
LASER_SHOW = 10          # ticks the beam stays visible (cosmetic)

MINE_ARM = 30            # a mine arms 1.5 s after it is dropped
MINE_LIFE = 600          # and disappears after 30 s if nobody triggers it
MINE_TRIGGER = 0.40      # an armed mine goes off when a tank centre comes this close
MINE_BLAST = 0.70        # and destroys every tank whose centre is within this radius

_MASK = (1 << 64) - 1

# Unit vectors for every legal heading, rounded so that every platform agrees.
DIRS = tuple(
    (round(math.cos(math.radians(d)), 12), round(math.sin(math.radians(d)), 12))
    for d in range(0, 360, TURN_STEP)
)


def direction(h: int):
    """Unit vector (dx, dy) for heading h (degrees, multiple of TURN_STEP)."""
    return DIRS[(h % 360) // TURN_STEP]


def heading_to(x0: float, y0: float, x1: float, y1: float) -> int:
    """Legal heading (multiple of TURN_STEP) closest to the direction from (x0,y0) to (x1,y1)."""
    deg = math.degrees(math.atan2(y1 - y0, x1 - x0)) % 360
    return int(round(deg / TURN_STEP)) * TURN_STEP % 360


def turn_toward(h: int, target: int) -> int:
    """-1, 0 or +1: the turn input that brings heading h closer to target."""
    diff = (target - h) % 360
    if diff == 0:
        return 0
    return 1 if diff <= 180 else -1


class Rng:
    """SplitMix64. Used for mazes, spawn points and power-ups, never inside bots' view."""

    def __init__(self, seed: int):
        self.s = seed & _MASK

    def next(self) -> int:
        self.s = (self.s + 0x9E3779B97F4A7C15) & _MASK
        z = self.s
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _MASK
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        return self.next() % n


# --------------------------------------------------------------------------
# Maze
# --------------------------------------------------------------------------
class Maze:
    """A w x h grid of cells with walls on cell edges.

    hwalls[j][i] (j in 0..h, i in 0..w-1): wall on the line y = j, from x = i to i+1.
    vwalls[j][i] (j in 0..h-1, i in 0..w): wall on the line x = i, from y = j to j+1.
    The outer border is always walled.
    """

    NEAR_MARGIN = 0.35

    def __init__(self, w: int, h: int, hwalls, vwalls):
        self.w, self.h = w, h
        self.hwalls = [list(map(bool, row)) for row in hwalls]
        self.vwalls = [list(map(bool, row)) for row in vwalls]
        self.rects = self._build_rects()
        m = self.NEAR_MARGIN
        self.near = []
        for j in range(h):
            for i in range(w):
                bx0, by0, bx1, by1 = i - m, j - m, i + 1 + m, j + 1 + m
                self.near.append(tuple(
                    r for r in self.rects
                    if r[0] < bx1 and r[2] > bx0 and r[1] < by1 and r[3] > by0
                ))

    # Walls as solid axis-aligned rectangles (x0, y0, x1, y1); collinear runs merged.
    def _build_rects(self):
        t = WALL_HALF
        rects = []
        for j in range(self.h + 1):
            i = 0
            while i < self.w:
                if self.hwalls[j][i]:
                    s = i
                    while i < self.w and self.hwalls[j][i]:
                        i += 1
                    rects.append((s - t, j - t, i + t, j + t))
                else:
                    i += 1
        for i in range(self.w + 1):
            j = 0
            while j < self.h:
                if self.vwalls[j][i]:
                    s = j
                    while j < self.h and self.vwalls[j][i]:
                        j += 1
                    rects.append((i - t, s - t, i + t, j + t))
                else:
                    j += 1
        return rects

    def _near(self, x: float, y: float):
        i = int(x)
        j = int(y)
        if i < 0:
            i = 0
        elif i >= self.w:
            i = self.w - 1
        if j < 0:
            j = 0
        elif j >= self.h:
            j = self.h - 1
        return self.near[j * self.w + i]

    def point_hits(self, x: float, y: float, pad: float = 0.0) -> bool:
        """True if the point (x, y) lies inside a wall grown by pad on every side."""
        for x0, y0, x1, y1 in self._near(x, y):
            if x0 - pad < x < x1 + pad and y0 - pad < y < y1 + pad:
                return True
        return False

    def circle_hits(self, x: float, y: float, r: float) -> bool:
        """True if a circle of radius r centred at (x, y) overlaps a wall."""
        rr = r * r
        for x0, y0, x1, y1 in self._near(x, y):
            cx = x0 if x < x0 else (x1 if x > x1 else x)
            cy = y0 if y < y0 else (y1 if y > y1 else y)
            dx = x - cx
            dy = y - cy
            if dx * dx + dy * dy < rr:
                return True
        return False

    def open_between(self, i: int, j: int, ni: int, nj: int) -> bool:
        """True if neighbouring cells (i, j) and (ni, nj) are not separated by a wall."""
        if ni == i + 1 and nj == j:
            return not self.vwalls[j][i + 1]
        if ni == i - 1 and nj == j:
            return not self.vwalls[j][i]
        if nj == j + 1 and ni == i:
            return not self.hwalls[j + 1][i]
        if nj == j - 1 and ni == i:
            return not self.hwalls[j][i]
        return False

    def neighbors(self, i: int, j: int):
        """Cells reachable in one step from cell (i, j)."""
        out = []
        for ni, nj in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
            if 0 <= ni < self.w and 0 <= nj < self.h and self.open_between(i, j, ni, nj):
                out.append((ni, nj))
        return out

    def distances_from(self, i: int, j: int):
        """BFS step counts from cell (i, j) to every cell: dict {(i, j): steps}."""
        dist = {(i, j): 0}
        queue = [(i, j)]
        k = 0
        while k < len(queue):
            c = queue[k]
            k += 1
            for n in self.neighbors(*c):
                if n not in dist:
                    dist[n] = dist[c] + 1
                    queue.append(n)
        return dist

    def clear_line(self, x0: float, y0: float, x1: float, y1: float, pad: float = BULLET_R) -> bool:
        """True if a straight segment from (x0,y0) to (x1,y1) touches no wall (sampled every 0.05)."""
        dx = x1 - x0
        dy = y1 - y0
        n = max(1, int(math.hypot(dx, dy) / 0.05))
        for k in range(n + 1):
            f = k / n
            if self.point_hits(x0 + dx * f, y0 + dy * f, pad):
                return False
        return True

    def to_dict(self):
        return {
            "w": self.w,
            "h": self.h,
            "hwalls": [[int(v) for v in row] for row in self.hwalls],
            "vwalls": [[int(v) for v in row] for row in self.vwalls],
        }

    @staticmethod
    def from_dict(d) -> "Maze":
        return Maze(d["w"], d["h"], d["hwalls"], d["vwalls"])


def generate_maze(rng: Rng, w: int, h: int, extra: float = 0.32) -> Maze:
    """Random maze: a depth-first 'perfect' maze, then a share of inner walls removed to add loops."""
    hw = [[True] * w for _ in range(h + 1)]
    vw = [[True] * (w + 1) for _ in range(h)]
    seen = [[False] * w for _ in range(h)]
    sx, sy = rng.below(w), rng.below(h)
    seen[sy][sx] = True
    stack = [(sx, sy)]
    while stack:
        x, y = stack[-1]
        opts = []
        if x > 0 and not seen[y][x - 1]:
            opts.append((x - 1, y))
        if x < w - 1 and not seen[y][x + 1]:
            opts.append((x + 1, y))
        if y > 0 and not seen[y - 1][x]:
            opts.append((x, y - 1))
        if y < h - 1 and not seen[y + 1][x]:
            opts.append((x, y + 1))
        if not opts:
            stack.pop()
            continue
        nx, ny = opts[rng.below(len(opts))]
        if nx == x + 1:
            vw[y][x + 1] = False
        elif nx == x - 1:
            vw[y][x] = False
        elif ny == y + 1:
            hw[y + 1][x] = False
        else:
            hw[y][x] = False
        seen[ny][nx] = True
        stack.append((nx, ny))
    threshold = int(extra * 1000)
    for j in range(1, h):
        for i in range(w):
            if hw[j][i] and rng.below(1000) < threshold:
                hw[j][i] = False
    for j in range(h):
        for i in range(1, w):
            if vw[j][i] and rng.below(1000) < threshold:
                vw[j][i] = False
    return Maze(w, h, hw, vw)


# --------------------------------------------------------------------------
# Entities
# --------------------------------------------------------------------------
class Tank:
    __slots__ = ("id", "x", "y", "h", "alive", "cooldown", "item", "death_tick", "killer", "kills")

    def __init__(self, tid, x, y, h):
        self.id = tid
        self.x = x
        self.y = y
        self.h = h
        self.alive = True
        self.cooldown = 0
        self.item = None
        self.death_tick = None
        self.killer = None
        self.kills = 0

    def copy(self):
        t = Tank(self.id, self.x, self.y, self.h)
        t.alive = self.alive
        t.cooldown = self.cooldown
        t.item = self.item
        t.death_tick = self.death_tick
        t.killer = self.killer
        t.kills = self.kills
        return t


class Bullet:
    __slots__ = ("id", "owner", "x", "y", "vx", "vy", "ttl", "kind", "armed")

    def __init__(self, bid, owner, x, y, vx, vy, ttl, kind="bullet", armed=False):
        self.id = bid
        self.owner = owner
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.ttl = ttl
        self.kind = kind
        self.armed = armed

    def copy(self):
        return Bullet(self.id, self.owner, self.x, self.y, self.vx, self.vy, self.ttl, self.kind, self.armed)


class Item:
    __slots__ = ("id", "kind", "x", "y")

    def __init__(self, iid, kind, x, y):
        self.id = iid
        self.kind = kind
        self.x = x
        self.y = y


class Mine:
    __slots__ = ("id", "owner", "x", "y", "arm", "ttl")

    def __init__(self, mid, owner, x, y, arm, ttl):
        self.id = mid
        self.owner = owner
        self.x = x
        self.y = y
        self.arm = arm
        self.ttl = ttl

    def copy(self):
        return Mine(self.id, self.owner, self.x, self.y, self.arm, self.ttl)


def bullet_substep(maze: Maze, b: Bullet) -> None:
    """Move bullet b by one substep, bouncing off walls (x and y handled separately)."""
    nx = b.x + b.vx / SUBSTEPS
    if maze.point_hits(nx, b.y, BULLET_R):
        b.vx = -b.vx
    else:
        b.x = nx
    ny = b.y + b.vy / SUBSTEPS
    if maze.point_hits(b.x, ny, BULLET_R):
        b.vy = -b.vy
    else:
        b.y = ny


def tank_move(maze: Maze, x: float, y: float, h: int, drive: int):
    """Where a tank at (x, y) heading h ends up after one tick of `drive`, walls only.

    A blocked move slides along the wall (x-only, then y-only), else stays put.
    """
    if drive == 0:
        return x, y
    dx, dy = direction(h)
    s = TANK_SPEED if drive > 0 else -TANK_BACK_SPEED
    nx = x + dx * s
    ny = y + dy * s
    if not maze.circle_hits(nx, ny, TANK_R):
        return nx, ny
    if not maze.circle_hits(nx, y, TANK_R):
        return nx, y
    if not maze.circle_hits(x, ny, TANK_R):
        return x, ny
    return x, y


def _clamp_input(v) -> int:
    try:
        v = int(v)
    except (TypeError, ValueError):
        return 0
    return 1 if v > 0 else (-1 if v < 0 else 0)


# --------------------------------------------------------------------------
# World
# --------------------------------------------------------------------------
class World:
    """Full game state. step() advances one tick given every tank's action."""

    def __init__(self, maze: Maze, tanks, rng: Rng | None = None):
        self.maze = maze
        self.tanks = tanks
        self.bullets = []
        self.items = []
        self.mines = []
        self.lasers = []          # cosmetic: beams fired recently {owner, path, ttl}
        self.tick = 0
        self.end_tick = None
        self.over = False
        self.rng = rng            # None in bot simulations: no power-up spawns
        self.next_id = 1
        self.events = []          # events of the last tick

    # ---- construction ---------------------------------------------------
    def clone(self) -> "World":
        w = World.__new__(World)
        w.maze = self.maze
        w.tanks = [t.copy() for t in self.tanks]
        w.bullets = [b.copy() for b in self.bullets]
        w.items = [Item(i.id, i.kind, i.x, i.y) for i in self.items]
        w.mines = [m.copy() for m in self.mines]
        w.lasers = []
        w.tick = self.tick
        w.end_tick = self.end_tick
        w.over = self.over
        w.rng = None
        w.next_id = self.next_id
        w.events = []
        return w

    @staticmethod
    def from_obs(maze: Maze, obs) -> "World":
        """Rebuild a World from the observation a bot receives (power-up spawns are not simulated)."""
        tanks = []
        for d in obs["tanks"]:
            t = Tank(d["id"], d["x"], d["y"], d["h"])
            t.alive = d["alive"]
            t.cooldown = d["cooldown"]
            t.item = d["item"]
            t.death_tick = d.get("death_tick")
            t.kills = d.get("kills", 0)
            tanks.append(t)
        w = World(maze, tanks, None)
        w.tick = obs["tick"]
        w.end_tick = obs.get("end_tick")
        w.bullets = [Bullet(b["id"], b["owner"], b["x"], b["y"], b["vx"], b["vy"], b["ttl"], b["kind"], b["armed"])
                     for b in obs["bullets"]]
        w.items = [Item(i["id"], i["kind"], i["x"], i["y"]) for i in obs["items"]]
        w.mines = [Mine(m["id"], m["owner"], m["x"], m["y"], m["arm"], m["ttl"]) for m in obs["mines"]]
        ids = [b.id for b in w.bullets] + [i.id for i in w.items] + [m.id for m in w.mines]
        w.next_id = max(ids, default=0) + 1
        return w

    # ---- queries --------------------------------------------------------
    def tank(self, tid: int) -> Tank:
        return self.tanks[tid]

    def alive_tanks(self):
        return [t for t in self.tanks if t.alive]

    def bullets_in_play(self, tid: int) -> int:
        """Normal bullets (not pellets) owned by tank tid that are still flying."""
        return sum(1 for b in self.bullets if b.owner == tid and b.kind == "bullet")

    def observe(self):
        """The observation every bot receives (everything on the field is visible)."""
        return {
            "tick": self.tick,
            "end_tick": self.end_tick,
            "tanks": [
                {"id": t.id, "x": t.x, "y": t.y, "h": t.h, "alive": t.alive, "cooldown": t.cooldown,
                 "item": t.item, "bullets": self.bullets_in_play(t.id), "kills": t.kills,
                 "death_tick": t.death_tick}
                for t in self.tanks
            ],
            "bullets": [
                {"id": b.id, "owner": b.owner, "x": b.x, "y": b.y, "vx": b.vx, "vy": b.vy,
                 "ttl": b.ttl, "kind": b.kind, "armed": b.armed}
                for b in self.bullets
            ],
            "items": [{"id": i.id, "kind": i.kind, "x": i.x, "y": i.y} for i in self.items],
            "mines": [{"id": m.id, "owner": m.owner, "x": m.x, "y": m.y, "arm": m.arm, "ttl": m.ttl}
                      for m in self.mines],
        }

    # ---- the tick -------------------------------------------------------
    def _kill(self, victim: Tank, by: int, cause: str) -> None:
        if not victim.alive:
            return
        victim.alive = False
        victim.death_tick = self.tick
        victim.killer = by
        if by is not None and by != victim.id:
            self.tanks[by].kills += 1
        self.events.append({"type": "kill", "victim": victim.id, "by": by, "cause": cause})

    def _new_id(self) -> int:
        i = self.next_id
        self.next_id += 1
        return i

    def step(self, actions) -> None:
        """Advance one tick. actions: {tank_id: (drive, turn, fire)}; missing tanks do nothing."""
        if self.over:
            return
        self.tick += 1
        self.events = []
        maze = self.maze
        alive = [t for t in self.tanks if t.alive]
        acts = {}
        for t in alive:
            a = actions.get(t.id)
            if a is None:
                acts[t.id] = (0, 0, False)
            else:
                acts[t.id] = (_clamp_input(a[0]), _clamp_input(a[1]), bool(a[2]))

        # 1. turn
        for t in alive:
            t.h = (t.h + acts[t.id][1] * TURN_STEP) % 360

        # 2. drive (walls slide; tanks block each other)
        old = {t.id: (t.x, t.y) for t in alive}
        lim = (2 * TANK_R) ** 2
        for t in alive:
            drive = acts[t.id][0]
            if drive == 0:
                continue
            nx, ny = tank_move(maze, t.x, t.y, t.h, drive)
            for o in alive:
                if o is not t:
                    ox, oy = old[o.id]
                    if (nx - ox) ** 2 + (ny - oy) ** 2 < lim:
                        nx, ny = t.x, t.y
                        break
            t.x, t.y = nx, ny
        for _ in range(3):
            clash = False
            for a_i in range(len(alive)):
                for b_i in range(a_i + 1, len(alive)):
                    a, b = alive[a_i], alive[b_i]
                    if (a.x - b.x) ** 2 + (a.y - b.y) ** 2 < lim:
                        a.x, a.y = old[a.id]
                        b.x, b.y = old[b.id]
                        clash = True
            if not clash:
                break

        # 3. fire (all tanks at once: lasers are traced first, their hits applied afterwards)
        laser_hits = []
        for t in alive:
            if not acts[t.id][2] or t.cooldown > 0:
                continue
            dx, dy = direction(t.h)
            if t.item == "scatter":
                for off in SCATTER_OFFSETS:
                    sx, sy = direction(t.h + off)
                    self.bullets.append(Bullet(self._new_id(), t.id, t.x, t.y,
                                               sx * SCATTER_SPEED, sy * SCATTER_SPEED, SCATTER_LIFE, "pellet"))
                self.events.append({"type": "fire", "tank": t.id, "kind": "scatter"})
                t.item = None
            elif t.item == "laser":
                path, victims = self.trace_laser(t.id)
                self.lasers.append({"owner": t.id, "path": path, "ttl": LASER_SHOW})
                self.events.append({"type": "fire", "tank": t.id, "kind": "laser", "path": path})
                t.item = None
                laser_hits.extend((v, t.id) for v in victims)
            elif t.item == "mine":
                self.mines.append(Mine(self._new_id(), t.id, t.x, t.y, MINE_ARM, MINE_LIFE))
                self.events.append({"type": "fire", "tank": t.id, "kind": "mine"})
                t.item = None
            else:
                if self.bullets_in_play(t.id) >= MAX_BULLETS:
                    continue
                self.bullets.append(Bullet(self._new_id(), t.id, t.x, t.y,
                                           dx * BULLET_SPEED, dy * BULLET_SPEED, BULLET_LIFE, "bullet"))
                self.events.append({"type": "fire", "tank": t.id, "kind": "bullet"})
            t.cooldown = FIRE_COOLDOWN
        for victim, shooter in laser_hits:
            self._kill(self.tanks[victim], shooter, "laser")

        # 4. bullets fly (3 substeps), hitting tanks
        hit_r = (TANK_R + BULLET_R) ** 2
        arm_r = (TANK_R + BULLET_R + 0.005) ** 2
        for _ in range(SUBSTEPS):
            if not self.bullets:
                break
            survivors = []
            for b in self.bullets:
                bullet_substep(maze, b)
                if not b.armed:
                    ow = self.tanks[b.owner]
                    if not ow.alive or (b.x - ow.x) ** 2 + (b.y - ow.y) ** 2 > arm_r:
                        b.armed = True
                victim = None
                for t in self.tanks:
                    if not t.alive or (t.id == b.owner and not b.armed):
                        continue
                    if (b.x - t.x) ** 2 + (b.y - t.y) ** 2 < hit_r:
                        victim = t
                        break
                if victim is None:
                    survivors.append(b)
                else:
                    self._kill(victim, b.owner, b.kind)
            self.bullets = survivors

        # 5. mines
        if self.mines:
            keep = []
            trig = MINE_TRIGGER ** 2
            blast = MINE_BLAST ** 2
            for m in self.mines:
                m.ttl -= 1
                if m.arm > 0:
                    m.arm -= 1
                    keep.append(m)
                    continue
                if any(t.alive and (t.x - m.x) ** 2 + (t.y - m.y) ** 2 < trig for t in self.tanks):
                    self.events.append({"type": "explode", "mine": m.id, "owner": m.owner, "x": m.x, "y": m.y})
                    for t in self.tanks:
                        if t.alive and (t.x - m.x) ** 2 + (t.y - m.y) ** 2 < blast:
                            self._kill(t, m.owner, "mine")
                    continue
                if m.ttl > 0:
                    keep.append(m)
            self.mines = keep

        # 6. power-ups: pick up, then maybe spawn
        if self.items:
            keep = []
            pick = ITEM_PICK_R ** 2
            for it in self.items:
                taker = None
                for t in self.tanks:
                    if t.alive and t.item is None and (t.x - it.x) ** 2 + (t.y - it.y) ** 2 < pick:
                        taker = t
                        break
                if taker is None:
                    keep.append(it)
                else:
                    taker.item = it.kind
                    self.events.append({"type": "pickup", "tank": taker.id, "kind": it.kind})
            self.items = keep
        if (self.rng is not None and self.tick >= ITEM_FIRST and (self.tick - ITEM_FIRST) % ITEM_EVERY == 0
                and len(self.items) < ITEM_MAX):
            self._spawn_item()

        # 7. timers
        if self.bullets:
            for b in self.bullets:
                b.ttl -= 1
            self.bullets = [b for b in self.bullets if b.ttl > 0]
        for t in self.tanks:
            if t.cooldown > 0:
                t.cooldown -= 1
        if self.lasers:
            for L in self.lasers:
                L["ttl"] -= 1
            self.lasers = [L for L in self.lasers if L["ttl"] > 0]

        # 8. end of round
        n_alive = sum(1 for t in self.tanks if t.alive)
        if self.end_tick is None and n_alive <= 1:
            self.end_tick = self.tick + (GRACE_TICKS if n_alive == 1 else 0)
        if (self.end_tick is not None and self.tick >= self.end_tick) or self.tick >= MAX_TICKS:
            self.over = True

    def _spawn_item(self) -> None:
        rng = self.rng
        taken = {(int(i.x), int(i.y)) for i in self.items}
        for _ in range(20):
            ci = rng.below(self.maze.w)
            cj = rng.below(self.maze.h)
            x, y = ci + 0.5, cj + 0.5
            if (ci, cj) in taken:
                continue
            if any(t.alive and (t.x - x) ** 2 + (t.y - y) ** 2 < 2.25 for t in self.tanks):
                continue
            kind = ITEM_KINDS[rng.below(len(ITEM_KINDS))]
            self.items.append(Item(self._new_id(), kind, x, y))
            self.events.append({"type": "spawn", "kind": kind, "x": x, "y": y})
            return

    def trace_laser(self, tid: int):
        """Trace tank tid's laser beam. Returns (path points, ids of tanks it passes through)."""
        t = self.tanks[tid]
        x, y = t.x, t.y
        dx, dy = direction(t.h)
        path = [(x, y)]
        victims = []
        armed = False
        bounces = 0
        travelled = 0.0
        r2 = TANK_R * TANK_R
        maze = self.maze
        while travelled < LASER_LENGTH:
            bounced = False
            nx = x + dx * LASER_STEP
            if maze.point_hits(nx, y, 0.01):
                dx = -dx
                bounced = True
            else:
                x = nx
            ny = y + dy * LASER_STEP
            if maze.point_hits(x, ny, 0.01):
                dy = -dy
                bounced = True
            else:
                y = ny
            travelled += LASER_STEP
            if bounced:
                bounces += 1
                path.append((x, y))
                if bounces > LASER_BOUNCES:
                    break
            if not armed and (x - t.x) ** 2 + (y - t.y) ** 2 > r2:
                armed = True
            for o in self.tanks:
                if not o.alive or o.id in victims or (o.id == tid and not armed):
                    continue
                if (x - o.x) ** 2 + (y - o.y) ** 2 < r2:
                    victims.append(o.id)
        path.append((x, y))
        return [(round(px, 4), round(py, 4)) for px, py in path], victims

    def placement(self):
        """Final ranking: 1 = best. Survivors share 1st; the dead are ranked by how long they lasted."""
        def key(t):
            return MAX_TICKS + 1 if t.alive else t.death_tick
        out = {}
        for t in self.tanks:
            better = sum(1 for o in self.tanks if key(o) > key(t))
            out[t.id] = better + 1
        return [out[t.id] for t in self.tanks]


# --------------------------------------------------------------------------
# Helpers for bots (the engine itself does not need these)
# --------------------------------------------------------------------------
def predict_bullets(world: World, ticks: int):
    """Positions of every bullet for the next `ticks` ticks, ignoring tanks.

    Returns a list of length `ticks`; entry k is a list of (x, y, owner, armed, kind)
    after k+1 ticks. Bullets that expire drop out. Use it to dodge.
    """
    maze = world.maze
    bs = [b.copy() for b in world.bullets]
    out = []
    for _ in range(ticks):
        for _s in range(SUBSTEPS):
            for b in bs:
                bullet_substep(maze, b)
        for b in bs:
            b.ttl -= 1
        bs = [b for b in bs if b.ttl > 0]
        out.append([(b.x, b.y, b.owner, b.armed, b.kind) for b in bs])
        if not bs:
            out.extend([] for _ in range(ticks - len(out)))
            break
    return out


def shot_path(maze: Maze, x: float, y: float, h: int, ticks: int,
              speed: float = BULLET_SPEED, life: int = BULLET_LIFE):
    """Where a bullet fired from (x, y) at heading h would be after each of the next `ticks` ticks.

    Returns a list of (x, y) per tick (shorter if the bullet expires). Ignores tanks.
    """
    dx, dy = direction(h)
    b = Bullet(0, -1, x, y, dx * speed, dy * speed, life)
    out = []
    for _ in range(min(ticks, life)):
        for _s in range(SUBSTEPS):
            bullet_substep(maze, b)
        out.append((b.x, b.y))
    return out


# --------------------------------------------------------------------------
# New games
# --------------------------------------------------------------------------
def maze_size(rng: Rng, players: int):
    if players <= 2:
        return 12 + rng.below(5), 9 + rng.below(4)     # 12-16 x 9-12
    if players == 3:
        return 16 + rng.below(5), 12 + rng.below(4)    # 16-20 x 12-15
    return 18 + rng.below(5), 13 + rng.below(4)        # 4 players: 18-22 x 13-16


def new_game(seed: int, players: int):
    """Build the starting World for a seed and player count.

    The maze and spawn points depend only on (seed, players). Spawn point k goes to
    seat k; the tournament swaps or rotates seats over the same seed for fairness.
    """
    rng = Rng(seed * 1000003 + players)
    w, h = maze_size(rng, players)
    maze = generate_maze(rng, w, h)
    cells = [(i, j) for j in range(h) for i in range(w)]
    need = max(3, (w + h) // 3)
    chosen = None
    for attempt in range(400):
        pick = []
        for _ in range(players):
            pick.append(cells[rng.below(len(cells))])
        if len(set(pick)) < players:
            continue
        ok = True
        for a in range(players):
            d = maze.distances_from(*pick[a])
            for b in range(a + 1, players):
                straight = abs(pick[a][0] - pick[b][0]) + abs(pick[a][1] - pick[b][1])
                if d.get(pick[b], 0) < need + 1 or straight < need:
                    ok = False
        if ok:
            chosen = pick
            break
        if attempt % 100 == 99:
            need = max(2, need - 1)
    if chosen is None:
        chosen = cells[:players]
    tanks = [Tank(k, c[0] + 0.5, c[1] + 0.5, 90 * rng.below(4)) for k, c in enumerate(chosen)]
    item_rng = Rng(rng.next())
    return World(maze, tanks, item_rng)
