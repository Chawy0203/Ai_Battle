"""Local arena for Ricochet Rumble: play games, compare bots, open replays.

    python arena.py check                         sanity-check your setup and submission/bot.py
    python arena.py play me baseline              one 1v1 game, saves a replay you can open
    python arena.py play me baseline rookie       one 3-player game (give 4 bots for a 4-player game)
    python arena.py vs me baseline --games 40     many 1v1 games, seats swapped, summary
    python arena.py ffa me baseline rookie --games 30   many 3-player games, seats rotated
    python arena.py ffa me baseline rookie baseline --games 40   many 4-player games
    python arena.py view replays/<file>.json      turn a saved replay into an HTML page

Bot names: me (= submission/bot.py), baseline, rookie, or any path to a .py file.
Options: --seed N (first map seed), --jobs N (games in parallel, default 2),
         --save-losses (vs/ffa: keep replays of games you lost)
This is the same referee the official tournament uses.
"""
from __future__ import annotations

import argparse
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import clock  # noqa: E402
from ricochet.referee import replay_html, run_game, save_replay, load_replay  # noqa: E402

SHORT = {
    "me": "submission/bot.py",
    "submission": "submission/bot.py",
    "baseline": "bots/baseline.py",
    "rookie": "bots/rookie.py",
}


def resolve(name):
    p = ROOT / SHORT[name] if name in SHORT else Path(name)
    if p.is_dir():
        p = p / "bot.py"
    if not p.exists():
        sys.exit(f"Bot not found: {name} ({p})")
    return str(p.resolve())


def label(name):
    if name in SHORT:
        return name
    p = Path(name)
    return p.parent.name if p.name == "bot.py" else p.stem


def _game(args):
    paths, names, seed, record = args
    result, replay = run_game(paths, names, seed, record=record)
    return result, replay


def cmd_check(a):
    ok = True
    print(f"Python {sys.version.split()[0]}", "OK" if sys.version_info >= (3, 10) else "(3.10+ needed)")
    ok &= sys.version_info >= (3, 10)
    me = resolve("me")
    t0 = time.time()
    result, _ = run_game([me, resolve("rookie")], ["me", "rookie"], seed=a.seed or 7, record=False, quiet=False)
    dt = time.time() - t0
    place = result["placement"]
    outcome = "won" if place[0] < place[1] else ("lost" if place[0] > place[1] else "drew")
    print(f"Test game vs rookie: you {outcome} in {result['ticks']} ticks ({dt:.1f}s wall time)")
    print(f"Your bot: avg {result['avg_ms'][0]} ms/tick, max {result['max_ms'][0]} ms, "
          f"timeouts {result['timeouts'][0]}, bank left {result['bank_left_ms'][0]} ms")
    if result["crashed"][0]:
        print("Your bot CRASHED or exited early: see the stderr lines above.")
        ok = False
    elif result["timeouts"][0]:
        print("Warning: your bot missed some ticks (late replies count as 'do nothing').")
    print("Check passed." if ok else "Check FAILED.")
    print(clock.status_line())


def cmd_play(a):
    names = [label(b) for b in a.bots]
    paths = [resolve(b) for b in a.bots]
    if len(paths) not in (2, 3, 4):
        sys.exit("play needs 2, 3 or 4 bots")
    seed = a.seed if a.seed is not None else int(time.time()) % 100000
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    result, replay = run_game(paths, names, seed, record=True, log_dir=log_dir, quiet=False)
    out = Path(a.out) if a.out else ROOT / "replays" / f"{'-vs-'.join(names)}_seed{seed}"
    out.parent.mkdir(parents=True, exist_ok=True)
    save_replay(replay, out.with_suffix(".json"))
    out.with_suffix(".html").write_text(replay_html(replay), encoding="utf-8")
    print(f"Seed {seed}, {result['ticks']} ticks ({result['ticks'] / 20:.1f}s of game time)")
    order = sorted(range(len(names)), key=lambda k: result["placement"][k])
    for k in order:
        dt = result["death_ticks"][k]
        fate = "survived" if dt is None else f"destroyed at tick {dt} by " + (
            "itself" if result["killers"][k] == k else names[result["killers"][k]]
            if result["killers"][k] is not None else "?")
        print(f"  #{result['placement'][k]} seat {k} {names[k]:<12} {fate}; kills {result['kills'][k]}; "
              f"avg {result['avg_ms'][k]} ms, max {result['max_ms'][k]} ms, timeouts {result['timeouts'][k]}")
    print(f"Replay: {out.with_suffix('.html')}  (open it in a browser)")
    print(f"Bot stderr logs: {log_dir}")
    print(clock.status_line())


