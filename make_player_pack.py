"""Build the contestant package: out/workspace.zip.

    python make_player_pack.py

Packs workspace/ without local leftovers (replays, logs, caches, the clock
file), checks that submission/bot.py is still the starter template, and prints
the SHA-256 of the zip for CONDITIONS.md. Give every contestant this same zip.
"""
import hashlib
import json
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
WS = HERE / "workspace"
OUT = HERE / "out"
SKIP_DIRS = {"replays", "logs", "__pycache__", "out", "versions"}
SKIP_FILES = {".clock_start"}
STARTER_MARK = "Starter bot for Ricochet Rumble"


def main():
    sub = (WS / "submission" / "bot.py").read_text(encoding="utf-8")
    if STARTER_MARK not in sub:
        sys.exit("workspace/submission/bot.py is not the starter template. Restore it before packing.")
    OUT.mkdir(exist_ok=True)
    target = OUT / "workspace.zip"
    files = []
    for p in sorted(WS.rglob("*")):
        rel = p.relative_to(WS)
        if any(part in SKIP_DIRS for part in rel.parts) or p.name in SKIP_FILES or p.is_dir():
            continue
        files.append((p, rel))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for p, rel in files:
            info = zipfile.ZipInfo(str(Path("workspace") / rel).replace("\\", "/"), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())
    manifest = {str(rel).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest() for p, rel in files}
    (OUT / "workspace_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"Wrote {target} ({len(files)} files)")
    print(f"SHA-256: {digest}")
    print("Copy the zip into an empty folder for each contestant.")


if __name__ == "__main__":
    main()
