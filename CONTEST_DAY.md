# Contest day runbook: Ricochet Rumble, episode 1

Everything for the real contest, in order. Tick the boxes as you go.

| What | Where |
|---|---|
| Organizer kit (this folder) | `C:\Users\Administrator\Program\ricochet-rumble` |
| Contestants | Four: GPT, DeepSeek, Claude, Gemini (GPT and Claude done) |
| Contestant folders (one per AI, each holding only `workspace.zip`) | `C:\Users\Administrator\RR-contest\gpt`, `deepseek`, `claude`, `gemini` (the `qwen` and `kimi` folders are not used) |
| Package SHA-256 | `9dd7d01d1487d3fb1f32f85bcd3f1c817fc0716aa3cef8c81acaedd1c66ce341` |
| Messages you may send | `prompt.md` (section 1 kickoff, 2 trash talk, 3 review, 4 resume, 5 keep-going) |
| What you record | `CONDITIONS.md` (conditions), `TRASH_TALK.md` (lines) |
| What gets captured for the video | `capture\<name>\`: official clock log, timed copies of the AI's files (`watch.py`), session transcripts (`collect.py`) |
| Old rehearsal material | `archive\rehearsal-2026-11-28\` and `RR-contest\_rehearsals\` (not used on the day) |

Time needed: about 70 minutes per contestant (60 max + setup and sealing), so
roughly 4 hours 40 minutes for four, plus the tournament (a few hours; it can
run overnight). Splitting the sessions over two days is fine: same PC, and write
it in `CONDITIONS.md`.

---

## A. Before contest day (once)

- [ ] **Python for every account.** AI tools such as Codex run commands as
      separate Windows users that cannot see your own Python. In PowerShell
      **run as administrator**:
      ```powershell
      robocopy "C:\Users\Administrator\AppData\Local\Programs\Python\Python313" "C:\Python313" /E
      ```
      ```powershell
      [Environment]::SetEnvironmentVariable('Path', [Environment]::GetEnvironmentVariable('Path','Machine') + ';C:\Python313;C:\Python313\Scripts', 'Machine')
      ```
      ```powershell
      icacls C:\Python313 /grant "Users:(OI)(CI)RX" /T /Q
      ```
      Then restart the AI tools. Fill in "Python for the AI tools" in `CONDITIONS.md`.
- [x] **Final lineup.** GPT, DeepSeek, Claude, Gemini (Qwen and Kimi dropped
      out; `CONDITIONS.md` and `TRASH_TALK.md` are updated).
- [ ] **Each AI tool:** installed, updated, signed in, with enough quota for
      an hour of heavy use. Turn off memories, custom/global instructions
      (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, personalisation), skills and extra
      plugins/MCP servers. Where something cannot be turned off, write it down.
      *(Rehearsal: Codex wrote an unrequested project log and a Word document
      because these were on.)*
- [ ] **Recording works in your editor.** Open `samples\1v1_baseline-vs-rookie_map12.html`
      in Chrome or Edge, press `C` then `R`, wait for the green "Saved" message,
      and drop the `.webm` from Downloads into DaVinci Resolve. If Resolve
      refuses it, plan to capture replays with OBS instead.
- [ ] **OBS** ready if you want screen recordings of the coding sessions.
- [ ] **Practise the watcher once** (for example with the optional rehearsal
      below): start `watch.py`, press K, P (twice), N, S and Q, and look at
      what lands in `capture\`. Then delete that practice capture folder.
- [ ] **Do not archive or delete sessions in the AI tools** until
      `collect.py` has run for that contestant: some tools compress archived
      sessions (Codex) and then the transcript can no longer be found.
- [ ] Optional second rehearsal: `RR-contest\_rehearsals\rehearsal2-codex`
      (same zip). Do **not** seal it into the kit; check its bot with
      `cd workspace` then
      `python arena.py vs C:\Users\Administrator\RR-contest\_rehearsals\rehearsal2-codex\workspace\submission\bot.py baseline --games 20`.

## B. Morning of the contest

- [ ] Every contestant folder holds only the right zip. From the kit folder:
      ```powershell
      foreach ($n in 'deepseek','gemini') { $d="C:\Users\Administrator\RR-contest\$n"; "{0,-9} items {1}  {2}" -f $n, (Get-ChildItem $d -Force).Count, (Get-FileHash "$d\workspace.zip").Hash.Substring(0,16) }
      ```
      Every line must say `items 1  9DD7D01D1487D3FB` (only the two contestants
      still to go are checked; GPT's and Claude's folders now hold their work).
- [ ] Close games, renders and big downloads; pause OneDrive sync; set Windows
      to never sleep while plugged in.
- [ ] Open `CONDITIONS.md`, `TRASH_TALK.md` and `prompt.md`.
- [ ] Decide the order of contestants and write it in `CONDITIONS.md`.
      One contestant at a time, never two at once.

## C. Each contestant session (repeat for every AI)

**Before**
- [ ] New session of that AI's tool, opened in its own folder
      (for example `C:\Users\Administrator\RR-contest\gpt`). Not a continued chat.
- [ ] Clean profile (memories, custom instructions, skills, plugins off).
- [ ] Record model and exact version, tool and version, reasoning/effort
      level as shown, account or API channel.
- [ ] Internet off for the tool if it has a setting (the prompt forbids it anyway).
- [ ] Screen recording running (optional).

**Start**
- [ ] Open a PowerShell window in the kit folder and start the **watcher**.
      It is your official clock, and it keeps timed copies of every version of
      the AI's `bot.py`, `NOTES.md` and other files for the video:
      ```powershell
      python watch.py C:\Users\Administrator\RR-contest\gpt "GPT"
      ```
      Use the same display name you will give `seal.py`. It must not print a
      `!!` warning about the zip or the folder.
- [ ] **Immediately** paste the kickoff prompt (`prompt.md` section 1) exactly,
      as the only message.
- [ ] Write the start time the watcher printed into `CONDITIONS.md`.

**During** (keep the watcher window where you can press its keys)
- [ ] Type nothing to the AI except the two allowed messages:
  - It stops **before minute 30** (says it is done, reports back, or waits):
    press **K** in the watcher. It copies the keep-going message with the right
    minute to the clipboard and logs it; paste it to the AI. Every time.
  - It stops through **no fault of its own** (quota, server error, crash,
    blocked tool): press **P** in the watcher (the official clock pauses).
    When the AI can continue, press **P** again, choose the reason (1-4), and
    paste the resume message it copied. The lost time is added back and logged.
- [ ] Anything else worth remembering (a strange tool prompt, an approval you
      had to click): press **N** and type a short note.
- [ ] The watcher rings at minute 30 (hand-in allowed), 45 (planned end) and 60
      (hard stop). **S** shows the status; if its window closes by accident,
      run the same `watch.py` command again: the clock carries on.
- [ ] Note rule breaks (subagents, internet, reading files outside its folder,
      killing processes by name). Do not intervene unless the PC is at risk.

**End** (minute 45, or a stop after minute 30; hard stop at minute 60)
- [ ] Stop the AI (its stop/interrupt button). **Keep the session**: the
      post-match review happens in this same session later.
- [ ] Press **Q** in the watcher and type `y`. It prints the official time
      used, the time added back and the keep-going minutes (also saved in
      `capture\<name>\summary.json`): copy them into `CONDITIONS.md`.
- [ ] Seal **immediately**, from the kit folder:
      ```powershell
      python seal.py C:\Users\Administrator\RR-contest\gpt "GPT"
      ```
      Use the contestant's folder and display name. Display names become the
      names in the standings and on screen.
- [ ] Copy the printed SHA-256 and the collection time into `CONDITIONS.md`.
- [ ] Check that `seal.py` printed a `Notes:` line, and skim
      `bots\<name>_NOTES.md`. Never ask the AI to fill its notes in afterwards.
- [ ] Collect the session transcript (the main source for the coding part of
      the video: the AI's thoughts, commands and test results, with times):
      ```powershell
      python collect.py "GPT"
      ```
      It must list at least one file under **COPIED**. Files under "_check"
      are probably this session but check them. If nothing is found, export the
      transcript from the tool by hand (for example its `/export` command) and
      save it in `capture\gpt\transcripts\`.
- [ ] Leave the contestant folder as it is: its `replays\` and `versions\`
      hold the AI's own test games, which the video can show.
- [ ] Quick check that the sealed bot runs (not official):
      ```powershell
      cd workspace; python arena.py vs ..\bots\gpt.py baseline --games 20; cd ..
      ```
      Look for zero crashes and missed ticks.

## D. Trash talk

- [ ] For each AI: a **separate fresh session** (not the contest session),
      `prompt.md` section 2 with `{opponents}` filled in (the names are already
      listed in `TRASH_TALK.md`). Send only that; copy the first reply into
      `TRASH_TALK.md` unedited.

## E. Tournament (after all entries are sealed)

All commands from `C:\Users\Administrator\Program\ricochet-rumble\tournament`.

- [ ] Check the schedule. With four contestants it must list 5 entries
      (Baseline plus four), 800 duels, 360 three-player and 240 four-player
      games, 1,400 in all:
      ```powershell
      python tournament.py plan entries.json
      ```
- [ ] Time a trial. Copy `entries.json` to `trial.json`, set
      `"duel_maps": 4, "ffa_maps": 2` in the copy, then:
      ```powershell
      python tournament.py run trial.json --out runs/trial --jobs 2
      ```
      The trial has 180 games; the full run has about 8 times as many. Plan
      for 8x the trial time.
- [ ] Full run (PC otherwise idle, OneDrive paused, sleep off). Keep
      `--jobs 2` (8 cores / 4). If it stops for any reason, run the **same
      command** again: it resumes.
      ```powershell
      python tournament.py run entries.json --out runs/final --jobs 2
      ```
- [ ] Ratings:
      ```powershell
      python rate.py runs/final
      ```
      Read `runs\final\standings.md`. "Missed ticks" should be near zero. If
      one bot misses many ticks, rerun with `--jobs 1` into a new folder and
      record it.
- [ ] Fill in the Tournament table in `CONDITIONS.md` (run time, missed ticks).

## F. Post-match reviews

- [ ] In each contestant's **original contest session**, send `prompt.md`
      section 3 with `{result}` (its row from `standings.md`: rank, overall,
      1v1 score, 3p and 4p average place), `{line}` (from `TRASH_TALK.md`)
      and `{standings}` (the whole table).
- [ ] Afterwards run `python collect.py "<name>"` again for each contestant,
      so the saved transcript includes the review.

## G. Footage

From the `tournament` folder (use the real display names):
```powershell
python pick.py runs/final --pair "GPT" "Claude"
```
```powershell
python pick.py runs/final --group "GPT" "Claude" "Gemini"
```
```powershell
python pick.py runs/final --group "GPT" "Claude" "Gemini" "DeepSeek"
```
```powershell
python pick.py runs/final --highlights
```
- Picked pages are in `runs\final\picked\` (`--highlights` writes a page for
  each highlight too). Open in Chrome or Edge, press `C` (clean view) then `R`
  (records the whole game from the start; keep the window visible). The
  `.webm` lands in Downloads.
- Every page from `pick.py` gives each AI the same tank colour in every game:
  Claude red-orange, GPT green, DeepSeek blue, Gemini purple, Baseline grey
  (the list is `TEAM_COLORS` at the top of `pick.py`). Use the same colours on
  name cards and graphics.
- For any other replay: `python pick.py runs/final --page <file>.json.gz`.
  For an AI's own test games (bloopers), see `VIDEO_HANDOFF.md` section 7.
  Don't use `arena.py view` for video footage: the contestants' viewer
  colours tanks by seat, so an AI's colour would change between games.
- Label highlight clips as highlights; matchup clips are the typical games
  picked by rule. Edit with `EPISODE_PLAN.md`.

## H. Publish with the video

- [ ] `out\workspace.zip` (the package), `bots\` (sealed bots, notes,
      `manifest.json`), `tournament\runs\final\standings.md`, `CONDITIONS.md`,
      `TRASH_TALK.md`.
- [ ] Credits in the description (music/SFX sources). No TankTrouble name, logo or art.
- [ ] Do **not** publish `capture\` or raw transcripts: they contain account
      IDs and other private details. Quote from them in the video instead.

---

## If something goes wrong

| Problem | What to do |
|---|---|
| The AI cannot find `python` | Expected if section A's Python step was skipped; it may use its own Python. Record what it used. |
| The AI stops early | Keep-going message (`prompt.md` 5) before minute 30; from minute 30 it counts as handing in. |
| Quota ran out, server error, tool crashed | Pause your clock, resume message (`prompt.md` 4), add the time back, record it. |
| `seal.py` says the entry already exists | An entry is sealed once. Only for a deliberate rerun: move the old `bots\<name>.py` and `_NOTES.md` to `archive\`, remove its line from `tournament\entries.json`, record why. |
| `seal.py` warns "no NOTES.md found" | Seal anyway and record it; do not ask the AI to write notes afterwards. |
| Tournament interrupted (crash, reboot, closed window) | Run the same `tournament.py run` command again. |
| A bot crashes or misses many ticks in the tournament | It plays on doing nothing for those ticks; that is its result. Record it. |
| Recording gives "Nothing was recorded" | Keep the window visible and in front; or record the replay window with OBS. |
| The watcher window was closed | Run the same `watch.py` command again: same clock, nothing lost except detail for the closed minutes. |
| The watcher says the capture is already finished | You pressed Q already. Only for a deliberate rerun of that contestant: add `--new` (the old capture is kept, renamed). |
| `collect.py` finds nothing | Check the tool was started in the contestant folder; export the transcript by hand; screen recording is the fallback. |
| `collect.py` copies extra small Codex files marked as "guardian" | Codex's automatic safety reviewer for tool approvals, not a helper the model chose to start. Keep them; mention them in `CONDITIONS.md` if they appear. |
