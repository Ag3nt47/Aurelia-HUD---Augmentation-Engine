# Carrying on when the line drops

When the internet, or the service of the model you chose, drops, refuses for now (too many requests) or falls silent, a model
on this computer takes over in the middle of the turn. You hear one soft falling chime and one line: "The line is down. I
carry on from here." The talk so far, what was done already in this turn and the picture that went along are handed over, so
nothing is asked twice and nothing is done twice. For as long as it lasts, a word stands beside the time: `LINE DOWN`,
`SPARE MODEL`, `NO MODEL` or `WORKING OFFLINE`.

She goes back when the line has been steady for about 45 seconds, and says so in one silent line at the edge. If it falls
again within a quarter of an hour, it has to be steady for twice as long, up to three minutes. A service that was asked too
often is left alone for as long as it asks for, and at least a minute; whether it answers again only shows when you ask
something.

A refused key, or a model that does not exist, is told to you as it is: that is for you to put right.

## What to say

- "Are you online?", "Is the line up?", "What are you thinking with?": looked up at that moment.
- "Work offline": from then on she asks the internet for nothing, sends nothing to a model elsewhere, and hands nothing to
  the council. This is kept over a restart. "Go back online" ends it.
- "What works offline?": a table of what is really here now: a model, her hearing, her voice, what she has kept.

## The model on this computer

She looks at the usual address of Ollama, then of LM Studio (its local server has to be switched on), and takes a model that
fits this computer. Another OpenAI-compatible server on this computer can be named in `AURELIA_LOCAL_URL`, such as
`http://127.0.0.1:8080/v1`. Nothing is installed or downloaded by itself: with Ollama, `ollama pull qwen3:4b` is enough.
Models that a local server only passes on to the cloud are not taken. The first answer takes longer, as the model is loaded
then.

Without such a model her own orders, her eyes and hands, sums, timers, your schedule and small talk go on, and she says that
what needs thinking has to wait.

## Hearing, her name, speaking

All of it runs on this computer once its files are here. Her hearing (faster-whisper) is fetched the first time she listens,
and her own voice when it is chosen: before that, with no line, she has the rough hearing of PocketSphinx if it is installed,
or none, and the computer's voice, or captions. If she cannot hear, she closes the microphone again and says why once; it is
tried anew each time you call her. Her name is found in what she heard, so it works wherever hearing does. There
is no separate wake word.

## Looking things up

Without the line she says so plainly and shows what she has kept about the thing, with its date, or offers what comes near it.

## What it keeps

The last twelve turns of the talk, in memory only. What went along with a turn (the picture, the text on the screen) is
dropped with the next one. The chosen service is told, when it is back, what was said while it was gone. What was said while
you had her work offline is never sent to it. Written down are only whether she works offline, and the name of something you asked her to look up in vain, on her list of what she lacks.

To see whether the line is back she asks the address of the chosen service, and for "are you online" the encyclopedia she
uses anyway, with a request that has no content.

## Switching it off

Menu, Abilities, "Carry on when the line drops", or "turn off the offline armour". That also ends working offline, for
good. Closing her does not.

## Limits, and what was never tried for real

- Tested against small servers on one computer that die, hang, break off a reply and answer 429 and 503. Never tried with a
  real Ollama, a real LM Studio, a real outage of a service, or on a GTX 1060.
- LM Studio's list of loaded models is read as its documentation describes it.
- One service that is silent is not called a lost line: she then asks a second address (the encyclopedia, or the weather
  service without a place) before she says that the internet is out of reach.
- "Work offline" also stops the downloads she is in the middle of. What she has handed to another program already runs to its
  end: the package manager while the globe is being installed, git where she runs from a clone, and the package that fetches
  her hearing model.
- "Work offline" binds Aurelia. It does not bind other programs: a page she opens in your browser at your word, a command she
  runs for you, a tool of another provider, or a globe that is already running.
- If you change to a different service in the menu, what was said before is not passed to it.
