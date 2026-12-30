# Watching over this computer

She learns what is usual on this computer and tells you, in one silent line, when something is out of the ordinary for a
while, or new at its edges. She only looks. Nothing is blocked, changed or ended by itself, and she does not guess at bad
intentions: she says what she saw, what shows it, and what she cannot tell.

**Unusual for this hour.** Memory, the graphics card's memory, disk traffic, how fast the battery goes, and what single
programs hold and do, each compared with the last two weeks at this time of day. It has to last for five minutes (ten for a
single program), and is told once, with the program behind it and one offer: "Memory is much fuller than usual at this hour:
Chrome holds most of it, 9.0 gigabytes, usually 2.0 gigabytes. Shall I show its processes?" With Docker the offer is its
containers.

**New at the edges.**

- a program that goes out to the internet and never did before, or goes to a port that is neither common nor usual for it (one line for a program, however many ports it
  begins to use that day; a program from a folder that is named by chance, such as an AppImage, is known by the rest of the name)
- a port that is newly open to the network
- three or more sign-ins from outside (SSH, on Windows also remote desktop) that failed within a few minutes
- a program that uses the microphone or the camera for the first time
- something that newly starts with the computer, or starts with another command than before

**The shield** beside the dials: one arc is calm, two is watching (something new, or a program has the microphone or camera),
three in amber is raised (something unusual goes on). The number says how many things are open.

## What to say

- "How is the computer?", "system check": a sentence, and each reading beside what it usually is.
- "Anything unusual?"
- "Show me the perimeter", "what is open to the network?": the edges in a window, with what cannot be seen from here.
- "Who is using the microphone?", "is the camera on?"
- "What holds the memory?", "show my containers"
- "That's mine", within three minutes of her line, or the button "I know about them": the shield goes down again.
- "Forget what is usual": what was learned is deleted.

## Closing and stopping

The windows have buttons to close a program, to stop a container and to delete the stopped ones. Each goes through her usual
rules: you see the exact command, such as `docker stop web`, and it runs only after a click or a typed yes. A spoken yes is not
enough for these. Programs are asked to close, never forced, and she offers this neither for what the system needs nor for
herself.

## The first three days

Everything is new at first, so she says nothing and only learns, on three different days. "Anything unusual?" tells you which
day it is. What starts with the computer is compared from the first look on.

## What it keeps

Two small files in her own folder, readable by you alone: `usual.json` (one number a day for each reading and part of the day,
for two weeks, with program names) and `edges.json` (which programs went out, their unusual ports, open ports, who used the
microphone or camera, short sums of the start-up entries). Addresses are not written down. Names that were tried at a sign-in
are never read out, shown or kept, since people type passwords there by mistake. Nothing leaves the computer, save what a model
you chose asks for with its tool `check_computer`, or is told while the shield is raised.

She does not listen or look through the camera for this: she only reads which program has them.

## What it costs

A look every six seconds, on a thread of its own: 0.4 to 5 milliseconds on a Linux computer with few programs. What turns out to
take longer is asked less often by itself. It rests in full-screen programs and while the screen is ignored, so what happens
then is not seen.

## Switching it off

Menu, Abilities, "Watch over this computer", or "turn off the shield". The windows and the shield go, and nothing is read any
more. The two files stay, for the next time; "forget what is usual" deletes them.

## Limits, and what was never tried for real

- Lines are looked at every 15 seconds or so: very short ones are missed. Traffic without a connection (UDP, such as calls and
  much of the web in browsers) has no address that can be read.
- Programs of other users and of the system cannot always be named without administrator rights. On Linux the camera shows only
  your own programs, and the microphone only what goes through the computer's own sound card, not a Bluetooth headset.
- The security log of Windows is open to administrators only. She then says so and reads just the log of Windows' own SSH
  server. On Linux you have to be in the group `adm` or `systemd-journal`.
- Planned tasks of Windows, and cron, are not looked at.
- Whether a firewall lets anybody reach an open port is not known.
- Windows itself (its registry, its logs, `taskkill`, its graphics card), a real Docker, a real camera, a sound server and real
  failed sign-ins were not tried: they were tested with made-up answers. macOS has the readings and the lines, but not the
  devices, sign-ins or start-up entries, and was not tried either.
