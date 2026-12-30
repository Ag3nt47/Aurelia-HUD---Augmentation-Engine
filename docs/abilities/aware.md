# Noticing what you do, and choosing the moment

Aurelia keeps a light sense of what you are at, and uses it to decide when a word from her is welcome and when it is not.

## What she notices

Every three seconds, from what the desktop itself says: which program is in front and its title, the address of a page when the reticle has read it (without anything that can hold a key), how long nothing was touched, whether keys are being used (never which), who has the microphone, how busy the computer is, and what your calendar holds within ten minutes. Every five minutes she opens and closes one connection to a public name server (1.1.1.1) to see how long the network takes. She sends nothing with it, and does not do it by herself when looking things up is switched off.

From that she makes one of six states: working, reading, watching, playing, in a call, away. It goes as one line at the head of a question to a model, so if you use a model in the cloud, the title of the window in front goes with your question.

- "What am I doing?" tells you what she thinks.
- "How is the network?" measures it now.

## What you copy

By herself she knows only that something was copied, and whether it was text, a picture or a file. What a password manager marks as private is not noted at all.

"Notice what I copy" (type it, or tick it under Abilities) lets her look at the text to tell a stack trace, code, an address, a link, a number or a mail address. A short line shows what she took it for. She keeps the kind and lets the text go. It works by itself, also with "Notice what I am doing" off; only the offers about a copy need that one and the hints. A copy made while a private window is in front, or was a moment before, is not looked at or noted. "Stop noticing what I copy" ends it.

## When she speaks up

Everything she could say goes through one gate. It comes as a silent line with at most one offer, and only what cannot wait is said aloud. If you have switched her quiet manner off, the lines are spoken too, and the record says so.

| What | When |
| --- | --- |
| The same error in your terminal or editor | up for five minutes, with no later command or good run below it |
| A build or test run | failed twice in a row |
| The processor or the graphics card | above 95 percent for five or ten minutes, and not in a game |
| An appointment | five minutes before; aloud two minutes before if the line could not be shown |
| Something due today | only if her calendar did not get to it |
| A copied stack trace, error or street address | with "Notice what I copy" on |

She stays silent while you type, are in a call, are away or have talked with her in the last twenty seconds, and over a film or a game unless it presses. At most four lines an hour, three minutes apart, and the same thing not again for a good while. Warnings about battery, memory and disk come from her older watch, outside this gate. They count towards the hour.

- "Yes" within half a minute takes up the offer. Only then is a model asked. Without a model she shows what the error means, by rule.
- "Not now" ends that kind of thing for the day, and it has to matter more to come up later. That fades over some weeks.
- "Why did you tell me that?" gives the reason from the gate's record.
- "What did you keep to yourself?" lists what she held back in the last hour, and why.
- "Forget what you learned about interruptions" starts afresh.

## What is kept

On disk, in `interruptions.json` in her folder: one number per kind of thing, and what was waved off today. The state, the last error's line (without secrets) and the record of the last 80 decisions are in memory only. The error is dropped as soon as she is asked not to look. Private windows are only "a private window".

## Switching it off

Under Abilities in the menu, or by word: "turn off notice what I am doing", "turn off timely hints", "turn off notice what I copy". Hints need the first one to be on. "Notice what I copy" does not.

## Not tried, and limits

- On Windows itself nothing of this has run yet, only against a made-up desktop: the window in front, idle time, and above all reading the visible text of a terminal through UI Automation. On Linux, the window in front, idle time, typing and copies ran on a real X11 desktop. Reading a terminal through AT-SPI did not.
- An error or a failed run is seen only where the program tells its text. Windows Terminal and the console are made to do so; the terminal inside VS Code does so only in its screen reader mode. Elsewhere she knows only what the pointer rests on.
- A second failed run is told from the first by a command between them, by a prompt that waited in between, or by a cleared screen. A prompt of an unusual shape is not known as one, and test runners that start again by themselves (watch mode) count as one run. Two runs that end in the very same line, with the first scrolled out of sight, count as one.
- Who has the microphone is known on Windows only. Elsewhere a call is known by the title of a Zoom, Meet or Teams window in front.
- Graphics cards other than NVIDIA are not read.
- A game is any full-screen program she does not know as something else.
