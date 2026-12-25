# Scene v1 contract

Scene v1 is how an app tells the Aurelia HUD a **storyline**: a small set of linked windows
(a chart against its baseline, a timeline, an entity card, an A/B table, pins on a map, an
image, a deck of choices, or a **card**: a chart, a table, a board, a form, an approval and
seven more), what ties them together, and the order to tell it in. The HUD draws the windows,
runs leader lines between matching elements, and narrates the storyline one beat and one window
at a time.

A message says what something **means** and never how it looks. There is no colour, font,
markup, script or address in a payload: only a component, a severity, and relations between
named elements. The HUD draws every scene from its own theme tokens, so the same message is
shown in any theme.

This is a separate, display-only channel from [Wire Bus v1](../../v1/README.md). It carries no
captured screen content and no approval. A click on a choice, a vote, a filled-in form, a
reviewed change and the answer to an approval card are all **reported** to the app that drew
them. A report authorises and runs nothing; an action a provider wants taken still goes through
Aurelia's approval path, whatever was answered here.

## Messages

| `type` | Sent by | Meaning |
|---|---|---|
| `SCENE_SPAWN` | provider | Open a storyline, or add to one that is open. |
| `SYNC_FOCUS` | either | An element is in focus (hovered, locked, or pointed at by the provider). |
| `SCENE_RESOLVE` | either | The storyline is over. Its windows retract into one summary pill. |
| `USER_ACTION` | HUD | The person chose an action in an `action_deck`, or answered a card. |
| `WINDOW_CLOSED` | HUD | The person closed one window. |

[`schemas/scene.schema.json`](schemas/scene.schema.json) defines all five (JSON Schema
2020-12, unknown fields refused). [`schemas/bus.schema.json`](schemas/bus.schema.json) defines
the greeting and the refusals. `fixtures/manifest.json` lists every example with the outcome
it must have; `npm test` checks the schemas against it and `pytest` checks the HUD against it.

### `SCENE_SPAWN`

```json
{
  "type": "SCENE_SPAWN",
  "storyline_id": "story_9042",
  "phase": "CHAIN",
  "ttl_seconds": 300,
  "title": "Latency spike on the edge gateway",
  "anchor": { "mode": "cursor_or_reticle" },
  "windows": [
    { "id": "win_metric", "component": "chart_diff", "title": "Latency Delta",
      "slot": "primary_left", "severity": "warning",
      "payload": { "x_axis": ["09:00", "09:05", "09:10", "09:15"], "unit": "ms",
                   "baseline": { "label": "Prev 7d", "values": [12, 14, 13, 12], "style": "ghost" },
                   "current":  { "label": "Live",    "values": [13, 15, 48, 52], "style": "solid" } } },
    { "id": "win_events", "component": "timeline", "title": "Related Events",
      "slot": "secondary_right",
      "payload": { "events": [ { "id": "ev_1", "ts": "09:10", "label": "Deploy v2.4.1" } ] } }
  ],
  "links": [
    { "from_window": "win_metric", "from_key": "09:10",
      "to_window": "win_events", "to_key": "ev_1", "relation": "CAUSAL_SUSPECT" }
  ],
  "briefing": {
    "beats": [
      { "id": "b1", "say": "Latency tripled at ten past nine.", "window": "win_metric", "focus_key": "09:10" },
      { "id": "b2", "say": "That is the minute the deploy went out.", "window": "win_events", "focus_key": "ev_1" }
    ],
    "sources": [ { "label": "Gateway metrics", "at": "2026-12-24T09:16:00Z" } ]
  }
}
```

