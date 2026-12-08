# Silk Road (Ipak Yo'li) — a learning board game

A board game for 2–4 players, each on their own device. You answer a question to earn your dice roll, and you answer
questions to get out of jail. The board is a 28-tile ring around a map of Uzbekistan. Every answer comes from the
teacher's or learner's own topics (the same question banks that Duel, practice and Octagon use), so playing is
practising.

The game name is a setting (`TD_SILKROAD_NAME` / `TD_SILKROAD_NAME_UZ`). Everything else is original: the tiles, the
region colours (always paired with a shape and a text label), the 16 luck cards, the icons, the texts. The map outline
comes from Natural Earth (public domain), simplified by `scripts/make_silkroad_map.py`.

- [Rules](#rules)
- [Architecture](#architecture)
- [Protocol and what the server never sends](#protocol)
- [Configuration](#configuration)
- [Changing the board](#changing-the-board)
- [Balance and simulation](#balance)
- [Tests](#tests)
- [Operations](#operations)
- [Left out of v1, limits and risks](#limits)

## Rules

**Rooms.** Any logged-in user creates a room. Others join with a 6-character code, a link or a QR code
(`#/silkroad/CODE`), or from the list of open rooms. 2–4 players. The host sets the topics (1–5), the player count, the
answer time (10–60 s, default 20), the starting coins and the game length. The default length is **Auto**: when the
game starts, the server picks 25 rounds if 2 players are seated and 15 rounds for 3–4 (`TD_SILKROAD_ROUNDS_2P`,
`TD_SILKROAD_ROUNDS`), so every player count lands near 20–30 minutes. It counts the players seated at start, not the
room size, so a 4-seat room that starts with 2 people still gets the longer game. The host can instead pick a fixed
number of rounds or "until one player is left". The host can also choose the jail rule and whether the room is listed. A user is in one room at a time.

**A turn.**

1. A question appears for the active player (the others watch the text).
2. **Right answer → roll two dice** and move. The roll is made on the server *after* the correct answer, so you can
   never roll without answering and never roll twice.
3. **Wrong answer or timeout → no roll.** The right answer is shown for a few seconds (a study moment), then the turn
   passes. A wrong answer never costs coins.
4. The tile you land on is resolved (below). At the end of the turn you may upgrade one city.

**Being kind to learners.** After 2 wrong answers in a row the next question is cut to 50/50. Each player also has one
50/50 hint per game (a luck card can give another). From the second correct answer in a row a streak bonus is paid
(+5, +10, … capped at +25).

**Tiles.**

| Tile | Effect |
|---|---|
| Start (corner) | Passing or landing: salary (default 200) |
| City (14) | Unowned: buy it at its price, or decline. Owned by another player: pay rent, or take a **rent challenge** — a question; a right answer halves the rent, a wrong one pays it in full |
| Station (4) | Like a city, but rent depends on how many stations the owner holds (20 / 40 / 80 / 160) and they cannot be upgraded |
| Luck (3) | One of 16 cards: coins ±, move to the nearest station, back to Start, 3 steps back, jail, +1 hint, free upgrade |
| Fact | A short fact card from the topics, plus a small bonus |
| Review | A question you answered wrongly earlier in this game; a right answer pays a bonus (and counts as "fixed" in the report) |
| Tea house | Rest, small bonus |
| Tax | Pay a fixed tax |
| Jail (corner, visit) / Go to jail (corner) | Go to jail sends you to the jail tile |

**Upgrades.** A city you own can be upgraded three times (rent × 3, × 7, × 12). An upgrade needs **both** a correct
answer to a question **and** the coins. One upgrade attempt per turn. Owning every city of a region doubles the base
rent of those cities.

**Jail.** In jail you do not roll. Each turn you get a jail question. A right answer frees you and you roll straight
away. After 3 wrong attempts (1–5, a room setting) you are released automatically, and the game shows the correct
answers to those three questions as a study sheet. With the "fine" rule (`jail_release=fine`) a fine is also charged
when it can be paid; the default rule ("study") has no fine.

**Money.** If you cannot pay, your upgrades are sold to the bank at half price as needed. If that is still not enough
you go bankrupt: you pay what you have, your properties return to the bank and you are out.

**Winning.** The game ends after the last round or when one player is left. The winner has the highest **net worth**
(coins + property prices + coins spent on upgrades). Ties: more correct answers, then fewer wrong answers, then more
coins, then seat order. Players who left or went bankrupt rank below the others, the later exit higher.

**The study report.** At the end every player sees their own report: accuracy, correct / wrong, best streak, fixed
mistakes and the list of questions they missed with the correct answers. History keeps only numbers and question ids
(see [Operations](#operations)); a teacher who hosted a room sees the class results of their rooms.

**AFK.** A player who disconnects has a grace period (60 s), then their turns are skipped. Three turns in a row with no
action remove them from the game (their properties go back to the bank). Leaving a running game eliminates the player.

## Architecture

```
app/silkroad_data.py      the board: tiles, regions, prices, rent tables, luck cards (numbers and ids only)
app/silkroad_engine.py    PURE rules: state + action + rng -> new state + events. No clock, network or database
app/silkroad_settings.py  room settings: validation, limits and the conversion to engine settings
app/silkroad.py           the hub: rooms, WebSocket messages, timers, reconnects, persistence, history
app/silkroad_bots.py      bots and the simulation (used only by tests and scripts)
app/ws.py, app/api.py     /ws/silkroad endpoint and the REST routes; app/config.py has every TD_SILKROAD_* value
static/js/views/silkroad.js     route entry, lazy loaded (stylesheet is loaded with it)
static/js/silkroad/             home, lobby, game, report, board (inline SVG), map, rules (pure), text (the T table),
                                net (WebSocket with reconnect), dom/icons helpers
static/css/silkroad.css
```

- **The server is the only authority.** The engine decides everything: the question order, the dice (OS random via
  `random.SystemRandom`), prices, rent, jail, bankruptcy and the winner. The client only draws the state it receives
  and sends *intents* (`answer`, `roll`, `buy`, …). Which seat acts comes from the connection, never from the message.
- **The engine is deterministic and pure.** `apply_action(state, action, rng)` returns a new state and a list of
  events; with a seeded `random.Random` a game replays exactly. Time is outside: the engine leaves
  `timer = {kind, secs}` in the state, the hub sets the timer and sends a `timeout` action when it fires. That is what
  makes 1000+ bot games and exact unit tests possible.
- **One process, one hub.** Like Octagon, rooms live in memory. A snapshot of every running room is written to SQLite
  at the start of each turn, and on SIGTERM; on start the hub restores rooms and resumes from the start of the turn
  that was running. (A deploy in the middle of a turn replays that turn's question, nothing more is lost.)
- **Reuse.** Accounts and roles, topics and questions (`db.silkroad_bank` samples at most `TD_SILKROAD_BANK_MAX`
  questions from the chosen topics), the emoji avatars, the QR encoder, the WebSocket limits, rate limiter, metrics and
  error reporting all come from the existing code.
- **Concurrency.** Two clients acting at once is safe: every `act` carries `seq`, the step the client has seen. If
  `seq` does not equal the server's step the action is dropped and the client gets the current state (a silent
  resync). So a double tap, two open tabs or a late message cannot apply an action twice. A new connection from the
  same user replaces the old one (the old one is closed with 4001 and shows "the room was opened in another window").
- **Per turn cost.** The engine costs about 8–11 µs per action (200 bot games per player count, no invariant checks):
  ~110 / 170 / 225 actions and 0.9 / 1.6 / 2.4 ms for a whole 2 / 3 / 4-player game. The hub's own work is building one
  state view per player per action.

## Protocol

WebSocket `/ws/silkroad`, JSON `{"t": type, "d": data}`, `PROTOCOL_VERSION = 1`.

| Client → server | |
|---|---|
| `join {v, code, av?}` / `watch {v, code}` | enter a room as a player / as a spectator (version checked here) |
| `leave`, `av {i}`, `settings {…}`, `start`, `kick {id}` | lobby actions (host only: settings, start, kick) |
| `act {v, seq, a, choice?, tile?}` | a game action: `answer hint roll buy decline pay challenge upgrade end_turn continue` |
| `rooms:sub` / `rooms:unsub` | live list of open rooms |
| `sync {c}`, `ping` | re-send state / keep alive |

| Server → client | |
|---|---|
| `s {…}` | the state: `seq`, `rev`, `status`, `host`, `settings`, `topics`, `seats`, `you`, `now`, `end` (phase deadline, ms), `game` (public view), `ev` (events of the last action); `board`, `qr`, `joinUrl` only in a connection's first frame |
| `e {c, m}` | an error with a short code (`version`, `code`, `full`, `started`, `busy`, `rate`, `host`, `phase`, `turn`, `choice`, …) |
| `k {r}` | the connection was closed for a reason (`replaced`, `kicked`, …) |
| `rooms`, `sync`, `reload` | open rooms, a requested state, "the site was updated — reload" |

**What the server never sends.** The correct answer of a question that is still open, the queue of upcoming
questions, the order of the luck-card deck, and a dice value before it is rolled. After a question resolves the answer
is in `reveal`; the next question is only in the state once it is the current one. The browser E2E checks this on real
WebSocket frames, not on the code (see [Tests](#tests)). A player's list of missed questions goes only to that player.
The test hook that lets a host set dice values exists only with `TD_SILKROAD_TEST_HOOKS=1`.

**Limits.** Messages over 2048 bytes close the connection. 40 messages per 10 s per connection (close 4008, the client
reconnects). Wrong room codes: 20 per 5 min per IP. Room creation: 10 per 10 min per user, at most 2 unfinished rooms
per user, 300 rooms on the server, at most 6 sockets per user. Codes use a 31-character alphabet without look-alikes
and come from `secrets`. All text from users (nicknames, topic names, questions) is rendered as text, never as HTML.

**REST.** `GET /api/silkroad/info`, `GET`/`POST /api/silkroad/rooms`, `GET /api/silkroad/rooms/{code}`,
`POST /api/silkroad/quick`, `GET /api/silkroad/history`, `GET /api/silkroad/hosted`,
`GET /api/silkroad/history/{id}/missed`. All need a login.

## Configuration

Every number a teacher or an operator may want to change is a `TD_SILKROAD_*` setting with a default and a validated
range (`python run.py --check-config` fails on an invalid value). The full table is in the
[README](../README.md#sozlamalar-muhit-ozgaruvchilari). In short:

| Group | Settings |
|---|---|
| Name | `TD_SILKROAD_NAME`, `TD_SILKROAD_NAME_UZ` |
| Room defaults and limits | `…_QTIME(_MIN/_MAX)`, `…_COINS(_MIN/_MAX)`, `…_ROUNDS`, `…_MAX_ROUNDS`, `…_TOPICS_MAX`, `…_BANK_MAX` |
| Rules | `…_SALARY`, `…_SEAT_BONUS`, `…_STREAK_STEP/_CAP`, `…_MERCY_AFTER`, `…_HINTS`, `…_JAIL_FAILS/_RELEASE/_FINE`, `…_SELL_RATIO`, `…_UPGRADES_PER_TURN` |
| Timers | `…_DECISION_SECS`, `…_REVEAL_SECS`, `…_STUDY_SECS`, `…_ROLL_SECS`, `…_MANAGE_SECS`, `…_INFO_SECS` |
| AFK | `…_AFK_GRACE`, `…_AFK_LEAVE` |
| Capacity and abuse | `…_MAX_ROOMS`, `…_MAX_ROOMS_PER_USER`, `…_LOBBY_TTL`, `…_PLAY_TTL`, `…_ENDED_KEEP`, `…_FAIL_LIMIT/_WINDOW`, `…_CREATE_LIMIT`, `TD_WS_SILKROAD_*` |
| Tests only | `TD_SILKROAD_TEST_HOOKS` — **never in production** |

Prices, rent, the rent multipliers, station rent and the monopoly multiplier are part of the board, not environment
settings: they live in `app/silkroad_data.py`.

## Changing the board

`app/silkroad_data.py` is the single data file; its docstring repeats these steps.

- **Change a price or rent** — edit the tile (`_city(id, region, provinces, (lon, lat), price, rent, upgrade_cost)`),
  then re-run the simulation (below).
- **Add or replace a city** — replace one of the filler tiles (luck / fact / tax / rest / review) with a `_city(...)`
  and add its name to `T.tiles` in `static/js/silkroad/text.js`. The tile count and the corners do not change. Every
  region needs at least 2 cities; `D.check_board()` and the tests check this and the unique ids.
- **Add a region** — add it to `REGIONS` (colour index 0–6; for an eighth colour add `--sr-r7` in
  `static/css/silkroad.css`, and a pattern/shape in `static/js/silkroad/board.js` so the colour is never the only cue) and give
  its name in `T.regions`.
- **Add a luck card** — add `{id, fx, n}` to `CARDS` (`fx`: `coins`, `station`, `start`, `back`, `jail`, `hint`,
  `upgrade`) and its text to `T.cards`. A new `fx` needs a branch in `_luck` in the engine.
- **A different number of tiles** — change the corner positions in `silkroad_data.py` (`START`, `JAIL`, `REST`,
  `GOJAIL`) **and** `tileRect` / `NTILES` in `static/js/silkroad/board.js` and `rules.js` (now 6 tiles between corners).
- **Texts and languages** — every visible string is in the one `T` table (`static/js/silkroad/text.js`); nothing is
  written in the UI code (`tests/test_silkroad_i18n.py` fails on an Uzbek sentence in code, on a missing key for any
  tile, card, region, error code or event, and on unused keys). To add a language, copy the table; the server only
  sends ids and codes.
- **The map** — `python3 -I scripts/make_silkroad_map.py --src <natural-earth admin-1 geojson>` regenerates
  `static/js/silkroad/map.js`. Do not edit that file by hand.

## Balance

`python3 scripts/silkroad_sim.py` plays seeded bot games and checks the invariants after every action (the coin ledger
adds up, no phase is stuck, nobody is left at a negative balance, and so on). The result below is 3000 games
(1000 per player count) at the defaults (Auto length: 25 rounds for 2 players, 15 for 3 and 4), seed 1:

| Players | Avg. turns | Avg. rounds | Model-based length | p10 – p90 | Ended by | Games with a bankruptcy |
|---|---|---|---|---|---|---|
| 2 | 49.4 | 24.7 | 22.0 min | 18.5 – 25.4 | rounds 947, last standing 53 | 5.3 % |
| 3 | 44.9 | 15 | 20.5 min | 17.8 – 23.2 | rounds 997, last standing 3 | 3.9 % |
| 4 | 59.8 | 15 | 27.6 min | 24.2 – 30.7 | rounds 1000 | 6.5 % |

The number of rounds sets the length, and a round has one turn per player, so a 2-player game is shorter at the same
round count. The lobby offers Auto, 8 / 10 / 15 / 20 / 25 / 30 / 40 rounds or "until one player is left"; the same
model gives (400 games each, minutes):

| Players | 10 rounds | 15 | 20 | 25 | 30 |
|---|---|---|---|---|---|
| 2 | – | 13.4 | 17.7 | 21.9 | 25.8 |
| 3 | 13.7 | 20.6 | 27.3 | – | – |
| 4 | 18.4 | 27.5 | – | – | – |

A flat 15 rounds would land in the 20–30 minute range for 3 and 4 players but leave 2 players at about 13 minutes.
That is why the default is Auto: 25 rounds for 2 players (`TD_SILKROAD_ROUNDS_2P`) and 15 for 3–4
(`TD_SILKROAD_ROUNDS`), resolved from the players seated when the game starts (`silkroad_settings.auto_rounds`).

Fairness: win share by seat with identical bots is 49.2 / 50.8 % (2 players), 32.3 / 33.2 / 34.5 % (3) and
22.5 / 28.7 / 23.2 / 25.7 % (4). Skill matters: with three opponents at 60 % accuracy, a player answering 30 / 50 / 70 /
95 % right wins 8 / 27 / 45 / 76 % of the time (33 % is even). Against three identical cautious bots a tycoon style wins
32 %, cities-only 29 %, careful 25 %, collector 11 %, a player who never buys 2.6 % (25 % is even).

What was tuned: a small coin bonus per seat (`TD_SILKROAD_SEAT_BONUS`, 25 per seat index) offsets the advantage of moving
first, and the streak bonus is capped (5 per extra answer, at most 25) so that strong learners do not snowball. The
length model assumes ~12 s per answer, 5 s per roll, 6 s per buy decision and ~80 % of each reveal; real classes will
differ. Treat the minutes as an estimate and use `rounds` to shorten or lengthen a game.

## Tests

| What | Where |
|---|---|
| Engine rules, one by one, with seeded dice | `tests/test_silkroad_engine.py` |
| 1000+ bot games with invariants and the tuned ranges | `tests/test_silkroad_sim.py`, `scripts/silkroad_sim.py` |
| Hub: rooms, seats, host actions, reconnect, AFK, snapshots, limits, no leaks (with a fake clock) | `tests/test_silkroad_hub.py` |
| REST, WebSocket over a real socket, roles, rate limits | `tests/test_silkroad_api.py`, `tests/test_octagon_security.py` |
| Texts: every id has a text, no hardcoded sentences | `tests/test_silkroad_i18n.py` |
| Client preview rules (`rules.js`) in Node, and against the engine | `tests/js/silkroad.test.js`, `tests/test_silkroad_rules_js.py` |
| Bundle budget (≤ 150 KB gzip for the route, and no Silk Road code in the main app, `/play` or other games) | `scripts/bundle_budget.py` |
| Browser E2E (Playwright, real server, 2–4 contexts) | `e2e/silkroad.e2e.js`, `e2e/silkroad.scenarios.js` |

`tests/test_silkroad_rules_js.py` feeds random ownership states to both the engine's `rent_of` / `upgradable` and the
Node build of `rules.js` and compares the numbers, so the previews in the buy and upgrade sheets cannot drift away from
the server.

The browser E2E (`node e2e/silkroad.e2e.js`; `ONLY=main3,rules` picks scenarios) starts its own server and plays real
games:

1. **main3** — a full 3-player game on a phone viewport (360 × 740, touch): create, join by code and by the QR link (a
   logged-out visitor is sent to log in and comes back to the room), settings sync, start, turns, a wrong answer (no
   roll), buy, rent with the rent challenge (half and full rent), upgrade, jail and release, the end, every player's
   study report and the saved history.
2. **rules** — station rent scaling, the hint, the 50/50 mercy rule, jail with 3 failed attempts and the study sheet.
3. **bankrupt** — 50 starting coins: no purchase offer when you cannot afford the city, a tax larger than the player's
   coins (pays only what exists, bankrupt), the last player standing wins, the coin ledger adds up, both reports and the
   history. (Selling upgrades to pay a debt is covered by the engine tests.)
4. **reconnect** — reload in the middle of a turn, in a question and in jail; the same user in a second window
   (newest connection wins); the server stopped and started again; AFK skipping; two clients sending the same action at
   once.
5. **tamper** — forged and malformed messages, another seat's actions, a spectator or a non-host acting, the dice hook
   without the flag, oversize and flooding, double actions, and the network traffic scan below.
6. **escape** — a topic whose name, and a question whose text and options, are HTML (`<img onerror>`, `<svg onload>`,
   `<script>`): the home list, the lobby, the question and reveal sheets and the final report must show it as literal
   text, with no injected element and no script run.
7. **responsive** — every screen at 360 / 375 / 768 / 1280 px: no horizontal scroll, touch targets ≥ 48 px, dark mode and
   reduced motion, a screenshot of each.
8. **regression** — login, role menus, Duel, practice, ranking, the Games panel, the admin panel, Octagon `/play`, and the
   teacher's class results.

A full run is 357 checks in about 3.5 minutes on a developer machine. On top of that, every WebSocket frame of the whole
run is scanned (622 state frames, 293 question frames and 390 frames from before a roll in the last full run): no field with the correct answer in a question, a
question text only for the current question, and a dice value only after the roll. The run fails on any browser
console error and on any `Traceback` / `ERROR` in the server log. Screenshots go to `e2e/screenshots/`
(`OUT=<dir>` to change); use `FONTCONFIG_FILE=$PWD/e2e/fonts-ci.conf` to match the CI font.

The E2E driver decides what to press from the screen itself (`data-phase`, `data-mine`, `data-round`, `data-turn` on
`.sr-game`, and the open sheet), never from the network frames it also records: a frame can reach the test process
after the page has already moved on, and a scenario that stops at a given turn would then, on a slow machine, answer one
turn too many. If a run stalls, the failure message lists every window's round/turn/phase/step, the last answers and
events, the steps that took more than 3 s, and the path the game took.

## Operations

- **Logs** (`testduel.silkroad`): `Silk Road ABC234 yaratildi: 2 mavzu, 3 o'yinchi, egasi #7`, and when a game ends. Nicknames,
  logins, questions and answers are not logged.
- **Metrics:** `silkroad_rooms`, `silkroad_rooms_playing`, `silkroad_players_connected`, `ws_in_total{ws="silkroad"}`,
  `silkroad_handle_ms`; errors go to `testduel.errors` as `silkroad_ws` and friends.
- **Restart and deploy:** on SIGTERM the hub writes all rooms, closes sockets with 1012 ("restarting", the client shows a
  banner and reconnects) and exits; the new process restores rooms and resumes at the start of the running turn.
- **Stored data:** running rooms (a snapshot, removed when the room ends) and, per finished game, the room code, the host,
  the topic ids and names, the number of players and rounds, and per player: place, net worth, correct, wrong, best streak
  and the **ids** of the missed questions. No answers, no nicknames. Deleting a user nulls their `user_id`.
- **Never enable** `TD_SILKROAD_TEST_HOOKS` outside tests: it lets a room host choose the dice.

## Limits

**Left out of v1:** trading between players and mortgages. Both are deliberately absent. The extension point: a new
action in `PLAYER_ACTIONS`, a phase in `PHASES` and the handling in `_dispatch` (engine); the action name in
`ACT_FIELDS` and the fields it may carry (hub); a sheet in `static/js/silkroad/game.js` and texts in `T`. Nothing else
needs to change, because the hub already forwards any validated action to the engine and ignores the rest.

**Behaviour you may not expect:**

- Doubles give no extra turn. Dice are two six-sided dice summed.
- The Review tile uses only the questions this player missed *in this game*, not older history. With none, it behaves
  like a Fact tile.
- Questions without an explanation field show only the correct answer in the study moment.
- The open-room list is pushed by the Silk Road hub itself; it does not reuse the Duel lobby's list.
- Phones show the board zoomed on the active token (the zoom buttons and a fit-to-screen button are there); the tokens
  can cover part of a corner tile's label.

**Not verified here:** the real play time for human players (the minutes above come from a model of human speed);
touch behaviour on physical phones (Chromium's touch emulation was used); scanning the QR code with a phone camera
(the E2E opens the exact link the QR encodes, and `tests/test_qr.py` checks the encoder, which Octagon already uses);
load with many rooms at once (the engine is cheap, but the hub and WebSocket fan-out were not load tested).
