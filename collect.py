"""Collect a contestant's session transcript(s) from the AI tools' own storage.

    python collect.py "GPT"
    python collect.py "GPT" --folder C:\\Users\\Administrator\\RR-contest\\gpt --since "2026-12-05 09:00"

Run it right after sealing (and again after the post-match review, which makes
the transcript longer). Without --folder/--since it reads both from
capture/<name>/events.jsonl, written by watch.py.

It looks through the dot-folders in your home directory where coding tools keep
their sessions (.codex, .claude, .dsh, .gemini, .qwen, .kimi, .local, ...) for
files written since the session started, and sorts them:

  path   the file's path names the contestant folder (Claude Code, dsh and
         others name their session folders after the working directory)
  cwd    the folder is recorded as the working directory near the start of
         the file (Codex and others)
  early  the folder is mentioned near the start, but not as the working
         directory: probably this session, possibly another; check it
  later  the folder is only mentioned further down (for example in your own
         organizer chats); listed, not copied

path and cwd files are copied to capture/<name>/transcripts/, early files to
capture/<name>/transcripts/_check/. Secrets (auth, credentials, tokens) and
databases are never read. Nothing at the source is changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home()
SKIP_ROOTS = {".cache", ".gradle", ".npm", ".m2", ".nuget", ".cargo", ".rustup", ".vscode", ".vscode-server",
              ".astrbot_launcher", ".astrbot", ".dbus-keyrings", ".ssh", ".gnupg", ".aws", ".azure", ".docker",
              ".kube", ".android", ".conda", ".ipython", ".jupyter", ".matplotlib", ".pyenv", ".git"}
SECRET = re.compile(r"auth|credential|secret|token|password|passwd|apikey|api[-_]key|keyring|\.pem$|\.key$", re.I)
SKIP_EXT = {".sqlite", ".sqlite-wal", ".sqlite-shm", ".sqlite3", ".db", ".db-wal", ".db-shm", ".lock",
            ".pyc", ".exe", ".dll", ".so", ".node", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico"}
TEXT_EXT = {".jsonl", ".json", ".md", ".txt", ".log", ".yaml", ".yml", ".ndjson"}
HEAD = 64 * 1024
CHUNK = 1024 * 1024
MAX_SIZE = 500 * 1024 * 1024
MARGIN = 30 * 60          # look from 30 minutes before the official start
CWD_KEYS = r'"(?:cwd|workdir|working_dir|workingdirectory|working_directory|project_root|projectroot|' \
           r'projectdir|project_dir|root|rootdir|workspace|workspace_root)"\s*:\s*"'


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def needles(folder: str):
    f = folder.rstrip("\\/")
    vs = {f, f.replace("\\", "/"), f.replace("\\", "\\\\"), f.replace("/", "\\/"), f.replace("\\", "\\/")}
    return sorted({v.lower() for v in vs}, key=len, reverse=True)


def path_hashes(folder: str):
    f = folder.rstrip("\\/")
    forms = {f, f.lower(), f.replace("\\", "/"), f.replace("\\", "/").lower(), f[0].lower() + f[1:] if f else f}
    return {hashlib.sha256(x.encode("utf-8")).hexdigest() for x in forms}


def classify(p: Path, folder_norm: str, hashes: set, vs: list) -> str | None:
    low = str(p).lower()
    if folder_norm in norm(str(p)) or any(h in low for h in hashes):
        return "path"
    if p.suffix.lower() not in TEXT_EXT:
        return None
    try:
        with open(p, "rb") as f:
            head = f.read(HEAD).decode("utf-8", "ignore").lower()
            if any(re.search(CWD_KEYS + re.escape(v), head) for v in vs):
                return "cwd"
            if any(v in head for v in vs):
                return "early"
            tail = head[-512:]
            while True:
                chunk = f.read(CHUNK)
                if not chunk:
                    return None
                text = tail + chunk.decode("utf-8", "ignore").lower()
                if any(v in text for v in vs):
                    return "later"
                tail = text[-512:]
    except OSError:
        return None


def roots(extra):
    out = [d for d in HOME.iterdir() if d.is_dir() and d.name.startswith(".") and d.name not in SKIP_ROOTS]
    out += [Path(e) for e in extra]
    return out


def main():
    ap = argparse.ArgumentParser(description="Collect a contestant's session transcripts")
    ap.add_argument("name", help='display name, e.g. "GPT"')
    ap.add_argument("--folder", help="contestant folder (default: from capture/<name>/events.jsonl)")
    ap.add_argument("--since", help='start of the session, e.g. "2026-12-05 09:00" (default: from the capture)')
    ap.add_argument("--root", action="append", default=[], help="another folder to search (repeatable)")
    ap.add_argument("--out", default=str(HERE / "capture"), help="where captures go (default: capture/)")
    ap.add_argument("--include-later", action="store_true", help="also copy files that only mention the folder later")
    a = ap.parse_args()

    cap_dir = Path(a.out) / slugify(a.name)
    folder, since = a.folder, None
    ev = cap_dir / "events.jsonl"
    if ev.exists():
        for line in ev.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                if r["type"] == "start":
                    folder = folder or r.get("folder")
                    since = r["epoch"] - MARGIN
                    break
    if a.since:
        since = datetime.fromisoformat(a.since).timestamp()
    if not folder or since is None:
        sys.exit("No capture found for this name: give --folder and --since.")
    folder = str(Path(folder).resolve())
    vs, hashes, fnorm = needles(folder), path_hashes(folder), norm(folder)
    print(f"Looking for transcripts of {folder}")
    print(f"written since {datetime.fromtimestamp(since):%Y-%m-%d %H:%M}")

    found = []
    searched = []
    for root in roots(a.root):
        if not root.is_dir():
            continue
        searched.append(str(root))
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not SECRET.search(d) and d not in ("node_modules", "__pycache__")]
            for fn in filenames:
                if SECRET.search(fn):
                    continue
                p = Path(dirpath) / fn
                if p.suffix.lower() in SKIP_EXT:
                    continue
                try:
                    st = p.stat()
                except OSError:
                    continue
                t = max(st.st_mtime, getattr(st, "st_birthtime", st.st_ctime))
                if t < since or st.st_size > MAX_SIZE or st.st_size == 0:
                    continue
                cat = classify(p, fnorm, hashes, vs)
                if cat:
                    found.append((cat, root, p, st))

    order = {"path": 0, "cwd": 1, "early": 2, "later": 3}
    found.sort(key=lambda x: (order[x[0]], str(x[2])))
    tdir = cap_dir / "transcripts"
    index = []
    for cat, root, p, st in found:
        dst = None
        if cat in ("path", "cwd") or (cat == "early") or (cat == "later" and a.include_later):
            sub = {"early": "_check", "later": "_later"}.get(cat)
            base = tdir / sub if sub else tdir
            dst = base / root.name / p.relative_to(root)
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(p, dst)
            except OSError as e:
                print(f"  could not copy {p}: {e}")
                dst = None
        index.append({
            "category": cat, "source": str(p), "size": st.st_size,
            "modified": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
            "copy": str(dst.relative_to(cap_dir)) if dst else None,
            "compressed": p.suffix.lower() in (".zst", ".zstd", ".gz"),
        })
    cap_dir.mkdir(parents=True, exist_ok=True)
    (cap_dir / "transcripts_index.json").write_text(json.dumps(
        {"folder": folder, "since": datetime.fromtimestamp(since).isoformat(timespec="seconds"),
         "collected": datetime.now().isoformat(timespec="seconds"), "searched": searched, "files": index},
        indent=2), encoding="utf-8")

    labels = {"path": "COPIED (path)", "cwd": "COPIED (working dir)", "early": "COPIED to _check (verify)",
              "later": "listed only (mentions)"}
    if not found:
        print("\nNothing found. Export the transcript from the tool by hand (for example its /export command),")
        print("or check that the tool was started in the contestant folder.")
    for cat in ("path", "cwd", "early", "later"):
        rows = [x for x in index if x["category"] == cat]
        if rows:
            print(f"\n{labels[cat] if not (cat == 'later' and a.include_later) else 'COPIED to _later'}:")
            for r in rows:
                note = "  [zstd/gzip compressed]" if r["compressed"] else ""
                print(f"  {r['size']:>10,} B  {r['modified']}  {r['source']}{note}")
    copied = sum(1 for r in index if r["copy"])
    print(f"\n{copied} file(s) copied to {tdir}")
    print("Index: " + str(cap_dir / "transcripts_index.json"))


if __name__ == "__main__":
    main()
