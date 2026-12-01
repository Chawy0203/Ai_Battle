"""Contest-day capture: your official clock for one contestant, plus timed snapshots.

    python watch.py C:\\Users\\Administrator\\RR-contest\\gpt "GPT"

Start it right before you paste the kickoff prompt: the moment it starts is the
official start. While it runs it
  * looks at the contestant's folder every 2 seconds and keeps a timed copy of
    every new version of bot.py, NOTES.md and the AI's other text files
    (capture/<name>/snapshots/), and logs every file event with the official
    time (capture/<name>/events.jsonl);
  * prints the time used every minute and rings at minutes 30, 45 and 60.

Keys (in this window):
  K   keep-going message with the current minute, copied to the clipboard (before minute 30)
  P   pause the clock for an interruption; P again resumes and copies the resume message
  N   write an organizer note into the log
  S   show the status now
  H   help
  Q   end the session (asks to confirm); then seal and run collect.py

It only reads the contestant's folder and never changes it. If this window is
closed by accident, run the same command again: the clock carries on from the
original start.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    import msvcrt  # Windows: single-key commands
except ImportError:  # other systems: no keys, Ctrl+C stops the watcher
    msvcrt = None

HERE = Path(__file__).resolve().parent
COPY_EXT = {".py", ".md", ".json", ".txt", ".csv", ".toml", ".yaml", ".yml", ".cfg", ".ini"}
MAX_COPY = 5 * 1024 * 1024
SKIP_DIRS = {"__pycache__", ".git", "node_modules", "logs"}
LOG_ONLY_DIRS = {"replays"}          # new files are logged, not copied (they stay in the folder)
EXPECTED_CHANGES = {"submission/bot.py", "NOTES.md"}

# Must match prompt.md sections 4 and 5 word for word.
KEEP_GOING = "Time is not up: you are at minute {m} of 45. Keep improving your bot."
RESUME = ("{reason} This was not your fault. The lost time has been added back; "
          "please continue from where you stopped.")
REASONS = [
    "The session stopped because the usage quota ran out.",
    "The connection dropped because the server was overloaded.",
    "A tool call was blocked by the system and the session stopped.",
    "The tool itself crashed.",
]
MILESTONES = [
    (30, "MINUTE 30: handing in is allowed now. From here a stop counts as handing in."),
    (45, "MINUTE 45: planned end. Stop the AI, press Q here, then seal."),
    (60, "MINUTE 60: HARD STOP. Stop the AI and seal immediately."),
]
HELP = ("Keys: K keep-going message | P pause/resume (interruption) | N note | "
        "S status | H help | Q end session")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def mmss(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def clip(text: str) -> bool:
    """Copy plain ASCII text to the Windows clipboard."""
    if os.name != "nt":
        return False
    try:
        subprocess.run(["clip"], input=text.encode("ascii", "replace"), check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Capture:
    def __init__(self, folder: Path, name: str, out_root: Path, poll: float):
        self.folder, self.name, self.slug = folder, name, slugify(name)
        self.dir = out_root / self.slug
        self.events_path = self.dir / "events.jsonl"
        self.snap_dir = self.dir / "snapshots"
        self.poll = poll
        self.start = None
        self.paused_total = 0.0
        self.pause_start = None
        self.state = {}               # rel path -> (size, mtime_ns) at the last scan
        self.last_sha = {}            # rel path -> sha256 of the last copy kept (or the package original)
        self.versions = {}            # rel path -> number of versions kept
        self.info = {}                # package key -> latest {"version", "lines", "entries", "sha256"}
        self.keep_going = []
        self.interruptions = []
        self.milestones_done = set()
        self.replays = 0
        self.unzipped_files = {}
        self.ai_clock_minute = None
        self.package_changes = []
        manifest = HERE / "out" / "workspace_manifest.json"
        self.package = json.loads(manifest.read_text(encoding="utf-8")) if manifest.exists() else {}

    # ------------------------------------------------------------------ clock and log
    def official(self, now: float | None = None) -> float:
        now = time.time() if now is None else now
        paused = self.paused_total + ((now - self.pause_start) if self.pause_start else 0.0)
        return now - self.start - paused

    def log(self, kind: str, **fields):
        now = time.time()
        rec = {"wall": datetime.fromtimestamp(now).isoformat(timespec="seconds"), "epoch": round(now, 3),
               "t": round(self.official(now), 1), "type": kind}
        rec.update({k: v for k, v in fields.items() if v is not None})
        with open(self.events_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def say(self, text: str):
        flag = " PAUSED" if self.pause_start else ""
        print(f"[{mmss(self.official())}{flag}] {text}", flush=True)

    # ------------------------------------------------------------------ start / resume
    def load(self) -> str:
        """Read an existing log. Returns 'new', 'resume' or 'ended'."""
        if not self.events_path.exists():
            return "new"
        ended = False
        for line in self.events_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            k = r["type"]
            if k == "start":
                self.start = r["epoch"]
            elif k == "pause":
                self.pause_start = r["epoch"]
            elif k == "resume":
                self.paused_total += r.get("lost_seconds", 0.0)
                self.pause_start = None
                self.interruptions.append(r)
            elif k == "snapshot":
                self.last_sha[r["path"]] = r["sha256"]
                self.versions[r["path"]] = r["version"]
                self.info[self.pkg_key(r["path"])] = {k2: r.get(k2) for k2 in ("version", "lines", "entries", "sha256")}
                if r.get("package_file_changed"):
                    self.package_changes.append(r["path"])
            elif k == "unzipped":
                for rel, sha in r.get("files", {}).items():
                    self.last_sha[rel] = sha
            elif k == "keep_going":
                self.keep_going.append(r["minute"])
            elif k == "milestone":
                self.milestones_done.add(r["minute"])
            elif k == "package_clock":
                self.ai_clock_minute = round(r["t"] / 60, 1)
            elif k == "file" and r.get("change") == "created" and "replays/" in r.get("path", "") \
                    and r["path"].endswith(".json"):
                self.replays += 1
            elif k == "end":
                ended = True
        if self.start is None:
            return "new"
        return "ended" if ended else "resume"

    def begin(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        self.start = time.time()
        zip_path = self.folder / "workspace.zip"
        official_zip = HERE / "out" / "workspace.zip"
        zip_sha = sha256(zip_path) if zip_path.exists() else None
        ok = zip_sha is not None and official_zip.exists() and zip_sha == sha256(official_zip)
        self.state = self.scan()
        self.log("start", name=self.name, folder=str(self.folder), zip_sha256=zip_sha, zip_matches_package=ok,
                 files_at_start=sorted(self.state))
        print(f"Official clock for {self.name} started at {datetime.now():%H:%M:%S}. Paste the kickoff prompt now.")
        if not ok:
            print("!! workspace.zip is missing or differs from out\\workspace.zip. Check the folder before going on.")
        extra = [p for p in self.state if p != "workspace.zip"]
        if extra:
            print(f"!! The folder is not clean; it also holds: {', '.join(extra[:8])}")

    def resync(self):
        """After a restart: keep copies of anything that changed while the watcher was closed."""
        self.state = self.scan()
        self.log("watcher_restarted")
        print(f"Carrying on with {self.name}'s clock (started {datetime.fromtimestamp(self.start):%H:%M:%S}).")
        for rel, (size, _) in sorted(self.state.items()):
            if Path(rel).suffix.lower() in COPY_EXT and size <= MAX_COPY and not self.log_only(rel):
                self.handle(rel, "changed while the watcher was closed", size)

    # ------------------------------------------------------------------ scanning
    def scan(self) -> dict:
        out = {}
        for dirpath, dirnames, filenames in os.walk(self.folder):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for fn in filenames:
                p = Path(dirpath) / fn
                try:
                    st = p.stat()
                except OSError:
                    continue
                out[p.relative_to(self.folder).as_posix()] = (st.st_size, st.st_mtime_ns)
        return out

    @staticmethod
    def pkg_key(rel: str) -> str:
        return rel[len("workspace/"):] if rel.startswith("workspace/") else rel

    @staticmethod
    def log_only(rel: str) -> bool:
        return any(part in LOG_ONLY_DIRS for part in rel.split("/")[:-1])

    def process(self):
        new = self.scan()
        old = self.state
        self.unzipped_files = {}
        for rel in sorted(new):
            if rel in old and old[rel] == new[rel]:
                continue
            if not self.handle(rel, "modified" if rel in old else "created", new[rel][0]):
                new.pop(rel)          # unreadable right now (being written): try again next scan
        for rel in sorted(set(old) - set(new)):
            if (self.folder / rel).exists():
                continue              # only skipped this scan
            self.log("file", change="deleted", path=rel)
            if not self.log_only(rel):
                self.say(f"deleted {rel}")
        if self.unzipped_files:
            self.log("unzipped", files=self.unzipped_files)
            self.say(f"package unzipped ({len(self.unzipped_files)} files)")
        self.state = new

    def handle(self, rel: str, change: str, size: int) -> bool:
        name = rel.rsplit("/", 1)[-1]
        if name == ".clock_start":
            if change == "created":
                try:
                    ai_epoch = float((self.folder / rel).read_text(encoding="utf-8").strip())
                except (OSError, ValueError):
                    ai_epoch = None
                rec = self.log("package_clock", path=rel, ai_clock_epoch=ai_epoch)
                self.ai_clock_minute = round(rec["t"] / 60, 1)
                self.say("the AI started the package clock (clock.py / arena.py)")
            return True
        if self.log_only(rel):
            if change == "created":
                self.log("file", change=change, path=rel, size=size)
                if rel.endswith(".json"):
                    self.replays += 1
            return True
        p = self.folder / rel
        ext = p.suffix.lower()
        if ext not in COPY_EXT or size > MAX_COPY:
            key = self.pkg_key(rel)
            if key in self.package and size <= MAX_COPY:
                try:
                    sha = sha256(p)
                except OSError:
                    return False
                if sha == self.package[key]:
                    if self.last_sha.get(rel) != sha:
                        self.last_sha[rel] = sha
                        self.unzipped_files[rel] = sha
                    return True
                self.package_changes.append(rel)
                self.log("file", change=change, path=rel, size=size, sha256=sha, package_file_changed=True)
                self.say(f"!! the AI changed a package file: {rel} (only its own copy; the referee uses the official one)")
                return True
            self.log("file", change=change, path=rel, size=size)
            if change == "created" and rel != "workspace.zip":
                self.say(f"new file {rel}")
            return True
        try:
            data = p.read_bytes()
        except OSError:
            return False
        sha = hashlib.sha256(data).hexdigest()
        if self.last_sha.get(rel) == sha:
            return True
        key = self.pkg_key(rel)
        original = self.package.get(key)
        self.last_sha[rel] = sha
        if original == sha:
            self.unzipped_files[rel] = sha
            return True
        v = self.versions.get(rel, 0) + 1
        self.versions[rel] = v
        sec = int(self.official())
        dst_dir = self.snap_dir / rel.replace("/", "__")
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / f"{sec // 60:02d}m{sec % 60:02d}s_v{v}{ext}"
        dst.write_bytes(data)
        lines = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
        entries = None
        if key == "NOTES.md":
            entries = len(re.findall(rb"(?m)^###\s", re.sub(rb"<!--.*?-->", b"", data, flags=re.S)))
        flagged = original is not None and key not in EXPECTED_CHANGES
        self.log("snapshot", change=change, path=rel, version=v, sha256=sha, size=size, lines=lines,
                 entries=entries, file=dst.relative_to(self.dir).as_posix(), package_file_changed=flagged or None)
        self.info[key] = {"version": v, "lines": lines, "entries": entries, "sha256": sha}
        if flagged:
            self.package_changes.append(rel)
            self.say(f"!! the AI changed a package file: {rel} (only its own copy; the referee uses the official one)")
        elif key == "submission/bot.py":
            self.say(f"bot.py v{v} saved ({lines} lines)")
        elif key == "NOTES.md":
            self.say(f"NOTES.md v{v} ({entries} entries)")
        else:
            self.say(f"{change} {rel} (copy v{v})")
        return True

    # ------------------------------------------------------------------ status and milestones
    def status_text(self) -> str:
        bot = self.info.get("submission/bot.py")
        notes = self.info.get("NOTES.md")
        parts = [f"{self.name}: {mmss(self.official())} used of 45:00"]
        parts.append(f"bot.py v{bot['version']}, {bot['lines']} lines" if bot else "bot.py not changed yet")
        parts.append(f"NOTES {notes['entries']} entries" if notes else "NOTES not started")
        parts.append(f"{self.replays} replays saved")
        if self.keep_going:
            parts.append(f"keep-going at minute {', '.join(map(str, self.keep_going))}")
        if self.paused_total:
            parts.append(f"{mmss(self.paused_total)} added back")
        return " | ".join(parts)

    def check_milestones(self):
        m = self.official() / 60
        for minute, text in MILESTONES:
            if m >= minute and minute not in self.milestones_done:
                self.milestones_done.add(minute)
                self.log("milestone", minute=minute)
                print("\a", end="")
                self.say(text)

    # ------------------------------------------------------------------ keys
    def key(self, ch: str) -> bool:
        ch = ch.lower()
        if ch == "k":
            m = int(self.official() // 60)
            if m >= 30:
                self.say("Minute 30 or later: a stop now counts as handing in. Stop the AI and press Q.")
                return False
            text = KEEP_GOING.format(m=m)
            copied = clip(text)
            self.keep_going.append(m)
            self.log("keep_going", minute=m, message=text)
            self.say(("Copied to the clipboard, paste it now: " if copied else "Send this: ") + text)
        elif ch == "p":
            if self.pause_start is None:
                self.pause_start = time.time()
                self.log("pause")
                self.say("Clock PAUSED for an interruption. Press P again when the AI can continue.")
            else:
                print("Why did it stop?")
                for i, r in enumerate(REASONS, 1):
                    print(f"  {i}  {r}")
                choice = ""
                while choice not in ("1", "2", "3", "4"):
                    choice = input("Number 1-4: ").strip()
                reason = REASONS[int(choice) - 1]
                lost = time.time() - self.pause_start
                self.paused_total += lost
                self.pause_start = None
                text = RESUME.format(reason=reason)
                copied = clip(text)
                rec = self.log("resume", lost_seconds=round(lost, 3), reason=reason, message=text)
                self.interruptions.append(rec)
                self.say(f"Clock running again; {mmss(lost)} added back. "
                         + ("Copied to the clipboard, paste it now: " if copied else "Send this: ") + text)
        elif ch == "n":
            text = input("Note: ").strip()
            if text:
                self.log("note", text=text)
                self.say("note saved")
        elif ch == "s":
            self.say(self.status_text())
        elif ch in ("h", "?"):
            print(HELP)
        elif ch == "q":
            ans = input(f"End {self.name}'s session at {mmss(self.official())}? Type y and Enter to confirm: ")
            if ans.strip().lower() == "y":
                self.finish()
                return True
            print("Not ended; the clock keeps running.")
        return False

    # ------------------------------------------------------------------ end
    def finish(self):
        if self.pause_start is not None:
            lost = time.time() - self.pause_start
            self.paused_total += lost
            self.pause_start = None
            self.interruptions.append(self.log("resume", lost_seconds=round(lost, 3), reason="session ended while paused"))
        self.process()
        used = self.official()
        self.log("end", official_seconds=round(used, 1), paused_seconds=round(self.paused_total, 1))
        bot = self.info.get("submission/bot.py") or {}
        notes = self.info.get("NOTES.md") or {}
        summary = {
            "name": self.name, "folder": str(self.folder),
            "started": datetime.fromtimestamp(self.start).isoformat(timespec="seconds"),
            "ended": datetime.now().isoformat(timespec="seconds"),
            "official_time": mmss(used), "time_added_back": mmss(self.paused_total),
            "interruptions": [{"minute": round(r["t"] / 60, 1), "lost": mmss(r.get("lost_seconds", 0)),
                               "reason": r.get("reason")} for r in self.interruptions],
            "keep_going_minutes": self.keep_going,
            "ai_started_package_clock_at_minute": self.ai_clock_minute,
            "bot_versions": bot.get("version", 0), "final_bot_sha256": bot.get("sha256"),
            "final_bot_lines": bot.get("lines"), "notes_versions": notes.get("version", 0),
            "notes_entries": notes.get("entries"), "replays_saved": self.replays,
            "package_files_changed": sorted(set(self.package_changes)),
        }
        (self.dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print("\n" + "=" * 70)
        print(f"{self.name}: session ended at {mmss(used)} (time added back {mmss(self.paused_total)})")
        print(f"Keep-going messages at minutes: {self.keep_going or 'none'}")
        print(f"bot.py versions kept: {bot.get('version', 0)}; NOTES entries: {notes.get('entries')}")
        print(f"Capture: {self.dir}")
        print("Now, from the kit folder:")
        print(f'  python seal.py "{self.folder}" "{self.name}"')
        print(f'  python collect.py "{self.name}"')
        print("=" * 70)

    # ------------------------------------------------------------------ main loop
    def run(self, keys: bool = True, stop_after: float | None = None):
        print(HELP if keys and msvcrt else "Ctrl+C stops the watcher (the session is not ended).")
        next_scan = 0.0
        next_status = time.time() + 60
        t0 = time.time()
        try:
            while True:
                now = time.time()
                if now >= next_scan:
                    self.process()
                    self.check_milestones()
                    next_scan = now + self.poll
                if now >= next_status:
                    self.say(self.status_text())
                    next_status = now + 60
                if keys and msvcrt and msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\x00", "\xe0"):
                        msvcrt.getwch()          # arrow/function keys: ignore
                    elif self.key(ch):
                        return
                if stop_after is not None and now - t0 >= stop_after:
                    self.finish()
                    return
                time.sleep(0.1)
        except KeyboardInterrupt:
            self.log("watcher_stopped")
            print("\nWatcher stopped. The session is NOT ended: run the same command again to carry on "
                  "with the same clock.")


def main():
    ap = argparse.ArgumentParser(description="Official clock and snapshots for one contestant session")
    ap.add_argument("folder", help="the contestant's folder, e.g. C:\\Users\\Administrator\\RR-contest\\gpt")
    ap.add_argument("name", help='display name, e.g. "GPT" (the same name you will give seal.py)')
    ap.add_argument("--out", default=str(HERE / "capture"), help="where captures go (default: capture/)")
    ap.add_argument("--poll", type=float, default=2.0, help=argparse.SUPPRESS)
    ap.add_argument("--no-keys", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--stop-after", type=float, help=argparse.SUPPRESS)
    ap.add_argument("--new", action="store_true",
                    help="start again although a finished capture exists (the old one is kept, renamed)")
    a = ap.parse_args()
    folder = Path(a.folder).resolve()
    if not folder.is_dir():
        sys.exit(f"Folder not found: {folder}")
    out = Path(a.out)
    cap = Capture(folder, a.name, out, a.poll)
    status = cap.load()
    if status == "ended":
        if not a.new:
            sys.exit(f"{a.name}'s capture is already finished ({cap.dir}). Use --new only for a deliberate rerun.")
        old = cap.dir.with_name(f"{cap.slug}-old-{datetime.now():%Y%m%d-%H%M%S}")
        cap.dir.rename(old)
        print(f"Old capture kept as {old}")
        cap = Capture(folder, a.name, out, a.poll)
        status = "new"
    if status == "new":
        cap.begin()
    else:
        cap.resync()
    cap.run(keys=not a.no_keys, stop_after=a.stop_after)


if __name__ == "__main__":
    main()