| Field | Default | Meaning |
|---|---|---|
| `storyline_id` | required | A short name. Sending it again continues the storyline. |
| `phase` | `CHAIN` | `TRIAGE` (a hypothesis, perhaps no window yet), `CHAIN` (the linked windows), `COMPARE` (a second dataset or a diff added). |
| `ttl_seconds` | `300` | When the storyline folds away unanswered. `null` never. It does not close while the pointer is on it or while it is being told. A connected HUD decides the moment and its `SCENE_RESOLVE` (`resolved_by: "ttl"`) tells the app; the bus ends one itself only with no HUD connected, or an hour past its time, and then tells both sides the same way. |
| `title`, `hypothesis` | empty | The headline, and the one line shown while the provider is still looking. |
| `anchor` | the pointer | `cursor_or_reticle`, `cursor`, `reticle`, `screen` or `edge_dock`. `screen_coords` `[x, y]` places it exactly. |
| `windows` | none | Up to 12. Each has an `id`, a `component`, a `title` (120 characters at most), a `slot` (`primary_left`, `secondary_right`, `bottom_strip`, `float_anchor`), a `severity` (`neutral`, `info`, `warning`, `critical`) and its `payload`. An optional `version` (a whole number from 1) says which version of the window this is; an answer given in it carries the number back. |
| `links` | none | Up to 64. `relation` is a word: `CORRELATED` (default), `CAUSAL_SUSPECT`, `CAUSES`, `BEFORE_AFTER`, `SAME_ENTITY`, `REFERENCES`, `CONTRADICTS`. An unknown word is drawn as `CORRELATED`. |
| `briefing` | written by the HUD | The beats to narrate. Without beats the HUD writes them from the scene. `voice: "off"` asks for captions only, with or without beats, for a provider that is already speaking. `sources` are shown under every beat. |
| `provider` | set by the bus | Which app opened the storyline. A provider's own value is replaced. |

### Components and their keys

A **key** names one element inside a window. Links, focus and beats all use keys. `"*"` is the
whole window.

| Component | Payload | Keys |
|---|---|---|
| `chart_diff` | `x_axis`, `baseline` and `current` (`label`, `values`, `style`), optional `unit`, `threshold` | the `x_axis` labels |
| `split_diff` | `left_label`, `right_label`, `rows` (`key`, `label`, `left`, `right`, optional `change`), optional `unit` | the row keys |
| `entity_card` | `kind` (`contact`, `cve`, `ticker`, `file`, `host`, `service`, `commit`, `generic`), `name`, optional `subtitle`, `fields` (`key`, `label`, `value`), `tags` | the field keys |
| `timeline` | `events` (`id`, `ts`, `label`, optional `entity_ref`, `severity`) | the event ids |
| `map_pin` | `pins` (`id`, `label`, `lat`, `lon`, optional `radius_km`, `severity`), optional `region`, optional `routes` (`from_pin`, `to_pin`, optional `label`), each between two pins of this map | the pin ids |
| `image_canvas` | `alt`, optional `image` (a `data:image/png|jpeg|webp;base64,` URI, never an address), `caption`, `regions` (`id`, `label`, `x`, `y`, `w`, `h` as fractions) | the region ids |
| `action_deck` | `actions` (`id`, `label`, optional `style`), optional `prompt` | the action ids |

### Cards

Twelve more components, one for each kind of card Consilium's AIs draw in its chat. On the HUD a
card is a window like any other, so it gets what a card in a chat does not have: links to other
cards, focus that follows the pointer in both directions, beats that point into it, an expiry,
the dock, and a newer version drawn where the old one stands.

| Component | Payload | Keys |
|---|---|---|
| `chart` | `kind` (`line`, `area`, `bar`, `scatter`), `series` (1 to 8: `name`, and either `values`, one for each category with `null` for a gap, or `points`, each `[x, y]`), optional `categories` (up to 500; a `bar` chart needs them), `x_label`, `y_label`, `unit` | the categories; without them, every x a point sits at, written as JavaScript's `String()` writes a number (`2`, `2.5`, `1e-7`) |
| `table` | `columns` (1 to 12), `rows` (up to 300; a cell is a line of text or a number), optional `caption`, `row_keys` (a key for each row) | `row_keys`; without them, each row's first cell |
| `stats` | `items` (1 to 24: `label`, `value`, optional `unit`, `percent` 0 to 100, `state` `ok` `warn` `bad` `none`, `note`) | the labels |
| `steps` | `steps` (1 to 60: `id`, `title`, optional `state` `done` `doing` `todo` `failed` `skipped`, `command`, `output`, `seconds`) | the step ids |
| `kanban` | `columns` (1 to 8: `id`, `title`, `cards`: `id`, `title`, optional `owner`, `note`, `tag`); 120 cards at most | the card ids |
| `tree` | `nodes` (1 to 200: `id`, `label`, optional `parent`, `owner`, `status` `queued` `running` `paused` `blocked` `failed` `done`, `note`) | the node ids |
| `matrix` | `columns` (1 to 16), `rows` (1 to 100: `label`, `cells`, each a state `pass` `fail` `warn` `skip` `running` `none` or `{ "state", "text" }`) | the row labels |
| `poll` | `question`, `options` (1 to 12: `id`, `label`, optional `note`), optional `multiple` | the option ids |
| `form` | `fields` (1 to 16: `id`, `label`, optional `kind` `text` `textarea` `number` `select` `checkbox`, `options` for a select, `value`, `placeholder`, `required`), optional `intro`, `submit_label` | the field ids |
| `diff` | `changes` (1 to 40: `id`, optional `heading`, `before`, `after`, `note`), optional `subject` | the change ids |
| `approval` | `action`, `risk` (`low`, `medium`, `high`), optional `command`, `details` (up to 8), `blast_radius`, `rollback` | its three answers: `approve_once`, `approve_session`, `reject` |
| `schedule` | `items` (1 to 60: `id`, `label`, `start` as `YYYY-MM-DD`, optional `end`, `owner`, `status` as in `tree`, `milestone`) | the item ids |

