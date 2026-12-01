"""Rookie: a weak reference bot.

Chases the nearest enemy along the maze and shoots in a straight line when it
has a clear view. Never dodges, never plans a bounce, ignores power-ups.
"""
import math

from ricochet.bot import run
from ricochet.engine import heading_to, turn_toward


def cell(t):
    return int(t["x"]), int(t["y"])


def decide(turn):
    me = turn.me
    if not turn.enemies:
        return {"drive": 0, "turn": 0, "fire": False}
    enemy = min(turn.enemies, key=lambda e: math.hypot(e["x"] - me["x"], e["y"] - me["y"]))
    if turn.maze.clear_line(me["x"], me["y"], enemy["x"], enemy["y"]):
        want = heading_to(me["x"], me["y"], enemy["x"], enemy["y"])
        steer = turn_toward(me["h"], want)
        return {"drive": 0, "turn": steer, "fire": steer == 0}
    # Walk the maze toward the enemy: step to the neighbouring cell closest to it.
    dist = turn.maze.distances_from(*cell(enemy))
    here = cell(me)
    best = min(turn.maze.neighbors(*here), key=lambda c: dist.get(c, 999), default=here)
    tx, ty = best[0] + 0.5, best[1] + 0.5
    want = heading_to(me["x"], me["y"], tx, ty)
    steer = turn_toward(me["h"], want)
    off = abs((want - me["h"] + 180) % 360 - 180)
    return {"drive": 1 if off <= 30 else 0, "turn": steer, "fire": False}


if __name__ == "__main__":
    run(decide)
