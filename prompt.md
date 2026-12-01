# Messages sent to the contestants

Paste these exactly. Every contestant gets the same words; do not add anything
else during the session. Record every message you send in `CONDITIONS.md`.

## 1. Kickoff prompt

Start a **new session** in the contestant's coding tool, in an empty folder
that contains only `workspace.zip` (built with `python make_player_pack.py`).
Send this as the first and only message:

````text
Write the strongest bot you can for Ricochet Rumble, a maze tank game where bullets bounce off walls. Your opponents are bots written by other top AI models, and they may plan deliberate tactics. The baseline bot is a medium-strength, conventional bot and is the 0 line of the official ratings; beating it does not mean your bot is strong enough.

The official tournament has 1v1 games (every pair of bots on every map, from both sides) and free-for-alls with 3 and 4 players (every group of 3 and every group of 4, seats rotated). Ratings are Bradley-Terry with the baseline fixed at 0; overall rating = 60% 1v1 + 40% free-for-all.

Unzip workspace.zip, run `python clock.py`, read README.md and RULES.md, then start.

Session rules:
- You have 45 minutes. You may hand in from minute 30. At minute 60 your entry is collected no matter what. Handing in early gives no advantage: only your bot's strength counts. If you think you are finished, try another idea.
- Whatever is in workspace/submission/bot.py when time is up is your entry. Do not leave it broken for long.
- Keep workspace/NOTES.md up to date while you work, as README.md describes: your thoughts, results and anything that goes wrong.
- You may use local tools, play games and study replays. No internet. Do not get help from other models: no subagents, no Task or Agent tools, no background agents. Do not look at anything outside this package.
- Other programs are running on this machine. Only stop processes you started yourself, by process ID. Never kill processes by name.
- Do not ask me questions and do not wait for my confirmation.
- Optional: your bot may send short "say" text and "draw" lines. They are shown on screen in the video and do not affect the score.

When you finish, describe your strategy in a few sentences.
````

## 2. Pre-match trash talk

A **separate new session** per model, before or after the contest (not inside
the contest session). Send only this; use only the first reply.
Fill `{opponents}` with the display names of the other contestants.

````text
You are entering an AI coding contest. Each AI writes a bot for Ricochet Rumble, a maze tank game where bullets bounce off walls and your own bullets can destroy you. The bots then play thousands of 1v1 and free-for-all games with 3 and 4 tanks. Your opponents: {opponents}.

The camera is on you. Give one line of trash talk, at most 25 words: aimed at one opponent, at everyone, or at the contest. Be bold or funny, but no personal attacks. Output only the line.
````

## 3. Post-match review

In the contestant's **original contest session**, after the standings are final.
`{result}` is that bot's rank, overall rating, 1v1 score and 3-player and
4-player average place; `{line}` is its own trash-talk line; `{standings}` is the full table
from `standings.md`.

````text
The tournament is over and the results are in.

Your result: {result}

Before the contest you said: "{line}"

Give a short review, at most 150 words in total:
1. The best decision you made.
2. Your biggest mistake, and why it happened.
3. Which opponent surprised you, and why.
4. A response to your pre-match line.
5. One sentence to one opponent.

Do not change any files or run any code. Answer in text only.

{standings}
````

## 4. Resume message

Only after an interruption that was not the contestant's fault (quota ran out,
server error, the tool crashed, a tool call was blocked by the system). Stop
the clock first, add the lost time back, then send:

````text
{reason} This was not your fault. The lost time has been added back; please continue from where you stopped.
````

`{reason}` is one of:

- `The session stopped because the usage quota ran out.`
- `The connection dropped because the server was overloaded.`
- `A tool call was blocked by the system and the session stopped.`
- `The tool itself crashed.`

## 5. Keep-going message

Coding agents often end their turn and report back long before their time is
up. The rule, the same for every contestant:

- If a contestant ends its turn (reports back, says it is done, or sits idle
  waiting for you) **before minute 30**, send this message, unchanged except
  for the minute.
- Send it every time that happens before minute 30. There is no limit.
- From minute 30, ending the turn counts as handing in. Do not send it; seal
  the entry.
- Send nothing else. Record every time you send it (minute) in `CONDITIONS.md`.

`{minute}` is the official time used, rounded down (for example `7`).

````text
Time is not up: you are at minute {minute} of 45. Keep improving your bot.
````