Where a key is read off something shown (a category, a first cell, a label) and two elements
show the same thing, the first one has the key and the others are drawn without one. An empty
label, `*`, or one longer than 96 characters gives no key either. Where a key is an id, two
elements with one id refuse the scene.

A `command`, an `output`, a `before` and an `after` are text to read, with their line breaks
and tabs kept. Nothing in a card is run, loaded or interpreted.

**What a card sends back.** Every answer is a `USER_ACTION`, and nothing else happens because
of it.

| Card | `action_id` | `payload` |
|---|---|---|
| `poll` | `vote` | `{ "options": [ids] }`, in the card's order. One vote for each version. |
| `form` | `submit` | `{ "values": { field id: text, number, or true or false } }`. A number field left empty is `""`. Sent once, and only when every required field is filled. |
| `diff` | `apply_changes` | `{ "accepted": [ids], "rejected": [ids] }`. Sent once, and only when every change is decided. |
| `approval` | `approve_once`, `approve_session` or `reject` | none. One answer for each version. |

**A form never asks for a secret.** A field is refused when its id and label, joined by a
space, match `pass(word|phrase|code)|secret|api[ _-]?key|token|credential|\bpin\b|ssn|card number`
without regard to case. That is Consilium's rule, to the letter. What a person types is sent on
as ordinary text, which is no place for a password. There is no masked kind of field.

**An approval card approves nothing.** It shows what a provider says it wants to do and offers
three fixed answers, which the provider cannot word. Showing the card, and answering it, change
nothing on this computer: the answer is a report, exactly as a click in an `action_deck` is.
The card says so in the action deck's own words. Aurelia's approval path, where an approval is
bound to the exact thing approved, is a different mechanism and is not touched by this message.

**A newer version.** A second `SCENE_SPAWN` with the same `storyline_id` and window `id`
replaces the card where it stands: the window stays open, in place and the same size, and its
content changes. An answer in progress in it (a vote picked, a form half filled) starts again,
because the question may have changed. The seven older components are closed and reopened in
the same spot, as before.

### `USER_ACTION`

```json
{ "type": "USER_ACTION", "storyline_id": "story_cache_change", "source_window": "card_edits",
  "action_id": "apply_changes", "version": 3,
  "payload": { "accepted": ["ttl", "warm"], "rejected": ["store"] } }
```

| Field | Meaning |
|---|---|
| `storyline_id`, `source_window`, `action_id` | Required, as they always were. For an `action_deck` this is the whole message. |
| `version` | The window's `version` when the person answered. Left out when the window has none. |
| `payload` | Optional. At most 8 named values. A value is a line or block of text (2,000 characters), a number, true or false, a list of up to 64 ids, or one level of up to 32 named values of those simple kinds. The whole payload is at most 4,000 characters as compact JSON. |

A payload is data about a choice. It has no place for a command, and a receiver must not treat
anything in it as one.

### Rules a schema cannot state

Every receiver enforces these. `accepted: null` in the manifest marks a fixture the schema
passes and these rules refuse.

- **Refused:** two windows with one id; a key used twice in a window; `"*"` used as a key; a
  trace whose `values` are not as long as `x_axis`; two beats with one id; a spawn with no
  window and no hypothesis; a storyline that would exceed 12 windows.
