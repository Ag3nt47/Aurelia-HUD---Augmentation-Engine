# Widgets

One small window at the edge of the HUD for one thing worth seeing, opened by a single call: from a model, from a program on your computer, or by your word.

## How to say it

| Say or type | What happens |
| --- | --- |
| "show me the cpu meter", "watch the memory of blender", "watch the memory as a chart" | A figure or a chart that keeps itself up to date, every three seconds |
| "pin that", "unpin that" | It stays until you dismiss it, or goes in a while |
| "make it bigger", "make it smaller", "make it normal again" with the pointer on it; "make that card bigger" | Its size |
| "close that", "close the build card" | It goes |
| "bring it back" | The window closed last comes back (the last eight are remembered) |

"That" is the window under the pointer, or the one that came up in the last minute. When neither is there, the words mean what they always did.
Words that have a meaning of their own ("close this window", "remove this", "hide that", "make it bigger"), and all with "this", are hers only while the pointer is on her window: otherwise they go to the program in front or to what the reticle is on.
"Open the network monitor" starts a program, as before. Say "show me" for a widget.

Measured are: processor, memory, graphics card, graphics memory, its heat, battery, disk, network, and the processor or memory one program takes. What your computer does not tell is said plainly.

## The call

```json
{"action": "spawn_widget", "type": "metric_card", "title": "Build", "data": {"value": 42, "unit": "s"}, "position": "top_right", "ttl_seconds": 30}
```

- `action`: `spawn_widget`, `update`, `pin`, `resize`, `dismiss`. The title is what a widget goes by in later calls.
- `type` and its `data`:

| Type | Data |
| --- | --- |
| `metric_card` | `{"value", "unit", "note"}`, or `{"items": [...]}`, or `{"cpu": 12, "ram": 40}` |
| `chart` | `{"kind": "line", "categories": [...], "series": [{"name", "values"}]}`, or a plain list |
| `code_diff` | `{"file", "before", "after"}`, or `{"diff": "a unified diff"}` |
| `alert`, `text` | `{"message", "severity"}`, or a plain text |
| `table`, `list`, `steps`, `facts`, `timeline`, `map` | rows, items, steps, name and value, events, points with `lat` and `lon` |

- `position`: windows stand in two columns, left for how things are, right for what is being looked into. `top_right` and `bottom_right` both mean the right column: where in it a window stands is worked out, so that nothing lies over what you look at.
- `ttl_seconds`: 5 seconds to a day, 30 if left out; `0` or `null` for until it is dismissed. It does not go while the pointer is on it.
- `{"source": "cpu"}` in the data of a `metric_card` or a `chart` makes it measure itself. `process:NAME:cpu` and `process:NAME:memory` measure one program.

It is forgiving: `"gauge"`, `"top-right"`, `"45s"`, or a value beside the title are understood. What makes no sense is refused with a sentence that says why.

## From a program of yours

The same call goes over the scene bus, for example with `python -m aurelia.spatial.emit call.json`. It is turned into the ordinary scene message there and passes every check such a message passes.
A program can only touch its own widgets, cannot pass for Aurelia, cannot resize a window, and cannot ask for a live source: it sends its own figures with `update`.
One of these that has had its time stays as a line in the dock, as every scene from outside does; Aurelia's own leave nothing.

## What it keeps

The last eight closed windows, and up to a hundred readings of a live chart, in memory only. All of it is gone when it is switched off or the program ends. 
Passwords and keys in what a widget is given are blacked out: what looks like one in a text ("password: ...", a known form of key, a card number), and a value whose name says so (`{"password": ...}`, a row or a column "API key") in cards, facts, tables, texts and forms. A secret that is neither named nor of a known form cannot be recognised. Labels in a chart, a list or steps are checked as texts only.
At most five of these widgets are up at once; a sixth takes the place of the oldest that is not pinned.
With nothing live on screen, nothing is measured.

## Switching it off

"Turn off widgets by word", or the switch in the menu. What programs send over the bus is not affected by it.

## Not tried yet

- On a real Windows desktop, and with a real graphics card or battery behind the figures.
- With a real model choosing the calls. The tests send them themselves.
