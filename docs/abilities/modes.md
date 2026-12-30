# Modes

A mode is a few steps by one name. "Workshop mode" does them one after the other; "end workshop mode", or "back to normal", puts
back what it changed.

## How to say it

| Say | What happens |
|---|---|
| "workshop mode", "start calm mode" | on; a window shows each step as it is done |
| "end workshop mode", "back to normal" | off |
| "make an evening mode: dim the lights, do not disturb and open Spotify" | a new one, or a new version of one |
| "add hide the instruments to evening mode" | one more step |
| "what's in evening mode?", "which modes do you have?" | a look |
| "delete evening mode" | gone |

Two are there from the start and touch only her own display: **workshop** (do not disturb, instruments shown, another colour theme)
and **calm** (do not disturb, instruments hidden). One of yours by the same name takes their place. "Focus mode", "film mode", "quiet
mode" and the like are no modes of this kind: they tell her to ignore the screen, as they always did.

## The steps

| Step | |
|---|---|
| `do not disturb` | no voice, no sounds, no hints of hers |
| `theme netrunner` | her colours: aurelia, netrunner, glassos, retro84, glass |
| `show the instruments`, `hide the instruments` | the lines at the edge of the screen |
| `open Spotify`, `open https://…`, `open my coding workspace` | programs, pages, a workspace you saved |
| `run git pull in ~/project`, `serve npm start in ~/site` | a command; `serve` leaves it running. She asks each time she would for the command alone, and by word such a step has to be typed |
| `turn on the workshop lights`, `pause the music` | anything of [your home](home.md) |

Up to 12 steps. They stand in `modes.json` in her folder, which you can write yourself; it is read again when it changes:

```json
{"evening": ["dim the lights", "do not disturb", "open Spotify"]}
```

**No mode makes her freer.** A step about her listening, the camera, what she may do without asking, privacy, or a switch of hers
is refused by name. A lock in a mode is asked about like any lock.

If a step fails the others are still done; the name beside the time then says PARTLY, the window says why, and she says it once.

## Ending

Her display goes back to how it was, and so do lights, music, blinds and warmth at home, except what somebody has changed in the
meantime. If a step is still under way it is finished first and then put back, and a question that belongs to the mode is taken away. If your
home does not answer then, she says what is not as before, and "back to normal" tries it again. Doors, locks and the alarm stay as they are; for warmth she asks. Programs and servers it opened stay open. One mode is on
at a time. When she is closed, her display is as before and the home stays as it is.

Switch it off in the menu: *Modes: a few steps by one name*.

## Not tried yet

Opening programs and starting servers from a mode was tested with a stand-in, not on a real Windows desktop.
