"""Ratings for a Ricochet Rumble tournament run.

    python rate.py runs/final                 writes runs/final/standings.md and standings.json
    python rate.py runs/final --boot 500      more bootstrap samples (default 300)

Method
  * 1v1: every game is a win (1), draw (0.5) or loss (0) between two bots.
  * Free-for-all (3 and 4 players, pooled): every game is split into its pairs;
    within a pair, the bot that lasted longer wins, equal survival is a draw.
    Each pair counts 2/(players-1), so every game weighs the same for each bot
    (a 3-player game gives 3 pairs of weight 1, a 4-player game 6 pairs of 2/3).
  * Each format gets a Bradley-Terry rating on the Elo scale (400 points = 10x
    stronger), with the anchor bot (normally the baseline) fixed at 0.
  * Overall = 0.6 x 1v1 rating + 0.4 x free-for-all rating.
  * 95% intervals come from resampling whole maps (with replacement).
  * Two neighbours in the table are marked tied when the 95% interval of their
    overall difference includes 0.
"""
from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path

DUEL_WEIGHT = 0.6
FFA_WEIGHT = 0.4


def bt(names, pairs, anchor):
    """Bradley-Terry by minorisation-maximisation. pairs: list of (i, j, score_i, weight)."""
    n = len(names)
    wins = [0.0] * n
    G = [[0.0] * n for _ in range(n)]
    for i, j, s, w in pairs:
        wins[i] += s * w
        wins[j] += (1 - s) * w
        G[i][j] += w
        G[j][i] += w
    # light prior: one virtual draw between every pair keeps ratings finite
    for i in range(n):
        for j in range(i + 1, n):
            wins[i] += 0.5
            wins[j] += 0.5
            G[i][j] += 1
            G[j][i] += 1
    p = [1.0] * n
    for _ in range(1000):
        new = []
        for i in range(n):
            row = G[i]
            pi = p[i]
            den = sum(row[j] / (pi + p[j]) for j in range(n) if j != i)
            new.append(wins[i] / den if den > 0 else pi)
        g = math.exp(sum(math.log(x) for x in new) / n)
        new = [x / g for x in new]
        diff = max(abs(math.log(a / b)) for a, b in zip(new, p))
        p = new
        if diff < 1e-9:
            break
    ref = p[anchor]
    return [400 * math.log10(x / ref) for x in p]


def pairs_for(games, idx, mode):
    out = []
    for g in games:
        if g["mode"] != mode:
            continue
        ids = [idx[n] for n in g["names"]]
        pl = g["placement"]
        w = 2.0 / (len(ids) - 1)
        for a in range(len(ids)):
            for b in range(a + 1, len(ids)):
                s = 1.0 if pl[a] < pl[b] else (0.0 if pl[a] > pl[b] else 0.5)
                out.append((ids[a], ids[b], s, w))
    return out