- **Refused, in a card:** a `form` field that asks for a secret; a `chart` series without one
  value for each category (or with `values` where the chart has no categories, or `points`
  where it has), a series of nothing but gaps, a `bar` chart without categories; a `table` or
  `matrix` row without one cell for each column; `row_keys` that are not one for each row; two
  `kanban` columns with one id, or more than 120 cards; a `tree` node whose parent is missing or
  that is inside a loop; a `select` field without 2 to 30 options, `options` on any other kind,
  a starting `value` of the wrong kind; a `diff` change with neither a `before` nor an `after`;
  a `schedule` day that is not on the calendar, or an `end` before its `start`; a `map_pin` route
  that does not join two pins of its map; a `USER_ACTION`
  payload over 4,000 characters.
- **Dropped, the rest kept:** a link whose window or key does not exist, or that stays inside
  one window; a beat's `window` or `focus_key` that does not exist (the sentence is kept).
- **Continuing a storyline:** a second `SCENE_SPAWN` with the same `storyline_id` replaces
  windows that share an id, adds the others, adds its links, and takes over the phase, expiry
  and any new title, hypothesis, anchor or briefing. A new link may point at an earlier window.
- **Focus:** a focus on a key is echoed along every link from or to it, and to any sibling
  window that has the very same key (two charts on one time axis need no link).
- A frame is at most 4 MiB. An image is at most 2 MiB and 4096 pixels a side.
- Text is plain text. A receiver must never interpret it as markup or as an instruction.

## Consilium's cards

Consilium checks every card an AI writes with `parseWidget` (in its `src/genui.mjs`) and draws
what comes out. A card that has passed that check maps onto a one-window scene with nothing
cut, rounded or guessed, and with `ttl_seconds: null`: a card is put on the HUD to be looked
at, so it stays until it is closed. `aurelia.spatial.cards.scene_from_card(card, storyline_id=...)` does it
in Python; the tables below are the whole translation, for writing it in JavaScript.

