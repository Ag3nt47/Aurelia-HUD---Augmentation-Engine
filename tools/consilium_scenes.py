"""Writes the scenes that Consilium's cards become, as fixtures of the scene contract.

``tools/consilium-cards.mjs`` records what Consilium's checker emits for one example of every
kind of card. This takes the first ready example of each kind that Aurelia carries, runs it
through ``aurelia.spatial.cards.scene_from_card``, and gathers the windows into two scenes under
``wire/scene/v1/fixtures/``. The contract tests then hold those scenes to the JSON Schema as
well as to the Python models, so the bridge cannot produce something only one of them accepts.

    python tools/consilium_scenes.py            write the two fixtures again
    python tools/consilium_scenes.py --check    exit 1 if they are out of date

Run it after ``consilium-cards.mjs`` has written a new ``consilium-cards.json``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from aurelia.spatial.cards import COMPONENT_OF, scene_from_card  # noqa: E402
from aurelia.spatial.schema import accept  # noqa: E402

FIXTURES = ROOT / "wire" / "scene" / "v1" / "fixtures"
#: Two scenes, because thirteen kinds of card are carried and a storyline holds twelve windows.
FILES = ("scene-spawn-from-consilium.json", "scene-spawn-from-consilium-more.json")
HALF = 7


def scenes() -> list[dict]:
    cards = json.loads((FIXTURES / "consilium-cards.json").read_text(encoding="utf-8"))["cards"]
    windows = []
    for kind in COMPONENT_OF:
        card = next(entry["card"] for entry in cards if entry["card"]["type"] == kind and entry["card"]["state"] == "ready")
        window = scene_from_card(card, storyline_id="story_from_consilium")["windows"][0]
        # The examples all call their card "w1"; in one storyline each window needs its own name.
        windows.append({**window, "id": f"card_{kind}"})
    out = []
    for index, part in enumerate((windows[:HALF], windows[HALF:])):
        scene = {"type": "SCENE_SPAWN", "storyline_id": f"story_from_consilium_{index + 1}", "ttl_seconds": None,
                 "title": "Consilium's cards, as its checker emits them", "windows": part}
        accept(scene)
        out.append(scene)
    return out


def main(argv: list[str]) -> int:
    stale = []
    for name, scene in zip(FILES, scenes()):
        text = json.dumps(scene, indent=2, ensure_ascii=False) + "\n"
        path = FIXTURES / name
        if "--check" in argv:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(name)
        else:
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}: {len(scene['windows'])} windows")
    if stale:
        print(f"out of date: {', '.join(stale)}. Run python tools/consilium_scenes.py", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