def fit(names, games, anchor):
    idx = {n: k for k, n in enumerate(names)}
    duel = bt(names, pairs_for(games, idx, "duel"), anchor)
    has_ffa = any(g["mode"] == "ffa" for g in games)
    ffa = bt(names, pairs_for(games, idx, "ffa"), anchor) if has_ffa else [0.0] * len(names)
    if has_ffa:
        overall = [DUEL_WEIGHT * d + FFA_WEIGHT * f for d, f in zip(duel, ffa)]
    else:
        overall = duel[:]
    return duel, ffa, overall


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--boot", type=int, default=300)
    ap.add_argument("--anchor", default=None, help="entry fixed at 0 (default: the entry marked anchor)")
    a = ap.parse_args()
    run = Path(a.run)
    meta = json.loads((run / "entries.json").read_text(encoding="utf-8"))
    names = [e["name"] for e in meta["entries"]]
    anchor_name = a.anchor or next((e["name"] for e in meta["entries"] if e.get("anchor")), names[0])
    anchor = names.index(anchor_name)
    games = [json.loads(line) for line in (run / "games.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    duel, ffa, overall = fit(names, games, anchor)

    # bootstrap over maps
    by_map = defaultdict(list)
    for g in games:
        by_map[(g["mode"], g["seed"])].append(g)
    keys = sorted(by_map)
    rng = random.Random(12345)
    samples = []
    for _ in range(a.boot):
        pick = [keys[rng.randrange(len(keys))] for _ in keys]
        sample = [g for k in pick for g in by_map[k]]
        samples.append(fit(names, sample, anchor)[2])

    def ci(vals):
        v = sorted(vals)
        return v[int(0.025 * (len(v) - 1))], v[int(0.975 * (len(v) - 1))]

    order = sorted(range(len(names)), key=lambda k: -overall[k])
    rows = []
    stats = {n: {"duel_pts": 0.0, "duel_n": 0, "ffa_n": 0, "ffa_wins": 0, "place": defaultdict(lambda: [0, 0]),
                 "timeouts": 0, "crashes": 0, "kills": 0, "self": 0, "ms": 0.0, "msn": 0} for n in names}
    sizes = sorted({len(g["names"]) for g in games if g["mode"] == "ffa"})
    h2h = defaultdict(lambda: [0.0, 0])
    for g in games:
        for s, n in enumerate(g["names"]):
            st = stats[n]
            st["timeouts"] += g["timeouts"][s]
            st["crashes"] += int(g["crashed"][s])
            st["kills"] += g["kills"][s]
            st["self"] += int(g["killers"][s] == s)
            st["ms"] += g["avg_ms"][s]
            st["msn"] += 1
            if g["mode"] == "duel":
                o = 1 - s
                pts = 1.0 if g["placement"][s] < g["placement"][o] else (0.0 if g["placement"][s] > g["placement"][o] else 0.5)
                st["duel_pts"] += pts
                st["duel_n"] += 1
                h2h[(n, g["names"][o])][0] += pts
                h2h[(n, g["names"][o])][1] += 1
            else:
                pl = st["place"][len(g["names"])]
                pl[0] += g["placement"][s]
                pl[1] += 1
                st["ffa_n"] += 1
                if g["placement"][s] == 1 and g["placement"].count(1) == 1:
                    st["ffa_wins"] += 1
    rank = 0
    placed = 0          # contestants ranked so far (the anchor is not ranked)
    prev = None
    for k in order:
        tied = False
        if k != anchor:
            if prev is not None:
                lo, hi = ci([s[prev] - s[k] for s in samples])
                tied = lo <= 0 <= hi
            placed += 1
            if not tied:
                rank = placed
            prev = k
        lo, hi = ci([s[k] for s in samples])
        st = stats[names[k]]
        rows.append({
            "rank": rank, "tied_with_above": tied, "name": names[k], "anchor": k == anchor,
            "overall": round(overall[k]), "ci": [round(lo), round(hi)],
            "duel": round(duel[k]), "ffa": round(ffa[k]),
            "duel_score": round(100 * st["duel_pts"] / max(1, st["duel_n"]), 1),
            "ffa_avg_place": {str(z): round(st["place"][z][0] / max(1, st["place"][z][1]), 2) for z in sizes},
            "ffa_wins": st["ffa_wins"],
            "games": st["duel_n"] + st["ffa_n"], "kills": st["kills"], "self_kills": st["self"],
            "missed_ticks": st["timeouts"], "crashes": st["crashes"],
            "avg_ms": round(st["ms"] / max(1, st["msn"]), 1),
        })
    (run / "standings.json").write_text(json.dumps({"rows": rows, "anchor": anchor_name}, indent=2), encoding="utf-8")

    md = [f"# Ricochet Rumble standings\n",
          f"{len(games)} games. Ratings on the Elo scale; {anchor_name} = 0. "
          f"Overall = {DUEL_WEIGHT:.0%} 1v1 + {FFA_WEIGHT:.0%} free-for-all (FFA: "
          f"{' and '.join(f'{z}-player' for z in sizes) or 'none played'}). "
          f"'=' marks a statistical tie with the row above.\n",
          "| Rank | Bot | Overall | 95% interval | 1v1 | FFA | 1v1 score | "
          + "".join(f"{z}p avg place | " for z in sizes)
          + "FFA wins | Kills | Self-kills | Missed ticks | Crashes | Avg ms |",
          "|---:|---|---:|---|---:|---:|---:|" + "---:|" * len(sizes) + "---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        rk = ("=" if r["tied_with_above"] else "") + str(r["rank"])
        if r["anchor"]:
            rk = "anchor"
        places = "".join(f"{r['ffa_avg_place'][str(z)]} | " for z in sizes)
        md.append(f"| {rk} | {r['name']} | {r['overall']} | {r['ci'][0]} to {r['ci'][1]} | {r['duel']} | {r['ffa']} | "
                  f"{r['duel_score']}% | {places}{r['ffa_wins']} | {r['kills']} | {r['self_kills']} | "
                  f"{r['missed_ticks']} | {r['crashes']} | {r['avg_ms']} |")
    md.append("\n## 1v1 head to head (row's score against column, %)\n")
    ordered = [names[k] for k in order]
    md.append("| | " + " | ".join(ordered) + " |")
    md.append("|---|" + "---:|" * len(ordered))
    for n in ordered:
        cells = []
        for m in ordered:
            if n == m:
                cells.append("")
            else:
                pts, cnt = h2h[(n, m)]
                cells.append(f"{100 * pts / cnt:.0f}" if cnt else "")
        md.append(f"| {n} | " + " | ".join(cells) + " |")
    (run / "standings.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    main()
