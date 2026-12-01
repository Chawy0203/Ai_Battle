"""Starter bot for Ricochet Rumble. Replace this with your own.

It turns toward an enemy it can see in a straight line and shoots; otherwise it
wanders. It does not dodge and does not use bounces, so it is weak.

Run a game:      python arena.py play me rookie
Useful helpers:  ricochet/engine.py (World.step, predict_bullets, shot_path,
                 tank_move, Maze.distances_from, Maze.clear_line, heading_to, turn_toward)
"""
from ricochet.bot import run
from ricochet.engine import heading_to, turn_toward


def decide(turn):
    me = turn.me
    for enemy in turn.enemies:
        if turn.maze.clear_line(me["x"], me["y"], enemy["x"], enemy["y"]):
            want = heading_to(me["x"], me["y"], enemy["x"], enemy["y"])
            steer = turn_toward(me["h"], want)
            return {"drive": 0, "turn": steer, "fire": steer == 0, "say": "I see you!"}
    # Nobody in sight: drive forward, turning every so often.
    steer = 1 if (turn.tick // 40) % 3 == 0 else 0
    return {"drive": 1, "turn": steer, "fire": False}


if __name__ == "__main__":
    run(decide)
