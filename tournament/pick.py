"""Pick replays for the video by a fixed rule.

    python pick.py runs/final --pair "GPT" "Claude"      typical 1v1 game of a pair
    python pick.py runs/final --group "GPT" "Claude" "DeepSeek"          typical 3-player game of that group
    python pick.py runs/final --group "GPT" "Claude" "DeepSeek" "Gemini"   typical 4-player game of that group
    python pick.py runs/final --highlights               notable games (labelled as highlights)
    python pick.py runs/final --page <replay.json.gz>    a page for any other replay of the run

An AI's own test games (for bloopers), in its contest folder, with its colour:
    python pick.py C:/Users/Administrator/RR-contest/gpt/workspace --page replays/v9-vs-v4_seed432.json
        --color v9=GPT v4=GPT --out ../footage/gpt

Rule for "typical": among the pair's (or group's) games, take the most common
winner, then the game whose length is closest to the median length of that
winner's wins. Ties go to the lowest seed. This is the replay you show as
"how this matchup usually goes"; highlights must be labelled as highlights.
Every chosen game is also written as an .html page in <run>/picked/ that you
can open and record.

Pages made here give each contestant the same tank colour in every game (see
TEAM_COLORS), so viewers can follow one AI through the whole video. The plain
workspace viewer colours tanks by seat instead; it is part of the contestants'
package and stays unchanged.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "workspace"))

from ricochet.referee import load_replay, replay_html  # noqa: E402

# Display name (any case) -> (main colour, dark outline). Keep these the same
# on name cards, thumbnails and graphics. Names not listed get a spare colour.
TEAM_COLORS = {
    "claude": ("#ef5b45", "#a93524"),    # red-orange
    "gpt": ("#36c27a", "#208552"),       # green
    "deepseek": ("#3d8bfd", "#1f5fc4"),  # blue
    "gemini": ("#a46cf5", "#6c3fc0"),    # purple
    "baseline": ("#aeb5c2", "#5d6577"),  # neutral grey: the 0 line, not a contestant
    "rookie": ("#d9c7a0", "#8c7748"),    # sand
}
SPARE_COLORS = [("#3fc6c6", "#1f8282"), ("#e86fb0", "#a3366f"), ("#cfd65a", "#858b1f"), ("#f0f0f0", "#8a8a8a")]
ALIASES = {}    # --color: a name in the replay (e.g. "me", "v9") -> contestant whose colour it gets
OUT_DIR = None  # --out: where pages go (default <run>/picked)


def seat_colors(names):
    used, main, dark = set(), [], []
    spare = iter(SPARE_COLORS)
    for name in names:
        c = TEAM_COLORS.get(ALIASES.get(name.lower(), name).lower())
        if c is None or c in used:  # unknown name, or the same bot twice in one game
            c = next(c2 for c2 in spare if c2 not in used)
        used.add(c)
        main.append(c[0])
        dark.append(c[1])
    return main, dark


def page_html(replay):
    """The workspace viewer page for this replay, with tank colours set by contestant."""
    page = replay_html(replay)
    main, dark = seat_colors(replay["names"])
    for const, vals in (("COLORS", main), ("DARK", dark)):
        page, n = re.subn(r"const %s = \[[^\]]*\];" % const,
                          "const %s = %s;" % (const, json.dumps(vals)), page, count=1)
        if n != 1:
            sys.exit(f"viewer.html changed: could not find its {const} line")
    return page


def winner(g):
    best = min(g["placement"])
    w = [n for n, p in zip(g["names"], g["placement"]) if p == best]
    return w[0] if len(w) == 1 else "draw"


def write_page(run, src):
    src = Path(src)
    for cand in (src, run / src, run / "replays" / src.name):
        if cand.exists():
            src = cand
            break
    else:
        sys.exit(f"Replay not found: {src}")
    replay = load_replay(src)
    out = (OUT_DIR or run / "picked") / (src.name.replace(".json.gz", "").replace(".json", "") + ".html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page_html(replay), encoding="utf-8")
    colors = ", ".join(f"{n} {c}" for n, c in zip(replay["names"], seat_colors(replay["names"])[0]))
    print(f"  page: {out}  ({colors})")


def write_html(run, g):
    if not g.get("replay"):
        print("  (no replay was saved for this game)")
        return
    write_page(run, run / "replays" / g["replay"])


def typical(run, games, members, mode):
    sel = [g for g in games if g["mode"] == mode and sorted(g["names"]) == sorted(members)]
    if not sel:
        sys.exit("No games found for " + ", ".join(members))
    counts = Counter(winner(g) for g in sel)
    top, n = counts.most_common(1)[0]
    wins = sorted((g for g in sel if winner(g) == top), key=lambda g: g["ticks"])
    median = wins[len(wins) // 2]["ticks"]
    g = min(wins, key=lambda g: (abs(g["ticks"] - median), g["seed"]))
    print(f"{' vs '.join(members)}: {len(sel)} games, results {dict(counts)}")
    print(f"  typical game: seed {g['seed']}, seats {g['names']}, winner {top}, {g['ticks'] / 20:.1f}s")
    write_html(run, g)


def highlights(run, games):
    def show(title, g):
        print(f"{title}: {g['mode']} seed {g['seed']} {g['names']} placement {g['placement']} "
              f"({g['ticks'] / 20:.1f}s)")
        write_html(run, g)
    print("HIGHLIGHTS (label these as highlights in the video, not as typical games)")
    show("Longest game", max(games, key=lambda g: g["ticks"]))
    selfs = [g for g in games if any(k == s for s, k in enumerate(g["killers"]))]
    if selfs:
        show("A self-destruct", min(selfs, key=lambda g: g["seed"]))
    for size in sorted({len(g["names"]) for g in games if g["mode"] == "ffa"}):
        multi = [g for g in games if g["mode"] == "ffa" and len(g["names"]) == size and max(g["kills"]) >= 2]
        if multi:
            best = max(max(g["kills"]) for g in multi)
            top = [g for g in multi if max(g["kills"]) == best]
            label = {2: "double", 3: "triple"}.get(best, f"{best}x")
            show(f"A {label} kill ({size}-player)", min(top, key=lambda g: g["ticks"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--pair", nargs=2)
    ap.add_argument("--group", "--trio", nargs="+", dest="group")
    ap.add_argument("--highlights", action="store_true")
    ap.add_argument("--page", nargs="+", metavar="REPLAY", help="make pages for these replay files")
    ap.add_argument("--color", nargs="+", default=[], metavar="NAME=CONTESTANT",
                    help='give a replay name a contestant colour, e.g. me=GPT v9=GPT')
    ap.add_argument("--out", help="folder for the pages (default <run>/picked)")
    a = ap.parse_args()
    run = Path(a.run)
    global OUT_DIR
    OUT_DIR = Path(a.out) if a.out else None
    for pair in a.color:
        name, _, who = pair.partition("=")
        if not who or who.lower() not in TEAM_COLORS:
            sys.exit(f"--color needs NAME=CONTESTANT with one of {', '.join(TEAM_COLORS)}: {pair}")
        ALIASES[name.lower()] = who
    games = []
    if a.pair or a.group or a.highlights:
        games = [json.loads(x) for x in (run / "games.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    if a.pair:
        typical(run, games, a.pair, "duel")
    if a.group:
        if len(a.group) not in (3, 4):
            sys.exit("--group needs 3 or 4 names")
        typical(run, games, a.group, "ffa")
    if a.highlights:
        highlights(run, games)
    for src in a.page or []:
        print(src)
        write_page(run, src)


if __name__ == "__main__":
    main()
