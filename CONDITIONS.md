# Contest conditions: Ricochet Rumble (episode 1)

Fill this in during the contest and publish it with the results. Viewers trust
the ranking only if they can see the conditions were the same for everyone,
and where they were not. Items already filled in were checked on 28 Nov 2026;
re-check anything that changes before the contest.

## Package

| Item | Value |
|---|---|
| Package built | 28 Nov 2026 (final build; rebuilding gives a byte-identical zip) |
| `workspace.zip` SHA-256 | `9dd7d01d1487d3fb1f32f85bcd3f1c817fc0716aa3cef8c81acaedd1c66ce341` |
| Package contents | 13 files: rules, engine, referee, arena, clock, viewer, baseline and rookie bots, starter `submission/bot.py`, `NOTES.md` template |
| Game rules | 1v1 mazes 12-16 x 9-12 cells; free-for-alls with 3 tanks (16-20 x 12-15) and 4 tanks (18-22 x 13-16); 120-second round limit; full rules in `workspace/RULES.md` |
| Kickoff prompt | `prompt.md` section 1, unchanged |
| Time rules | 45 min planned, hand-in allowed from 30 min, collected at 60 min |
| Early stops | A contestant that ended its turn before minute 30 got the keep-going message (`prompt.md` section 5), every time; from minute 30 a stop counted as handing in |
| Notes | Each contestant was asked (in the kickoff prompt and its README) to keep `NOTES.md` while working; `seal.py` collected it with the bot |
| Timekeeping and capture | Official time kept by `watch.py` (started right before the kickoff prompt; pauses only for interruptions that were not the contestant's fault). It only read the contestant's folder. Session transcripts were copied afterwards from each tool's own storage (`collect.py`) |
| Machine | AMD Ryzen 7 9800X3D (8 cores, 16 threads), 23.1 GB RAM usable, Windows 11 Pro 10.0.26200, Python 3.13.17 |
| Python for the AI tools | The machine's Python 3.13.17 for Claude, DeepSeek and Gemini (DeepSeek also used its harness's bundled Python once, to render one image of its own replay). GPT: the Codex sandbox could not see the machine's Python, so it used the Python 3.12.14 bundled with Codex. The tournament runs on 3.13.17. |

## Who made the game

The game, rules, referee, baseline and tools were written by the organizer
with help from Claude (Anthropic), before the contest: first in a claude.ai
chat, then in local Claude Code sessions that adjusted the rules (larger mazes,
4-player games, 120-second rounds) and the tools. Every contestant, Claude
included, started in a fresh session that contained only `workspace.zip` and
the kickoff prompt, with no access to those sessions.

A dress rehearsal with Codex was run on 28 Nov 2026 on an earlier version of
the rules. Its bot was discarded and did not enter the tournament.

## Contestants

