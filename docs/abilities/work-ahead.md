# Work ahead

Aurelia looks at what is in front of you anyway and gets the next step ready: a reply, a cause, a summary. She says so in
one silent line at the edge, with one offer. **She only prepares. Nothing is sent, typed into a program or clicked.**

It is **off** until you switch it on: type "turn on work ahead", or use the menu. A voice in the room does not switch it on.
While it is on, a small mark at the lower left says WORKS AHEAD, PREPARING or how many things are ready.

## What she prepares

| On the screen | What you get |
| --- | --- |
| A mail or message that asks you to meet | The time, checked against the calendars and dates she knows, and a reply that accepts it or offers a free time. Accept, another time and decline are one press apart, and you can change the words before you copy them. The reply never says what else you have on. Where the day is not certain (12/01, "in two weeks", only an hour, or a meeting that is called off or moved), the reply asks and accepts nothing. |
| An error or a failed build in a terminal or editor | The line and the file that are yours, a likely cause, the lines around it if the file is on this computer, and a command where one helps. Goes away by itself when the same window reports success. |
| A pull request | What it changes, how large it is, new and removed functions, new packages, and what deserves a look, such as code without a test. |
| A flight, train or hotel booking | When and where, and what of yours is at the same time. The booking code is not taken over. |
| A form with a deadline in the next two weeks | By when, what to have ready, and what it asks for. |

She looks into a window after you have been on it for about five seconds.

## How to say it

- "Yes" after the line, or "what have you got?", "is anything ready?"
- "What is going on?" shows what is ready. If nothing is, it is the usual overview.
- "Draft a reply", "why did that fail?" for the window under the pointer, at once.
- "Show me the draft", "copy the draft", "throw away the draft"
- "What are you working on?", "stop preparing"

"Keep the date" in a window puts it on her own schedule, not into your calendar program.

## When she works

One thing at a time, in a quiet moment. Not on a call, in a full-screen program, on battery, while you talk with her, or while
something else needs the processor or the graphics card. What you ask for yourself is done anyway.

By rule and template she needs no model. A model that runs on this computer words the replies better; what it writes is
checked, and where it changes a time or adds a link the template is used. A model that costs money is never asked by itself.

## What she keeps and what goes out

- The results are held in memory only: at most 12, for four hours. Closing the program or switching it off ends them.
- Private windows, windows with a password field and those on your never-list for the screen memory are left alone. Passwords and keys are struck out of what she reads.
- Only where online look-ups are allowed: a public pull request on GitHub is asked for by its address, without a login; and an error that no rule explains is looked up on Stack Overflow. Only the kind of error and words from a fixed list of common program words are sent; names, numbers, paths and addresses are not on it. If too little is left, nothing is sent.

## How to switch it off

"Turn off work ahead", or the menu. Everything that was ready is gone at once.

## For other parts of the program

`prepare_ahead(hud, key, do)` in `aurelia/hud/features/ahead.py` hands over a job. `do(turn)` calls `turn.check()` between its
steps and gives a `Ready` from `aurelia/mind/ahead.py`. It may read and prepare, nothing else.

## What is untested

- Real mail programs, browsers, terminals and airline pages: it was tried with made-up texts, in English only. How much a program tells of its text differs, and where it tells little she reads it off the picture.
- The look-ups at GitHub and Stack Overflow against the real services; they were tried with made-up answers.
- A real model on this computer; a small server stood in for it.
- Windows, and what it costs on a real gaming computer.
