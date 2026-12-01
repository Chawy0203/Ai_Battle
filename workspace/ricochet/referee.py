"""Referee: runs one game between bot programs and records a replay.

Each bot is its own Python process. Every tick the referee sends all living bots
the same observation at the same moment, waits for their replies, then steps the
engine. Timing is wall-clock, measured from when the observation is sent to when
the reply line arrives.

Time rules (see RULES.md):
  * every tick a bot has TICK_MS for free;
  * time beyond that is taken from a per-round bank of BANK_MS;
  * no single reply may take longer than CAP_MS;
  * the first tick also gets INIT_MS extra (for loading and precomputation);
  * a late or missing reply means "do nothing" for that tick, the game goes on.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from . import engine
from .engine import new_game

TICK_MS = 20.0
BANK_MS = 2000.0
CAP_MS = 250.0
INIT_MS = 2000.0

ROOT = Path(__file__).resolve().parent.parent   # the workspace folder (contains ricochet/)

PARAMS = {k: getattr(engine, k) for k in (
    "TPS", "MAX_TICKS", "GRACE_TICKS", "TANK_R", "TANK_SPEED", "TANK_BACK_SPEED", "TURN_STEP",
    "BULLET_SPEED", "BULLET_R", "BULLET_LIFE", "MAX_BULLETS", "FIRE_COOLDOWN", "WALL_HALF", "SUBSTEPS",
    "ITEM_FIRST", "ITEM_EVERY", "ITEM_MAX", "ITEM_PICK_R", "SCATTER_OFFSETS", "SCATTER_SPEED",
    "SCATTER_LIFE", "LASER_LENGTH", "LASER_BOUNCES", "MINE_ARM", "MINE_LIFE", "MINE_TRIGGER", "MINE_BLAST",
)}
PARAMS["SCATTER_OFFSETS"] = list(PARAMS["SCATTER_OFFSETS"])
TIME_RULES = {"TICK_MS": TICK_MS, "BANK_MS": BANK_MS, "CAP_MS": CAP_MS, "INIT_MS": INIT_MS}


class BotProcess:
    """One running bot. Lines from its stdout are timestamped by a reader thread."""

    def __init__(self, path, err_log=None):
        self.path = Path(path).resolve()
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(
            [sys.executable, "-u", str(self.path)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=str(self.path.parent), env=env, bufsize=1,
            text=True, encoding="utf-8", errors="replace", **kwargs)
        self.lines = queue.Queue()
        self.err_tail = deque(maxlen=60)
        self.err_log = open(err_log, "w", encoding="utf-8") if err_log else None
        self.dead = False
        threading.Thread(target=self._read_out, daemon=True).start()
        threading.Thread(target=self._read_err, daemon=True).start()

    def _read_out(self):
        try:
            for line in self.proc.stdout:
                self.lines.put((time.perf_counter(), line))
        except (OSError, ValueError):
            pass
        self.lines.put((time.perf_counter(), None))

    def _read_err(self):
        try:
            for line in self.proc.stderr:
                self.err_tail.append(line.rstrip("\n"))
                if self.err_log:
                    self.err_log.write(line)
        except (OSError, ValueError):
            pass

    def send(self, text):
        if self.dead:
            return
        try:
            self.proc.stdin.write(text + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            self.dead = True

    def wait_reply(self, tick, t0, deadline):
        """Reply dict for `tick` and its arrival time, or (None, None) if it missed the deadline.

        Lines are timestamped when they arrive, so a reply that came in time counts
        even if the referee only looks at it later (while it was waiting on another bot).
        """
        while True:
            if self.dead:
                return None, None
            remaining = deadline - time.perf_counter()
            try:
                if remaining > 0:
                    at, line = self.lines.get(timeout=remaining)
                else:
                    at, line = self.lines.get_nowait()
            except queue.Empty:
                return None, None
            if line is None:
                self.dead = True
                return None, None
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("t") == tick and at >= t0:
                if at > deadline:
                    return None, None      # arrived too late: ignored
                return msg, at

    def close(self):
        try:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait(timeout=5)
        except Exception:
            pass
        for s in (self.proc.stdin, self.proc.stdout, self.proc.stderr):
            try:
                s.close()
            except Exception:
                pass
        if self.err_log:
            self.err_log.close()


def _r(v):
    return round(v, 3)


def _frame(world, notes):
    f = {
        "t": world.tick,
        "k": [[_r(t.x), _r(t.y), t.h, int(t.alive), t.item] for t in world.tanks],
        "b": [[b.id, _r(b.x), _r(b.y), 1 if b.kind == "pellet" else 0, b.owner] for b in world.bullets],
        "i": [[i.id, i.kind, i.x, i.y] for i in world.items],
        "m": [[m.id, m.owner, _r(m.x), _r(m.y), int(m.arm == 0)] for m in world.mines],
    }
    ev = [e for e in world.events if e["type"] in ("kill", "fire", "pickup", "explode", "spawn")]
    if ev:
        f["e"] = ev
    if notes:
        f["n"] = notes
    return f


def run_game(bot_paths, names=None, seed=1, record=True, log_dir=None, quiet=True):
    """Play one round. Returns (result dict, replay dict or None)."""
    n = len(bot_paths)
    names = list(names or [Path(p).stem for p in bot_paths])
    world = new_game(seed, n)
    bots = []
    try:
        for k, p in enumerate(bot_paths):
            log = Path(log_dir) / f"seat{k}_{names[k]}.stderr.txt" if log_dir else None
            bots.append(BotProcess(p, log))
        maze_d = world.maze.to_dict()
        for k, b in enumerate(bots):
            b.send(json.dumps({"type": "init", "you": k, "players": n, "names": names, "maze": maze_d,
                               "params": PARAMS, "time": TIME_RULES}, separators=(",", ":")))
        bank = [BANK_MS] * n
        stats = [{"timeouts": 0, "max_ms": 0.0, "total_ms": 0.0, "replies": 0, "crashed": False}
                 for _ in range(n)]
        frames = [_frame(world, None)] if record else None
        first = True
        while not world.over:
            obs = world.observe()
            msg = json.dumps({"type": "tick", "obs": obs}, separators=(",", ":"))
            live = [k for k in range(n) if world.tanks[k].alive]
            t0 = time.perf_counter()
            for k in live:
                bots[k].send(msg)
            actions = {}
            notes = {}
            for k in live:
                extra = INIT_MS if first else 0.0
                allow = min(TICK_MS + bank[k], CAP_MS) + extra
                reply, at = bots[k].wait_reply(obs["tick"], t0, t0 + allow / 1000.0)
                st = stats[k]
                if reply is None:
                    used = allow
                    st["timeouts"] += 1
                    if bots[k].dead:
                        st["crashed"] = True
                else:
                    used = (at - t0) * 1000.0
                    st["replies"] += 1
                    actions[k] = (reply.get("drive", 0), reply.get("turn", 0), reply.get("fire", False))
                    note = {}
                    if isinstance(reply.get("say"), str) and reply["say"]:
                        note["say"] = reply["say"][:60]
                    if isinstance(reply.get("draw"), list) and reply["draw"]:
                        note["draw"] = reply["draw"][:4]
                    if note:
                        notes[str(k)] = note
                if not extra:          # the first tick (start-up) is not counted in the stats
                    st["max_ms"] = max(st["max_ms"], used)
                    st["total_ms"] += used
                bank[k] = max(0.0, bank[k] - max(0.0, used - extra - TICK_MS))
            first = False
            world.step(actions)
            if record:
                frames.append(_frame(world, notes))
        placement = world.placement()
        result = {
            "seed": seed,
            "players": n,
            "names": names,
            "placement": placement,
            "death_ticks": [t.death_tick for t in world.tanks],
            "killers": [t.killer for t in world.tanks],
            "kills": [t.kills for t in world.tanks],
            "ticks": world.tick,
            "timeouts": [s["timeouts"] for s in stats],
            "crashed": [s["crashed"] for s in stats],
            "max_ms": [round(s["max_ms"], 1) for s in stats],
            "avg_ms": [round(s["total_ms"] / max(1, s["replies"] + s["timeouts"] - 1), 2) for s in stats],
            "bank_left_ms": [round(b, 1) for b in bank],
        }
        for k, b in enumerate(bots):
            b.send(json.dumps({"type": "end", "result": result}))
        replay = None
        if record:
            replay = {
                "format": "ricochet-replay-1",
                "game": "Ricochet Rumble",
                "seed": seed,
                "players": n,
                "names": names,
                "maze": maze_d,
                "params": PARAMS,
                "frames": frames,
                "result": result,
            }
        if not quiet:
            for k, b in enumerate(bots):
                if b.err_tail:
                    print(f"--- last stderr lines of seat {k} ({names[k]}) ---", file=sys.stderr)
                    for line in list(b.err_tail)[-15:]:
                        print("   " + line, file=sys.stderr)
        return result, replay
    finally:
        for b in bots:
            b.close()


def save_replay(replay, path):
    """Write a replay as .json (or .json.gz)."""
    import gzip
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(replay, separators=(",", ":"))
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8") as f:
            f.write(data)
    else:
        path.write_text(data, encoding="utf-8")


def load_replay(path):
    import gzip
    path = Path(path)
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(path.read_text(encoding="utf-8"))


def replay_html(replay, viewer_path=None):
    """The viewer page with this replay embedded, so it opens with a double-click."""
    viewer_path = Path(viewer_path or ROOT / "viewer.html")
    page = viewer_path.read_text(encoding="utf-8")
    data = json.dumps(replay, separators=(",", ":")).replace("</", "<\\/")
    marker = '<script id="replay-data" type="application/json">null</script>'
    if marker not in page:
        raise RuntimeError("viewer.html is missing the replay-data marker")
    return page.replace(marker, '<script id="replay-data" type="application/json">' + data + "</script>")