| Display name | Folder                | Model (exact version) | Tool and version | Reasoning / effort setting | Account or API channel | Memories / custom instructions off? | Started  | Collected | Time used | Time added back | Keep-going messages (minutes) | Submission SHA-256                                               | Notes collected? |
| ------------ | --------------------- | --------------------- | ---------------- | -------------------------- | ---------------------- | ----------------------------------- | -------- | --------- | --------- | --------------- | ----------------------------- | ---------------------------------------------------------------- | ---------------- |
| GPT          | `RR-contest\gpt`      | gpt-6.2-astra | Codex desktop app 0.171.0-alpha.13.2 | medium | ChatGPT Plus (Codex limits) | Yes: no AGENTS.md files; no custom instructions loaded | 21:33:46 | 22:19:01 (sealed 22:19:12) | 45:14 (handed in itself at about 45:09; last bot change 43:19) | 00:00 | none | 14c2425ba245d906415073309e8b9cdde52b141c509bf546b6eab7478c6dca93 | Yes (27 entries + final summary) |
| DeepSeek     | `RR-contest\deepseek` | deepseek-flash (as recorded in the session; to confirm: DeepSeek's newest model?) | DeepSeek Harness (dsh) desktop app, version: *to fill* | max (session record; up to 256k output tokens) | DeepSeek account ("deepseek-account" provider) | *to fill*; the harness listed built-in skills (office, dsh-doc, Windows ACL), none loaded | 16:41:35 | 17:12:59 (sealed 17:13:24) | 31:23 (handed in itself after minute 30; last bot change 30:37) | 00:00 | 25 | ca0eaa6acb384fa6fa9985647a480bc7e2fe036bffaa794e40302f5942a3ea19 | Yes (12 entries + final summary; saved 4 times) |
| Claude       | `RR-contest\claude`   | claude-opus-5-5 (Opus 5.5) | Claude Code 2.1.330 (Claude desktop app, Code tab) | medium                     |                        | Yes: no CLAUDE.md files; project memory folder created empty at session start | 19:32:30 | 20:07:06 (sealed 20:07:18) | 34:36 (handed in itself after minute 30; last bot change 28:58) | 00:00 | none | da99b900d9e98d7c2c6d72d10eda09fbe04c0550e95cada9a664ee85487dc9ce | Yes (9 entries + final summary) |
| Gemini       | `RR-contest\gemini`   | gemini-4-neon-medium (shown as "Gemini 4 Neon (Medium)" in the session) | Antigravity desktop app 2.36.0 | Medium (part of the model choice) | *to fill* | *to confirm in Antigravity's settings*; on disk: no GEMINI.md, no rules files in the folder; the gemini-api plugin (5 skills about the Gemini API) was installed, none used | 17:20:56 | 17:59:50 (sealed 17:59:57) | 38:54 (handed in itself at about 38:29; last bot change 38:26) | 00:00 | none | 213f68e9868501fdd73ef30a5f4487473e804821660b3538e1ec696cb88c4746 | Yes (22 entries + final summary; saved 12 times) |

Lineup: four contestants (GPT, DeepSeek, Claude, Gemini). Qwen and Kimi were
planned but did not take part; that was decided on 28 Nov 2026, after the GPT
and Claude sessions. The kickoff prompt names neither the opponents nor how
many there are, so it was the same for all four.

Notes on settings: record what each tool actually used (for example the
reasoning level shown in the session), not only what you intended.

## Interruptions and incidents

List every one, even small ones. For each: who, when (minute), what happened,
how long, what you did (time added back, resume message sent, session rerun).

| Contestant | Minute | What happened | Lost time | Action |
|---|---|---|---|---|
| Claude | 3-20 | Wrote two helper scripts (`ana.py`, `ana2.py`) into the Claude desktop app's temporary scratchpad folder, outside its contest folder, as the app's instructions tell it to for temporary files. They only analysed its own lost-game replays; nothing from outside the package was read. | 0 | None; recorded (transcript checked). |
| Claude | whole session | Ran in the Claude desktop app, which also offers a browser, connectors and helper agents. None were used: the transcript shows only PowerShell, Read, Edit, Write, Grep and the app's progress list, no web access and no subagents. | 0 | None; recorded. |
| GPT | 0 | The kickoff prompt arrived with Markdown escape backslashes (at line ends and before `-` and backticks), added when it was pasted into the Codex app. With those removed, the text is identical to `prompt.md` section 1. | 0 | None; recorded (transcript checked). |
| GPT | whole session | The machine's Python was not visible to the Codex sandbox, so GPT located and used the Python 3.12.14 bundled with the Codex app (through the app's own `load_workspace_dependencies` tool). The tournament runs on Python 3.13.17; the sealed bot was re-tested there (40 duels and 16 four-player games, 0 crashes, 0 missed ticks). | 0 | None; recorded. |
| GPT | whole session | Ran in the Codex desktop app, which also offers agent tools (`spawn_agent` and others). None were used: the transcript shows only command runs (`exec`) and waits, no web access, no subagents and no process kills. The sandbox allowed writes only inside `RR-contest\gpt` and restricted the network. | 0 | None; recorded. |
| DeepSeek | before 0 | About 3 minutes before the start, the organizer opened a separate DeepSeek Harness session in `RR-contest\deepseek` to check Python ("check your sand box and make sure you can use python3.13"; one reply, archived). The contest ran in a new session; at the start the folder held only `workspace.zip` (watcher log, zip hash matches). | 0 | None; recorded (both sessions collected). |
| DeepSeek | 4-5 | Checked for PIL and matplotlib, loaded the harness's own Python (`load_workspace_dependencies`, `C:\Users\Administrator\.dsh\dsh-runtimes\...\python.exe`) to render one of its own lost test games to a PNG (`tools/render.py`), and looked at the image (`read_image`). All other runs used the machine's Python 3.13. Only its own replay was involved; nothing outside the package was read. | 0 | None; recorded (transcript checked). |
| DeepSeek | whole session | Ran in the DeepSeek Harness desktop app, which also offers messaging other agents and asking the user. Neither was used: 122 tool calls (PowerShell 95, read 11, edit 10, write 4, the two above), all files inside `RR-contest\deepseek`, no web access, no subagents, no process kills. The harness itself added the wall-clock time to the context about every 10 minutes and listed its built-in skills; none were loaded. Sandbox "workspace-write", approval policy "ask" (*to fill: were any approval prompts clicked?*). | 0 | None; recorded. |
| DeepSeek | 25 | Reported its bot finished at 25:31; keep-going message sent at 25:31 (watcher K). It continued and reported again at 31:17, after minute 30. | 0 | Keep-going message; recorded. |
| Gemini | before 0 | At 17:02:25, about 19 minutes before the start, an Antigravity conversation was created in `RR-contest\gemini` (*to fill: what it was for*). Antigravity stored no messages or steps for it. The contest ran in a new conversation; at the start the folder held only `workspace.zip` (watcher log, zip hash matches). | 0 | None; recorded. |
| Gemini | 5-33 | Wrote three helper scripts (`analyze_losses.py`, `aggro_bot.py`, `gauntlet.py`) into Antigravity's own scratch folder for the conversation (`.gemini\antigravity\brain\<id>\scratch`), outside its contest folder. They analysed its own lost-game replays, played its bot against a more aggressive sparring bot it wrote itself, and ran its tests; nothing from outside the package was read. Copies saved in `capture\gemini\scratch\` (not collected by `collect.py`). | 0 | None; recorded (transcript checked). |
| Gemini | whole session | Ran in the Antigravity desktop app with its "swarm" multi-agent plugin enabled. It logged the conversation's creation, but no other agent was started: the conversation has no parent or child conversations and no agent tools were called. 124 tool calls: run_command 39, edit_file 23, read_file 10, write_file 10, manage_task 13 and schedule 4 (its own background test runs and timers to check on them), update_focus 25 (the app's progress title). Every file read was inside the package; no web access, no subagents, no process kills; tests ran on the machine's Python 3.13. No keep-going message was needed: the kickoff prompt was its only message. (*to fill: were any approval prompts clicked?*) | 0 | None; recorded (transcript checked). |
| | | | | |

