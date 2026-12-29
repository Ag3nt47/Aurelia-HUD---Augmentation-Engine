# God's Eye View

- Origin: https://github.com/bilawalsidhu/gods-eye-view, by Bilawal Sidhu and its contributors
- Version Aurelia installs: commit `2da6ae033fabaa9191b1c928574e8e93feeed806` (0.4.0)
- License: MIT for its code. Some of the data that comes with it is under other terms, part of it for
  non-commercial use only: its own `LICENSE`, `THIRD_PARTY_NOTICES.md` and `DATA_SOURCES.md` say which.

## What Aurelia took

Nothing. No file of God's Eye View is in this repository or in Aurelia's package. It is a program of
its own: a live 3D globe of public data with a tool server (MCP) an assistant can ask.

`aurelia/mind/globe.py` fetches it when it is first wanted, into Aurelia's folder for large things:

| What | From | How it is checked |
|---|---|---|
| The program, at the commit above | `codeload.github.com/bilawalsidhu/gods-eye-view` | the SHA-256 of its `package-lock.json` must be the one Aurelia knows |
| Node.js 24.24.0, only when the computer has no Node.js 24.14 or later | `nodejs.org/dist` | the SHA-256 nodejs.org publishes for that file |
| Its packages | the npm registry | `npm ci` installs what the lock file names, each against the digest in it; no package's install script is run |

It then runs on the computer alone (`localhost`), started without anything from Aurelia's environment
that looks like a key, and is ended when Aurelia ends. A copy the person installed themselves, in
`~/gods-eye-view` or named in `GODS_EYE_VIEW_HOME`, is used as it is and never changed or removed.

## What Aurelia does with it

- *Show it on the globe* opens it over a place she worked out, looking the way the camera looked,
  with a pin and street-level photos (`show_in_gods_eye_view`).
- *What does the globe say about this place* asks its terrain and, where the person has set up a map
  server for it, its map (`get_terrain_height`, `get_map_features`).
- A model that drives Aurelia can call its read-only tools through `ask_globe`. What comes back is
  marked as data from outside services. Four tools are not passed on, because Aurelia's own rules
  stay: `get_cctv_snapshot`, `find_cctv_cameras`, `find_alpr_cameras`, `get_aircraft_info`.
- *Add the globe to Consilium* writes one entry into Consilium's `mcp.json`. Consilium keeps it
  switched off until the person switches it on, and asks before each call.

Thank you to Bilawal Sidhu for building it in the open.
