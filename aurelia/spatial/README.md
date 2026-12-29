# Storyline scenes

The first running part of the Aurelia HUD in Python: an app sends a **storyline**, and Aurelia
opens it as linked windows beside what you are looking at, draws leader lines between the
elements that match, and tells it to you one beat and one window at a time.

![A storyline being told: the chart and the timeline are open, a line runs from the deploy to the minute latency rose, and the caption bar shows the second of four beats with its source.](../../media/storyline-briefing.png)

These pictures are the real code drawn without a display (Qt's offscreen platform) over a plain
backdrop. They have not yet been recorded on a Windows or macOS desktop; see **Not yet
verified** below.

## Run it

Python 3.11 or later.

```sh
python -m pip install -e ".[hud]"        # add ,voice for spoken briefings
python -m aurelia.spatial --demo         # the HUD, plus a sample storyline
python -m aurelia.spatial --demo cards   # the HUD, plus four linked cards
```

| Option | Effect |
|---|---|
| `--theme NAME` | `aurelia` (default), `netrunner`, `glassos`, `retro84`, `glass`, or the path of a token file |
| `--mute` | Captions only, no voice |
| `--quiet 22:00-07:00` | Between these hours a storyline waits in the dock as a pill |
| `--no-motion` | No animation |
| `--no-journal` | Do not keep the story-so-far file |
| `--join` | Plug into a bus that is already running rather than hosting one |
| `--port N` | The bus port on this computer (default 8765) |
| `--demo [NAME]` | Open a sample when the HUD is up: `story` (the default), `cards`, `answers` or `plan` |

Aurelia sits in the notification area: **Brief me on the story so far**, **Voice off**,
**Snooze for 30 minutes**, **Theme**, **Clear the storyline journal**, **Quit**.

Send it a storyline from another terminal:

```sh
python -m aurelia.spatial.emit wire/scene/v1/fixtures/scene-spawn.json --wait 30
```

## What you see

| Phase | What happens |
|---|---|
| **Triage** | A reticle at the anchor and one line of hypothesis in the caption bar; a `TRIAGE` pill in the dock. |
| **Chain** | Each window arrives in three steps: a line sweeps out from the anchor, the box opens across then down, the content fills in. With a briefing, a window opens when its beat is told. |
| **Compare** | Rest the pointer on a point, a row, an event or a pin and a line pulses to every match in the sibling windows. Click to lock it. A second dataset or a new window joins the storyline in place. |
| **Resolve** | The windows fold back to a line and run home to one summary pill on the right edge. Click the pill to read the storyline again. |

Each window has a tick (acknowledge: fold the whole storyline away) and a cross (close this
window) in its header, and can be dragged by the header. Windows never take keyboard focus
from the app you are working in. The one exception is a `form` card, which takes it when you
click into one of its fields and at no other time.

![Resting on the deploy event: lines run to the minute it lines up with on the chart, labelled CAUSAL SUSPECT, and to the commit card, labelled SAME ENTITY.](../../media/storyline-cross-reference.png)

## Cards

A window can also hold a **card**: one of the twelve kinds below, which are the kinds
Consilium's AIs draw in its chat. A card is data only, checked on arrival like every other
window, and drawn from the theme's tokens.

![Four cards from one storyline: resting on the checkout row of the table lights the checkout bar of the chart, and lines run to the failed count and the failed step.](../../media/storyline-cards.png)

| Component | Shows | You can point at (its keys) |
|---|---|---|
| `chart` | Lines, areas, bars or points for up to 8 series on one axis, with a legend and a readout of what the pointer is on | a category, or the x a point sits at |
| `table` | Up to 300 rows. Long cells wrap to three lines; click a column heading to sort by it, again for the other way, a third time for the order it came in | a row |
| `stats` | Up to 24 numbers as tiles, each with an optional unit, bar, state and note | a number, by its label |
| `steps` | A run of steps, each done, doing, to do, failed or skipped, with its command, output and time | a step |
| `kanban` | Columns of cards | a card |
| `tree` | Tasks under tasks, each with its owner and status | a task |
| `matrix` | A grid of results: pass, fail, warn, skip or running, counted underneath | a row |
| `schedule` | Dated items as bars on a calendar axis, milestones as diamonds | an item |
| `poll` | A question and its options. Pick, then **Send vote** | an option |
| `form` | Up to 16 fields: text, longer text, a number, a choice from a list, a tick. **Send** when what is marked `*` is filled in | a field |
| `diff` | Proposed changes, the old lines over the new. **Accept** or **Reject** each one, or all at once, then **Send decisions** | a change |
| `approval` | What an app wants to do, how risky it says that is, the command, what it affects and how to undo it, with three fixed answers | an answer |

What a card on the HUD has that a card in a chat does not:

- **Keys everywhere.** Every row, point, step, task, option and field can be pointed at. Rest on
  a table row and the matching point lights up in the chart beside it, with a line between them;
  the same works from the chart back, from a provider's `SYNC_FOCUS`, and for a briefing beat
  that points into a card. Two cards that show the same thing under the same name need no link.
- **In-place updates.** When a newer version of a card arrives, the window stays where it is and
  its content changes, and a focus you locked stays locked.
- **Room for a lot.** A card that is longer than its window scrolls with the wheel, and
  whatever a link, a focus or a beat points at is brought into view by itself.
- **Told like the rest.** With no beats from the provider, Aurelia says what each card holds:
  the highest value of a chart, which step failed, what an approval asks for.

**Answers are reports.** A vote, a filled-in form, a reviewed change and the answer to an
approval card each go back to the app that sent the card as one `USER_ACTION`, once, and do
nothing else. An approval card says so on its face: "Your answer is reported to the app that
asked and does nothing else. It approves and runs nothing here." Aurelia's own approval path is
separate and is not touched by a card. A card opened again from the dock after its storyline
ended is for reading only.

**A form never asks for a secret.** A field whose id or label reads like a password, a key, a
token, a PIN or the like refuses the whole scene, and every form says: "What you enter is
reported to the app that asked. Do not enter passwords or keys."

The other samples show the rest: `--demo answers` is a change to review with an approval, a
vote and a form; `--demo plan` is a board, a task tree, a results grid and a schedule about the
same four pieces of work. `--demo cards` sends a newer version of two of its cards after thirty
seconds, to show an update in place.

Not carried from Consilium: `diagram` (Mermaid source, which Qt cannot draw without a web
engine), `model` (3D) and `dashboard` (a layout of other cards with no data of its own; each
of its cards goes to the HUD by itself). Its `map` card is shown by the existing `map_pin`, and its `timeline`
is `schedule` here. The field-by-field mapping is in
[the contract](../../wire/scene/v1/README.md#consiliums-cards).

## Briefings

A storyline is told in order. A provider may send its own beats; when it sends none, Aurelia
writes them from the scene: what each window shows, then what ties the windows together.

- **One at a time.** A second storyline opens at once and is told after the first.
- **Sourced.** The caption bar names the app the storyline came from and any sources it gave,
  with their times.
- **It follows the thread.** A storyline that returns after being resolved opens with how it
  ended ("Following up on …"). **Brief me** tells the day so far: what was resolved, how, and
  what is still open.
- **Yours to quieten.** The caption bar has back, pause, next, voice off and stop. Voice off
  carries on in captions. During quiet hours or a snooze nothing opens or speaks: the storyline
  waits as a `NEW` pill until you click it. Your settings always win over what a provider asks.
- **A briefing never acts.** It points and tells. A choice you click is reported to the app
  that asked, and runs nothing.

Speech uses the computer's own voices through Qt's text-to-speech add-on (`PySide6-Addons`).
Without it, each beat is captioned and held for as long as it takes to read.

The story so far is kept in `storylines.jsonl` in Aurelia's data folder, readable by you only:
the id, title, provider, times and summary of each storyline, never a window's contents. It
holds the newest 200 and can be cleared from the menu or switched off with `--no-journal`.

## How it fits together

```
provider (Consilium, a script)                              Aurelia HUD
  │  SCENE_SPAWN / SYNC_FOCUS / SCENE_RESOLVE                   ▲
  ▼                                                             │
wire_bus.py  ── ws://127.0.0.1:8765, token from scene-bus.json ─┤
  ▲                                                             │
  │  SYNC_FOCUS / USER_ACTION / WINDOW_CLOSED / SCENE_RESOLVE   ▼
                                                wire_client.py  (socket thread → Qt signals)
                                                scene_manager.py (storylines, focus, expiry)
                                                 ├─ narrator.py + briefing.py (the telling)
                                                 ├─ animator.py   (sweep → expand → populate)
                                                 ├─ link_overlay.py (leader lines, click-through)
                                                 ├─ dock.py       (pills, caption bar)
                                                 └─ widgets/      (one view per component)
```

| Module | Job | Needs Qt |
|---|---|---|
| `schema.py` | The contract as Python models, and the rules a schema cannot state | no |
| `cards.py` | `scene_from_card`: one Consilium card as a one-window scene | no |
| `wire_bus.py` | The local socket: greeting, ownership, routing, replay, limits | no |
| `storyteller.py`, `emit.py` | Build a scene in Python; send one from code or the command line | no |
| `briefing.py`, `journal.py`, `layout.py`, `rails.py`, `themes.py` | The script, when to speak, the story so far, how large windows are, the columns at the edges they stand in, tokens | no |
| `scene_manager.py`, `narrator.py`, `animator.py`, `link_overlay.py`, `dock.py`, `widgets/` | The HUD | yes |

The contract, with every field, is in [`wire/scene/v1`](../../wire/scene/v1/README.md).

### Consilium

Consilium plugs in as the provider `consilium` and keeps to that role. Its AIs are told how to
write a scene only while this bus is up; it checks what they write against a copy of
`scene.schema.json` taken unchanged from this repository, sends it here, and shows a small chip
in its chat. It draws no scene of its own. Resting on a line in that chip points the HUD at the
element, resting on an element here lights the line there, and a choice picked here is reported
to the AI that drew the scene. While Consilium is reading a reply aloud it asks for
`voice: "off"`, so only one of the two speaks. When the contract changes, Consilium re-copies it
with its `scripts/sync-aurelia-scene.mjs`.

Consilium's own cards are not sent here yet. What is ready for that is on this side: the twelve
card components, `aurelia.spatial.cards.scene_from_card`, which turns one card as Consilium's
checker emits it into a `SCENE_SPAWN`, and the mapping written out in the contract for
Consilium's JavaScript to mirror. `tools/consilium-cards.mjs` runs Consilium's real checker over
examples of every kind of card and saves what it emits as a fixture, and the tests hold this
side to that fixture, so the two cannot drift apart unnoticed.

A theme is a token dict (`themes.py`). A JSON file with the same keys, and optionally
`"extends": "glass"`, replaces any of them, which is how a theme from the shared design bundle
is applied without touching the drawing code. A chart's series take their colours from the
theme's `series` token, in order and never from a payload; the colours that mean a warning are
kept for warnings.

## Tests

```sh
npm ci --ignore-scripts && npm test                 # the schemas against every fixture
python -m pip install -e ".[test]" && python -m pytest   # the models, the bus, the HUD, end to end
```

The HUD tests draw without a display. They cover every component and theme, the briefing order,
focus in both directions, expiry, quiet hours, and a provider, the bus and the HUD over a real
socket. For the cards they also cover what each one refuses and why, its keys, answers by mouse
and keyboard, an update in place, and every example of Consilium's cards through the bridge.

`python -m pytest` also checks that the Consilium fixture is current when it finds a Consilium
checkout in a folder named `consilium-ai` beside this repository, or wherever
`CONSILIUM_CHECKOUT` points, and skips that one check when it finds none.

## Not yet verified

- **On a real desktop.** Click-through of the line overlay, always-on-top behaviour and focus
  handling are set with Qt's standard window flags and have only been exercised offscreen on
  Linux. They need checking on Windows 10/11 first, then macOS.
- **Several monitors with different scaling.** The line overlay is one canvas across the
  virtual desktop.
- **Speech.** The spoken path was not run: the build machine has no speech engine. The timing
  and caption path that replaces it is tested.
- **The reticle.** The anchor is the pointer or the coordinates a provider gives. It is not yet
  joined to the Windows prototype's lock-on.
- **Typing into a form on a real desktop.** A form window takes the keyboard when clicked and
  the others never do. That, the drop-down list of a choice field, and giving the keyboard back
  to the app you were in have only been driven by simulated clicks and keys offscreen.
- **Cards on a real compositor.** Scrolling with a real wheel or trackpad, leader lines
  following a card as it scrolls, and how the translucent themes read over a busy desktop were
  checked in offscreen pictures only.
- **Consilium's side.** Consilium does not send its cards here yet, so the bridge has only been
  run in this repository's tests, against what Consilium's checker emits.
- **Large cards.** The biggest payload the contract allows for each card lays out and draws in
  well under a second here. That was measured on one machine, without a display.