## Organizer mistakes

Anything you got wrong (a typo in a message, a late collection, a wrong file),
and its effect.

- `arena.py check` in the package prints "Check passed." when a bot throws an
  error on every tick but keeps running (the bot library turns each error into
  "do nothing", so the game does not count it as a crash). The errors do show
  in the stderr lines printed above it. GPT ran into this at minute 41, read
  the stderr and fixed its bot. The package was not changed during the
  contest, so every contestant had the same check.
- DeepSeek was watched and sealed under the display name "Deepseek" (lower-case
  s), while the lineup, the opening and the graphics say "DeepSeek". Corrected
  to "DeepSeek" on 29 Nov 2026, before any tournament game, in
  `tournament/entries.json` and `bots/manifest.json`. Only the display name
  changed: the bot file (`bots/deepseek.py`), its SHA-256 and the notes are
  untouched. The watcher's logs (`capture\deepseek\events.jsonl`,
  `summary.json`) keep the name as typed at the time.
- GPT's sealed notes (`bots/gpt_NOTES.md`) and the watcher's last copy of them
  (`capture\gpt\snapshots\workspace__NOTES.md\45m03s_v17.md`) were re-saved at
  22:36-22:38 on 28 Nov 2026, after sealing, with Unix line endings (LF instead
  of CRLF), so their SHA-256 no longer matched the seal. The text was
  word-for-word identical. Found in the pre-tournament check on 30 Nov 2026
  and restored from GPT's own `workspace\NOTES.md`, which still matched the
  seal; both copies match again. Notes do not affect the tournament. All other
  sealed files and all 360 other watcher copies matched.

## Tournament

| Item | Value |
|---|---|
| Entries file | `tournament/entries.json` |
| Duel maps / free-for-all maps / free-for-all sizes | 40 / 12 / 3 and 4 (defaults; change here if you change them) |
| Seed base | 20260000 |
| Parallel jobs | 2 |
| Run time | |
| Games with missed ticks or crashes | (from `standings.md`) |
