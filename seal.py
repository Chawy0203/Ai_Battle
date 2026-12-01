"""Collect and seal a contestant's entry when their time is up.

    python seal.py <contestant folder> <display name>

Copies <folder>/workspace/submission/bot.py (or <folder>/submission/bot.py) to
bots/<name>.py and the contestant's NOTES.md to bots/<name>_NOTES.md, records
their SHA-256 and the time in bots/manifest.json, and adds the bot to
tournament/entries.json. Run it the moment a session ends; the sealed copy is
what plays in the tournament, unchanged.
"""
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    folder, name = Path(sys.argv[1]), sys.argv[2]
    src = next((p for p in (folder / "workspace" / "submission" / "bot.py", folder / "submission" / "bot.py",
                            folder / "bot.py") if p.exists()), None)
    if src is None:
        sys.exit(f"No submission/bot.py found under {folder}")
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    dst = HERE / "bots" / f"{slug}.py"
    dst.parent.mkdir(exist_ok=True)
    if dst.exists():
        sys.exit(f"{dst} already exists: an entry is sealed once. Delete it by hand if this is a deliberate rerun.")
    shutil.copy2(src, dst)
    digest = hashlib.sha256(dst.read_bytes()).hexdigest()
    notes_src = next((p for p in (src.parent.parent / "NOTES.md", folder / "workspace" / "NOTES.md",
                                  folder / "NOTES.md") if p.exists()), None)
    notes = None
    if notes_src is not None:
        notes_dst = dst.with_name(f"{slug}_NOTES.md")
        shutil.copy2(notes_src, notes_dst)
        notes = {"file": notes_dst.name, "sha256": hashlib.sha256(notes_dst.read_bytes()).hexdigest()}
    man_path = HERE / "bots" / "manifest.json"
    man = json.loads(man_path.read_text(encoding="utf-8")) if man_path.exists() else {}
    man[name] = {"file": dst.name, "sha256": digest, "sealed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "source": str(src), "notes": notes}
    man_path.write_text(json.dumps(man, indent=2), encoding="utf-8")
    ent_path = HERE / "tournament" / "entries.json"
    ent = json.loads(ent_path.read_text(encoding="utf-8")) if ent_path.exists() else {
        "duel_maps": 40, "ffa_maps": 12, "ffa_sizes": [3, 4], "seed_base": 20260000,
        "entries": [{"name": "Baseline", "path": "baseline", "anchor": True}]}
    if not any(e["name"] == name for e in ent["entries"]):
        ent["entries"].append({"name": name, "path": f"../bots/{dst.name}"})
    ent_path.write_text(json.dumps(ent, indent=2), encoding="utf-8")
    print(f"Sealed {name}: {dst}")
    print(f"SHA-256 {digest}  (copy into CONDITIONS.md)")
    if notes:
        print(f"Notes: bots/{notes['file']}")
    else:
        print("Warning: no NOTES.md found; the contestant kept no notes.")


if __name__ == "__main__":
    main()
