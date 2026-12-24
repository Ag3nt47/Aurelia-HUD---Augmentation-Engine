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
from the app you are working in.

![Resting on the deploy event: lines run to the minute it lines up with on the chart, labelled CAUSAL SUSPECT, and to the commit card, labelled SAME ENTITY.](../../media/storyline-cross-reference.png)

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
| `wire_bus.py` | The local socket: greeting, ownership, routing, replay, limits | no |
| `storyteller.py`, `emit.py` | Build a scene in Python; send one from code or the command line | no |
| `briefing.py`, `journal.py`, `layout.py`, `themes.py` | The script, when to speak, the story so far, window placement, tokens | no |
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

A theme is a token dict (`themes.py`). A JSON file with the same keys, and optionally
`"extends": "glass"`, replaces any of them, which is how a theme from the shared design bundle
is applied without touching the drawing code.

## Tests

```sh
npm ci --ignore-scripts && npm test                 # the schemas against every fixture
python -m pip install -e ".[test]" && python -m pytest   # the models, the bus, the HUD, end to end
```

The HUD tests draw without a display. They cover every component and theme, the briefing order,
focus in both directions, expiry, quiet hours, and a provider, the bus and the HUD over a real
socket.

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
