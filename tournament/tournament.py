"""Official Ricochet Rumble tournament: every bot against every other bot.

    python tournament.py run entries.json --out runs/final --jobs 4
    python tournament.py plan entries.json            show how many games it would play

Schedule (fixed by the seed base, so the run can be rebuilt exactly):
  * 1v1: every pair plays every duel map twice, swapping spawn points;
  * free-for-all: for each group size in ffa_sizes (default 3 and 4), every group of
    that size plays every free-for-all map once per seat rotation (3 or 4 times).
Results are appended to <out>/games.jsonl as games finish, so an interrupted run
resumes where it stopped. Replays go to <out>/replays/ as .json.gz.

Timing is wall-clock, so do not overload the machine: keep --jobs at or below
(physical CPU cores / 4). Then run rate.py on the output folder.
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parent / "workspace"
sys.path.insert(0, str(WORKSPACE))

from ricochet.referee import run_game, save_replay  # noqa: E402

SHORT = {"baseline": WORKSPACE / "bots" / "baseline.py", "rookie": WORKSPACE / "bots" / "rookie.py"}


def load_entries(path):
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = []
    for e in data["entries"]:
        p = SHORT.get(e["path"]) or (path.parent / e["path"]).resolve()
        if Path(p).is_dir():
            p = Path(p) / "bot.py"
        if not Path(p).exists():
            sys.exit(f"Bot file not found for {e['name']}: {p}")
        entries.append({"name": e["name"], "path": str(p), "anchor": bool(e.get("anchor", False))})
    cfg = {
        "duel_maps": data.get("duel_maps", 40),
        "ffa_maps": data.get("ffa_maps", 12),
        "seed_base": data.get("seed_base", 20260000),
        "ffa_sizes": [int(s) for s in data.get("ffa_sizes", [3, 4])],
    }
    if any(s not in (3, 4) for s in cfg["ffa_sizes"]):
        sys.exit("ffa_sizes may only contain 3 and 4")
    names = [e["name"] for e in entries]
    if len(set(names)) != len(names):
        sys.exit("Entry names must be unique")
    return entries, cfg


def schedule(entries, cfg):
    games = []
    idx = range(len(entries))
    for a, b in itertools.combinations(idx, 2):
        for m in range(cfg["duel_maps"]):
            seed = cfg["seed_base"] + m
            games.append(("duel", seed, (a, b)))
            games.append(("duel", seed, (b, a)))
    for size in cfg["ffa_sizes"]:
        if len(entries) < size:
            continue
        for group in itertools.combinations(idx, size):
            for m in range(cfg["ffa_maps"]):
                seed = cfg["seed_base"] + 5000 + m
                for r in range(size):
                    games.append(("ffa", seed, tuple(group[(i + r) % size] for i in range(size))))
    return games


def key_of(mode, seed, names):
    return f"{mode}|{seed}|{'|'.join(names)}"


def _play(job):
    mode, seed, paths, names, replay_path = job
    t0 = time.time()
    result, replay = run_game(paths, names, seed, record=replay_path is not None)
    if replay_path:
        save_replay(replay, replay_path)
    result["mode"] = mode
    result["wall_s"] = round(time.time() - t0, 2)
    result["replay"] = replay_path and str(Path(replay_path).name)
    return result


def cmd_plan(a):
    entries, cfg = load_entries(a.entries)
    games = schedule(entries, cfg)
    duel = sum(1 for g in games if g[0] == "duel")
    print(f"{len(entries)} entries: {', '.join(e['name'] for e in entries)}")
    print(f"1v1: {duel} games ({cfg['duel_maps']} maps x 2 sides per pair)")
    for size in cfg["ffa_sizes"]:
        n = sum(1 for g in games if g[0] == "ffa" and len(g[2]) == size)
        print(f"{size}-player: {n} games ({cfg['ffa_maps']} maps x {size} rotations per group of {size})")
    print(f"Total {len(games)} games. Wall time depends on the bots: time a small trial run first.")


def cmd_run(a):
    entries, cfg = load_entries(a.entries)
    out = Path(a.out)
    (out / "replays").mkdir(parents=True, exist_ok=True)
    (out / "entries.json").write_text(json.dumps({"entries": entries, **cfg}, indent=2), encoding="utf-8")
    log = out / "games.jsonl"
    done = set()
    if log.exists():
        for line in log.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                done.add(key_of(r["mode"], r["seed"], r["names"]))
    jobs = []
    for mode, seed, seats in schedule(entries, cfg):
        names = [entries[i]["name"] for i in seats]
        if key_of(mode, seed, names) in done:
            continue
        rp = None if a.no_replays else str(out / "replays" / f"{mode}_{seed}_{'_'.join(map(str, seats))}.json.gz")
        jobs.append((mode, seed, [entries[i]["path"] for i in seats], names, rp))
    print(f"{len(done)} games already done, {len(jobs)} to play, {a.jobs} at a time")
    t0 = time.time()
    with open(log, "a", encoding="utf-8") as f, ProcessPoolExecutor(max_workers=a.jobs) as ex:
        futs = [ex.submit(_play, j) for j in jobs]
        for n, fut in enumerate(as_completed(futs), 1):
            f.write(json.dumps(fut.result(), separators=(",", ":")) + "\n")
            f.flush()
            if n % 50 == 0 or n == len(jobs):
                rate = (time.time() - t0) / n
                print(f"  {n}/{len(jobs)} games, about {rate * (len(jobs) - n) / 60:.0f} min left", flush=True)
    print(f"Done. Now run: python rate.py {out}")


def main():
    p = argparse.ArgumentParser(description="Ricochet Rumble tournament")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("plan")
    c.add_argument("entries")
    c.set_defaults(fn=cmd_plan)
    c = sub.add_parser("run")
    c.add_argument("entries")
    c.add_argument("--out", required=True)
    c.add_argument("--jobs", type=int, default=2)
    c.add_argument("--no-replays", action="store_true")
    c.set_defaults(fn=cmd_run)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
