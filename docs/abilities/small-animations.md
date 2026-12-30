# Small animations

Five small movements, each tied to something that is really happening. Nothing moves for decoration, and nothing moves for people who do not want it.

| Movement | When |
| --- | --- |
| A waveform beside the name on her caption, in the accent colour | While Aurelia speaks. It follows the loudness of the sound at the loudspeaker |
| The same waveform in the text colour, and bars in the command bar | While you speak. It follows the microphone level that is measured anyway |
| The scanline going over what the reticle is on, again and again | Only while that thing is being named or looked up, or while "is this real?" and its like are at work on it. Never because she is merely thinking about an answer |
| Text of a new window coming line by line | Once, in 220 ms. Charts and maps keep their own way of arriving |
| Figures counting to their value | When a tile appears, and from the old value to the new one when it changes, in under half a second. Times, dates, versions and years do not count |
| Two corners of the caption lighting up once | For a silent notice: something she noticed and did not say aloud |

## How to say it

"Turn off the small animations", "turn on animations", or the switch *Small animations* in the menu. It is on by default.

## Less motion

If your system is set to reduced motion (on Windows: *Animation effects* off), none of this moves: windows are simply there, figures stand at their value, there is no waveform and no pulse. A change of that setting is noticed within three seconds.

## What it keeps

Nothing. Of her own speech the last one to two seconds are held in memory while she speaks, to know how loud they are. From the microphone only the level is used that is measured for hearing you; no sound is kept for this, and the microphone is never opened for it.

## What it costs

Processor time for one picture, measured without a display on a shared Linux machine:

| | Before | Now |
| --- | --- | --- |
| Reticle at rest | 0.01 ms | 0.01 ms |
| Reticle at rest, scanline running | – | 0.15 ms |
| Reticle while she thinks | 0.25 ms | 0.25 ms, 0.29 ms with the scanline |
| Caption, painted whole | 0.18 ms | 0.19 ms |
| Waveform, one step (25 a second while someone speaks) | – | 0.38 ms |
| Corner pulse, one step (0.7 s for each notice) | – | 0.28 ms |
| Four tiles, painted once | 0.69 ms | 0.73 ms, 0.79 ms while counting |
| Card arriving, one step | 0.48 ms | 0.67 ms |

So the waveform takes about one percent of one processor core while someone speaks. With no caption up it has no timer at all.

## Known limits

- The computer's own voice does not tell how loud it is. With it there is no waveform, rather than an invented one.
- The waveform stays away when the caption's title leaves no room before the buttons.
- A scanline ends after 45 seconds even if the work goes on.
- In small apps a figure does not count while you move a slider: it is right at once.

## Not tried yet

- With a real loudspeaker and a real microphone, and on a real Windows desktop: the pictures and figures above come from a machine without a screen and without sound. How exactly the waveform is in step with the sound depends on what the sound system says is still waiting.
