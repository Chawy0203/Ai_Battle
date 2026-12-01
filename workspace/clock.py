"""Contest clock.

    python clock.py        start the clock (first run) or show the time used

The clock starts the first time you run this file or arena.py. The organizer
also keeps the official time; this is so you can see it too.
"""
import sys
import time
from pathlib import Path

EARLIEST_MIN = 30   # you may hand in from minute 30
TARGET_MIN = 45     # planned length
HARD_MIN = 60       # whatever is in submission/bot.py at minute 60 is final

START_FILE = Path(__file__).resolve().parent / ".clock_start"


def started():
    return START_FILE.exists()


def start():
    if not started():
        START_FILE.write_text(str(time.time()), encoding="utf-8")


def minutes_used():
    if not started():
        return None
    try:
        return (time.time() - float(START_FILE.read_text(encoding="utf-8").strip())) / 60.0
    except (OSError, ValueError):
        return None


def status_line():
    m = minutes_used()
    if m is None:
        return "Clock not started (run: python clock.py)"
    mm, ss = int(m), int((m - int(m)) * 60)
    if m < EARLIEST_MIN:
        note = f"handing in allowed from {EARLIEST_MIN}:00"
    elif m < HARD_MIN:
        note = f"handing in allowed; hard stop at {HARD_MIN}:00"
    else:
        note = "TIME IS UP: submission/bot.py is final"
    return f"Clock {mm:02d}:{ss:02d} used of {TARGET_MIN}:00 planned ({note})"


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "reset-organizer-only":
        START_FILE.unlink(missing_ok=True)
        print("Clock reset.")
    else:
        start()
        print(status_line())