def _series(a, n_players):
    names = [label(b) for b in a.bots]
    paths = [resolve(b) for b in a.bots]
    if n_players is None:
        n_players = len(paths)
        if n_players not in (3, 4):
            sys.exit("ffa needs 3 or 4 bots")
    if len(paths) != n_players:
        sys.exit(f"needs exactly {n_players} bots")
    base = a.seed if a.seed is not None else 1000
    jobs = []
    for g in range(a.games):
        seed = base + g // n_players
        shift = g % n_players
        seats = [(i + shift) % n_players for i in range(n_players)]   # seats[s] = which bot sits in seat s
        jobs.append((seed, seats))
    tasks = [([paths[b] for b in seats], [names[b] for b in seats], seed, a.save_losses) for seed, seats in jobs]
    results = []
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        for (seed, seats), (res, rep) in zip(jobs, ex.map(_game, tasks)):
            place = [None] * n_players
            for s, b in enumerate(seats):
                place[b] = res["placement"][s]
            results.append((seed, seats, res, place))
            if a.save_losses and place[0] > min(place):
                out = ROOT / "replays" / "losses" / f"{'-'.join(res['names'])}_seed{seed}"
                save_replay(rep, out.with_suffix(".json"))
                out.with_suffix(".html").write_text(replay_html(rep), encoding="utf-8")
            done = len(results)
            if done % max(1, a.games // 10) == 0 or done == a.games:
                print(f"  {done}/{a.games} games", flush=True)
    dt = time.time() - t0
    return names, results, dt


def cmd_vs(a):
    names, results, dt = _series(a, 2)
    w = d = l = 0
    timeouts = [0, 0]
    crashes = [0, 0]
    ticks = 0
    for seed, seats, res, place in results:
        if place[0] < place[1]:
            w += 1
        elif place[0] > place[1]:
            l += 1
        else:
            d += 1
        for s, b in enumerate(seats):
            timeouts[b] += res["timeouts"][s]
            crashes[b] += res["crashed"][s]
        ticks += res["ticks"]
    n = len(results)
    print(f"\n{names[0]} vs {names[1]}: {w} wins, {d} draws, {l} losses over {n} games "
          f"(score {100 * (w + d / 2) / n:.1f}%)")
    print(f"Average game {ticks / n / 20:.1f}s of game time; wall time {dt:.0f}s")
    for b in range(2):
        print(f"  {names[b]}: missed ticks {timeouts[b]}, crashes {crashes[b]}")
    print(clock.status_line())


def cmd_ffa(a):
    names, results, dt = _series(a, None)
    n = len(names)
    places = [[] for _ in range(n)]
    wins = [0] * n
    for seed, seats, res, place in results:
        for b in range(n):
            places[b].append(place[b])
            if place[b] == 1 and place.count(1) == 1:
                wins[b] += 1
    print(f"\n{n}-player games: {len(results)} (wall time {dt:.0f}s)")
    for b in range(n):
        avg = sum(places[b]) / len(places[b])
        print(f"  {names[b]:<12} average place {avg:.2f}, outright wins {wins[b]}")
    print(clock.status_line())


def cmd_view(a):
    rep = load_replay(a.replay)
    out = Path(a.replay)
    out = out.with_name(out.name.replace(".json.gz", "").replace(".json", "") + ".html")
    out.write_text(replay_html(rep), encoding="utf-8")
    print(f"Wrote {out}")


def main():
    clock.start()
    p = argparse.ArgumentParser(description="Ricochet Rumble local arena")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--seed", type=int)
    c.set_defaults(fn=cmd_check)
    c = sub.add_parser("play")
    c.add_argument("bots", nargs="+")
    c.add_argument("--seed", type=int)
    c.add_argument("--out")
    c.set_defaults(fn=cmd_play)
    for name, fn, n in (("vs", cmd_vs, 2), ("ffa", cmd_ffa, 3)):
        c = sub.add_parser(name)
        c.add_argument("bots", nargs=2 if n == 2 else "+")
        c.add_argument("--games", type=int, default=20 if n == 2 else 16)
        c.add_argument("--seed", type=int)
        c.add_argument("--jobs", type=int, default=2)
        c.add_argument("--save-losses", action="store_true")
        c.set_defaults(fn=fn)
    c = sub.add_parser("view")
    c.add_argument("replay")
    c.set_defaults(fn=cmd_view)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
