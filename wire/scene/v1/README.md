# Scene v1 contract

Scene v1 is how an app tells the Aurelia HUD a **storyline**: a small set of linked windows
(a chart against its baseline, a timeline, an entity card, an A/B table, pins on a map, an
image, a deck of choices), what ties them together, and the order to tell it in. The HUD draws
the windows, runs leader lines between matching elements, and narrates the storyline one beat
and one window at a time.

A message says what something **means** and never how it looks. There is no colour, font,
markup, script or address in a payload: only a component, a severity, and relations between
named elements. The HUD draws every scene from its own theme tokens, so the same message is
shown in any theme.

This is a separate, display-only channel from [Wire Bus v1](../../v1/README.md). It carries no
captured screen content and no approval. A click on a choice is **reported** to the app that
drew it. It authorises and runs nothing; an action a provider wants taken still goes through
Aurelia's approval path.

## Messages

| `type` | Sent by | Meaning |
|---|---|---|
| `SCENE_SPAWN` | provider | Open a storyline, or add to one that is open. |
| `SYNC_FOCUS` | either | An element is in focus (hovered, locked, or pointed at by the provider). |
| `SCENE_RESOLVE` | either | The storyline is over. Its windows retract into one summary pill. |
| `USER_ACTION` | HUD | The person chose an action in an `action_deck`. |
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
| `ttl_seconds` | `300` | When the storyline folds away unanswered. `null` never. It does not close while the pointer is on it or while it is being told. |
| `title`, `hypothesis` | empty | The headline, and the one line shown while the provider is still looking. |
| `anchor` | the pointer | `cursor_or_reticle`, `cursor`, `reticle`, `screen` or `edge_dock`. `screen_coords` `[x, y]` places it exactly. |
| `windows` | none | Up to 12. Each has an `id`, a `component`, a `title`, a `slot` (`primary_left`, `secondary_right`, `bottom_strip`, `float_anchor`), a `severity` (`neutral`, `info`, `warning`, `critical`) and its `payload`. |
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
| `map_pin` | `pins` (`id`, `label`, `lat`, `lon`, optional `radius_km`, `severity`), optional `region` | the pin ids |
| `image_canvas` | `alt`, optional `image` (a `data:image/png|jpeg|webp;base64,` URI, never an address), `caption`, `regions` (`id`, `label`, `x`, `y`, `w`, `h` as fractions) | the region ids |
| `action_deck` | `actions` (`id`, `label`, optional `style`), optional `prompt` | the action ids |

### Rules a schema cannot state

Every receiver enforces these. `accepted: null` in the manifest marks a fixture the schema
passes and these rules refuse.

- **Refused:** two windows with one id; a key used twice in a window; `"*"` used as a key; a
  trace whose `values` are not as long as `x_axis`; two beats with one id; a spawn with no
  window and no hypothesis; a storyline that would exceed 12 windows.
- **Dropped, the rest kept:** a link whose window or key does not exist, or that stays inside
  one window; a beat's `window` or `focus_key` that does not exist (the sentence is kept).
- **Continuing a storyline:** a second `SCENE_SPAWN` with the same `storyline_id` replaces
  windows that share an id, adds the others, adds its links, and takes over the phase, expiry
  and any new title, hypothesis, anchor or briefing. A new link may point at an earlier window.
- **Focus:** a focus on a key is echoed along every link from or to it, and to any sibling
  window that has the very same key (two charts on one time axis need no link).
- A frame is at most 4 MiB. An image is at most 2 MiB and 4096 pixels a side.
- Text is plain text. A receiver must never interpret it as markup or as an instruction.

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
python -m aurelia.spatial.emit scene.json   # from another terminal: send one
```

From Python, `aurelia.spatial.storyteller.Story` builds a scene and `aurelia.spatial.emit.send`
sends it. From anything else: open the socket, send `HELLO`, send the JSON.