| Card (`parseWidget`'s `widget`) | Scene |
|---|---|
| `id` | `windows[0].id` |
| `version` | `windows[0].version`; it comes back in `USER_ACTION` |
| `title` | `windows[0].title` |
| `type` | `windows[0].component`, by the table below |
| `data` | `windows[0].payload`, by the table below |
| `state` `ready`, `partial` | `severity` `info` (an approval: `low` is `info`, `medium` is `warning`, `high` is `critical`) |
| `state` `stale` | `severity` `neutral` |
| `state` `loading` | no window; `phase` `TRIAGE` and `hypothesis` "*title*: loading." |
| `state` `error` | no window; `hypothesis` "*title*: *message*" |
| `run` | `briefing.sources[0].label` |
| `theme` | not carried: the HUD draws every window from its own theme |

A later version of the card, sent under the same `storyline_id`, updates the window in place.
A `loading` or `error` card sent for a card that is already open leaves its window as it was.

| Card `type` | `component` | `data` becomes `payload` |
|---|---|---|
| `table`, `stats`, `steps`, `kanban`, `tree`, `matrix`, `poll`, `diff` | the same name | unchanged |
| `chart` | `chart` | `xLabel` is `x_label`, `yLabel` is `y_label`. Each series' `points` (`{ "x", "y" }`) become `values` (the `y`s, in order) when the chart has `categories`, and `points` (`[x, y]`) when it has none. |
| `approval` | `approval` | `blastRadius` is `blast_radius` |
| `form` | `form` | `submit` is `submit_label` |
| `timeline` | `schedule` | unchanged. The name differs because `timeline` was already a component here: events down a rail. |
| `map` | `map_pin` | one pin: `{ "id": "place", "label": the card's label or its title, "lat": latitude, "lon": longitude }`. `zoom` is not carried: `map_pin` frames its pins by itself. |
| `diagram` | not carried | The card is Mermaid source. Qt cannot draw Mermaid without a web engine, and the HUD has none. |
| `dashboard` | not carried | A dashboard arranges other cards in a grid and holds no data of its own. Each card it names can be shown on the HUD by itself; a storyline that places several windows is this contract's own way to show cards together. |
| `model` | not carried | A 3D model has no view on the HUD yet. Its parts carry colours, which a payload here may not, and it comes with animations, sounds and music the HUD has no player for. It needs a design of its own, not a half view. |

The four renames exist because a payload here uses the names a card is *written* with
(`x_label`, `blast_radius`, `submit_label`), and `parseWidget` hands those four back under
other names.

**What the scene contract is stricter about.** Consilium tidies what an AI writes (cuts a long
text, drops a field it does not know, fills in a default); this contract refuses instead, since
a provider is a program and should be told. For a card that has been through `parseWidget` that
leaves three differences:

- A number must be within ±10^18. Consilium only asks that it is finite.
- A `schedule` day must be on the calendar. JavaScript's date parsing lets `2026-02-30` through.
- A key is one element. Two rows with the same first cell are both drawn, and only the first
  can be pointed at.

**Not carried in this version.** Besides `diagram`, `model`, `dashboard`, `theme` and `zoom`:

- The task buttons on Consilium's `tree` (pause, resume, retry), `kanban` (move a card) and
  `steps` (retry) cards, and "request a change" on every card. The HUD shows those cards and
  sends nothing from them. A `USER_ACTION` payload already has room for `{ "node": id }`,
  `{ "card": id, "to": column }`, `{ "step": id }` and `{ "text": "..." }`, so adding them
  later changes no message.

**Keeping the two in step.** `fixtures/consilium-cards.json` holds what Consilium's real
`parseWidget` emits for examples of all sixteen kinds of card. It is written by
`node tools/consilium-cards.mjs <Consilium checkout>`, which only reads that checkout, and
`--check` says whether it is out of date. `python tools/consilium_scenes.py` then writes
`scene-spawn-from-consilium.json` and `scene-spawn-from-consilium-more.json`: one window for
each kind that is carried, through the bridge. The tests hold every one of those cards to the
Python models and both scenes to the JSON Schema, so a change to either app's shapes shows up
as a failing test.

## The scene bus

The HUD hosts a WebSocket on this computer only, by default `ws://127.0.0.1:8765`.

1. When it starts, the bus writes `scene-bus.json` (`url`, `token`, `protocol`, `pid`) into
   Aurelia's data folder, readable by the signed-in user only, with a new token each time.
   The folder is `%LOCALAPPDATA%\Aurelia` on Windows, `~/Library/Application Support/Aurelia`
   on macOS and `$XDG_DATA_HOME/aurelia` (`~/.local/share/aurelia`) on Linux; `AURELIA_HOME`
   overrides it. The file is removed when the bus stops.
2. A peer connects and sends `HELLO` first: `protocol` `aurelia.scene/1`, a `role`
   (`provider` or `hud`), its `client_id` and the token. The bus answers `WELCOME` with
   `hud_online`, or `ERROR` and closes. Nothing is read before the greeting.
3. Providers get `PRESENCE` when the first HUD arrives or the last one leaves.
4. Every message is checked against this contract. A refusal comes back as `ERROR` with a
   `code` (`invalid_message`, `not_allowed`, `not_owner`, `unknown_storyline`,
   `too_many_storylines`, `rate_limited`) and a sentence saying why. A refused message is shown
   to nobody.

What the bus guarantees:

- **This computer only.** It will not bind any other address. A page in a browser is turned
  away by its `Origin`; a program sends none.
- **Each side sends only its own messages**, as the table above lists.
- **A storyline belongs to the app that opened it.** Another app cannot change or resolve it,
  and what the person does in it goes back to its owner alone.
- **A late HUD catches up.** Open storylines are replayed to a HUD that connects or restarts;
  resolved and expired ones are not.
- **Bounded.** 32 open storylines, 16 peers, and a burst of 80 messages refilled at 40 a second
  for each peer.

All providers on one computer share the token, so `client_id` is a name, not a proof: any
program running as you can plug in. Per-app tokens and scopes are for the Wire Bus proper.

## Sending a scene

```sh
python -m pip install -e ".[hud]"
python -m aurelia.spatial --demo            # the HUD, with a sample storyline
python -m aurelia.spatial --demo cards      # or with linked cards (also: answers, plan)
python -m aurelia.spatial.emit scene.json   # from another terminal: send one
```

From Python, `aurelia.spatial.storyteller.Story` builds a scene (`Story.card` adds a card) and
`aurelia.spatial.emit.send` sends it. From anything else: open the socket, send `HELLO`, send
the JSON.

## Not yet verified

- Nothing here has run on a real Windows or macOS desktop. The HUD's own list is in
  [`aurelia/spatial`](../../aurelia/spatial/README.md#not-yet-verified).
- Consilium does not send cards over this contract yet. The bridge is tested against what its
  checker emits, in Python only; its JavaScript side is still to be written from the tables
  above, and its copy of `scene.schema.json` predates the cards.
- `USER_ACTION` with a `payload` has been sent by the HUD and checked by the bus in tests. No
  provider outside the tests has received one.
