"""The bot side of the referee protocol.

You do not need to read this to write a bot. Your bot file only needs:

    from ricochet.bot import run

    def decide(turn):
        return {"drive": 1, "turn": 0, "fire": False}

    if __name__ == "__main__":
        run(decide)

run() reads one JSON message per line from stdin and writes one JSON reply per
tick to stdout. Never print() to stdout yourself: use sys.stderr for debugging.
"""
from __future__ import annotations

import json
import sys
import traceback

from .engine import Maze, World

SAY_MAX = 60          # characters of "say" text kept
DRAW_LINES_MAX = 4    # polylines kept from "draw"
DRAW_POINTS_MAX = 32  # points kept per polyline


class Turn:
    """Everything your bot knows on one tick.

    turn.tick     current tick (the action you return is applied on tick+1)
    turn.you      your tank id (0, 1 or 2)
    turn.me       your tank (dict: id, x, y, h, alive, cooldown, item, bullets, kills, death_tick)
    turn.tanks    all tanks, including dead ones (alive == False)
    turn.enemies  the other tanks that are still alive
    turn.bullets  all bullets and pellets in flight (dict: id, owner, x, y, vx, vy, ttl, kind, armed)
    turn.items    power-up crates on the floor (dict: id, kind, x, y)
    turn.mines    mines (dict: id, owner, x, y, arm, ttl); arm == 0 means armed
    turn.maze     the Maze object (walls, BFS helpers, collision tests)
    turn.info     the init message (players, names, params, ...)
    turn.obs      the raw observation dict
    turn.world()  a fresh World you can step() forward to simulate
    """

    __slots__ = ("tick", "you", "me", "tanks", "enemies", "bullets", "items", "mines", "maze", "info", "obs")

    def __init__(self, info, maze, obs):
        self.info = info
        self.maze = maze
        self.obs = obs
        self.tick = obs["tick"]
        self.you = info["you"]
        self.tanks = obs["tanks"]
        self.me = self.tanks[self.you]
        self.enemies = [t for t in self.tanks if t["alive"] and t["id"] != self.you]
        self.bullets = obs["bullets"]
        self.items = obs["items"]
        self.mines = obs["mines"]

    def world(self) -> World:
        return World.from_obs(self.maze, self.obs)


def _clean(action):
    """Turn whatever decide() returned into a valid reply dict."""
    out = {"drive": 0, "turn": 0, "fire": False}
    if action is None:
        return out
    if isinstance(action, (tuple, list)):
        keys = ("drive", "turn", "fire")
        action = {keys[i]: action[i] for i in range(min(3, len(action)))}
    if not isinstance(action, dict):
        return out
    for k in ("drive", "turn"):
        try:
            v = int(action.get(k, 0))
        except (TypeError, ValueError):
            v = 0
        out[k] = 1 if v > 0 else (-1 if v < 0 else 0)
    out["fire"] = bool(action.get("fire", False))
    say = action.get("say")
    if isinstance(say, str) and say:
        out["say"] = say[:SAY_MAX]
    draw = action.get("draw")
    if isinstance(draw, list):
        lines = []
        for line in draw[:DRAW_LINES_MAX]:
            pts = []
            if isinstance(line, list):
                for p in line[:DRAW_POINTS_MAX]:
                    try:
                        pts.append([round(float(p[0]), 3), round(float(p[1]), 3)])
                    except (TypeError, ValueError, IndexError):
                        pass
            if pts:
                lines.append(pts)
        if lines:
            out["draw"] = lines
    return out


def run(decide, init=None, end=None):
    """Main loop. decide(turn) -> action; init(info) once at the start; end(result) at the end."""
    stdin = sys.stdin
    stdout = sys.stdout
    info = None
    maze = None
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "init":
            info = msg
            maze = Maze.from_dict(msg["maze"])
            if init is not None:
                try:
                    init(info)
                except Exception:
                    traceback.print_exc(file=sys.stderr)
        elif kind == "tick":
            obs = msg["obs"]
            try:
                action = decide(Turn(info, maze, obs))
            except Exception:
                traceback.print_exc(file=sys.stderr)
                action = None
            reply = _clean(action)
            reply["t"] = obs["tick"]
            stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            stdout.flush()
        elif kind == "end":
            if end is not None:
                try:
                    end(msg.get("result"))
                except Exception:
                    traceback.print_exc(file=sys.stderr)
            break
