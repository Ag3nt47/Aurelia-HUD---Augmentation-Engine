<p align="center"><img src="media/aurelia-intro.svg" width="960" alt="AURELIA — Unified Personal Intelligence Platform. One intelligence. Every application. Every device."></p>

# Aurelia — Unified Personal Intelligence Platform

**HUD · Augmentation Engine**

*One intelligence. Every application. Every device.*

> A Windows-first spatial intelligence layer and future unified personal AI companion, with macOS support planned after the core stabilizes.
> Aurelia will progressively absorb the existing JARVIS application into a single modular intelligence platform.

## See it work

[![Aurelia over playing videos: boxes on the lettering of buses in Brighton and Ljubljana, old trams in Brno, a coast guard helicopter in the Philippines and a ferry in Helsingborg, with what she found out at the side](media/aurelia-demo.gif)](media/aurelia-demo.mp4)

**[Watch the short video](media/aurelia-demo.mp4)** (93 seconds). Nobody speaks and nobody types. She reads the lettering in a playing video
and finds out who or what is behind it: "Scandlines" on a ferry is a Danish ferry company, "COAST GUARD" on a helicopter is the Philippine Coast
Guard, and a 50 on a bus is a line with a route and an operator. A box on the lettering says where she is with it, and the rest opens at the side.

*The real program on a real Windows desktop, a test computer at GitHub without a graphics card, with no AI model connected. A script moves
the pointer. Because of that computer all videos were played at half speed while recording. Most moving parts are shown at normal speed, the ones
marked "half speed" and the globe as recorded; where a video is paused, it was paused so that she could catch up. Her boxes keep out of screen
recordings, so they were recorded separately at the same moment and laid over the picture. The scenes come from several recordings, and waits are
cut out. She doesn't catch everything: some names she reads only in pieces ("BrightonHo", "MARKSPENOR"), in Brno she takes the number of an old
horse tram for today's line 6, and she calls the helicopter an airplane at times. Videos: [credits](media/CREDITS.md).*

```
python -m pip install -e ".[assistant,natural-voice]"
aurelia --voice natural
```

[New in 0.6](#new-in-06) · [What she can do](#the-assistant) · [Keys](#keys) · [How well it works](#how-well-it-works) · [The full guide](aurelia/hud/README.md) · [Releases](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/releases)

**Status: early.** [The assistant](aurelia/hud/README.md) and [storyline scenes](aurelia/spatial/README.md) run today. They
are tested on a Windows desktop at GitHub with every change to the program, and on Linux. **Not yet tried by us: a GTX 1060 or any other real graphics card, more
than one screen on Windows, a real microphone, or a real AI model driving her.** She can be wrong while sounding sure, so check what matters. This
repository also holds the blueprint, the public contracts and the migration tools; the [Roadmap](#roadmap) says what is still planned.

## New in 0.6

- **[Lock-on](docs/abilities/lock-on.md).** A box on the lettering she finds in a playing video, with its state, a side window and a log.
- **[Plane trace](docs/abilities/plane-trace.md) and [vehicle scan](docs/abilities/vehicle-scan.md).** Scanned, read, looked up, and for aircraft found live, step by step.
- **[Field report](docs/abilities/field-report.md).** Say *field report*, or press the button under a video's map: all she gathered from the video on one
  board, with a numbered line for whatever ties two findings together, what does not fit, and what is still open. It can be saved as a file.
- **Which street this is.** When shops she read on the way stand close together in one street of that town and nowhere else, she names the street and says why.
- **Signs into English.** Each sign she makes out in a video is kept as a snapshot, read, translated on your computer and looked up, also after it has gone by.
- **Vehicles, plates and tail numbers.** Cars, trams, boats and aircraft are named from a snapshot of each. A plate is shown beside its car and never looked
  up. An aircraft's number gives its country, type and airline, and where it is now.
- **One person at a time.** Point at somebody, and she follows them and shows what they wear and [what they carry](docs/abilities/person-scan.md): the kind of uniform, the words of a service on it, each piece of clothing, with buttons to find something like it. Never who it is.
- **Smooth video.** A playing video comes before her own work, and her finders can use the graphics card on Windows.
- **Fixed places.** The map at the top left, what she is looking into at the right, what is known below the map, the middle free.
- **[AI sign reader](docs/abilities/sign-reader.md)**, off until you switch it on: signs she cannot make out go to an AI that sees, one on your computer first.
- **[Abilities with a switch and a guide each](#abilities-with-a-switch-of-their-own)**, from screen memory to small apps, holograms, tool servers and hand gestures.

## The assistant

A reticle takes the place of the mouse pointer and snaps onto the word, line, control or shape under
it. Talk or type to it: it answers, can be interrupted, draws on the screen, and operates the computer
with your approval.

### Seeing and finding out

| | |
|---|---|
| **Any program** | Rest on a button, link, field, word, picture or plain shape: the reticle locks on, and a box says what it is, what it holds and what can be done with it. *Scan the screen* marks everything at once |
| **The box and the word** | In a paragraph, a mail or a dialog she reads all of it: what it says, what it asks, its days, places and amounts. On a word, the brackets close on the word. *What does this say*, *lay this out* |
| **What is in a picture** | ANALYZING, then its name, facts, pictures, where it lives and the news. The longer you stay, the deeper she goes: tyres, helmet, plants, weather, the seas and craters of the Moon, each with a number and a line in one list at the side. How sure she is, she says where there is real doubt |
| **Hazy numbers** | Cleared up in a window of their own, then read and used |
| **Is it real?** | Where else a picture appears, signs of editing or AI, two pictures side by side, who says so and how old it is. *That's wrong* (Ctrl+Alt+W) makes her take her next guess |
| **Where was this taken?** | From the light and the trees to the half of the world, from signs and streets to the country and the area, from names to the very road, and from other people's photos to the spot and the way the camera looked. Each step says what it goes by and how sure it is. Of a person or a home she names the country or state and goes no closer |
| **Looks first** | What a file says about itself, such as when and where a photo was taken, is read only when looking did not tell her or when you ask, and she says so. *Eyes only* turns it off |

### Video

| | |
|---|---|
| **A street that goes by** | Rest on a video of a street and she works through it without a word: signs, vehicles, plates, aircraft, a map of where it is and the news from there |
| **Signs** | Shops, streets, exits, menus, each with a card of what the place is, where and when it is open, when the map knows it. *What signs did you see* lists them all |
| **Hands off** | Leave the mouse alone while a video plays, and she follows it by herself, takes cars, animals, boats and aircraft in turn, and lets go again. Move the mouse and it is yours |
| **Locks onto what moves** | Cars, people, animals, a ball or a frisbee. *Lock onto that white car*, then *find one for sale* |
| **What somebody wears and carries** | Rest on one person: a uniform and its kind, each piece of clothing with its colour, bags, a camera, a guitar or a coffee cup in their hands, and jewellery where she can make it out. Nobody else gets a box |
| **Aircraft, live** | A tail number, *track flight BA117* or *what is flying over Boston*: where it is now, its height, speed and route, from four open trackers. Planes of private people are not followed |
| **The globe** | *Show it on the globe* opens the spot in God's Eye View, a live 3D globe she fetches the first time |
| **Field report** | All she gathered on one board: what ties together, what does not fit, what is open |

### Reading and connecting

| | |
|---|---|
| **Live storyboard** | What you rest on is woven into threads, with a knot where two sources agree, change or contradict each other |
| **News** | *Open the news*, *research this story further*: what a dozen newsrooms report, in order and on a map, where their figures differ, and what may come, always marked as announced, expected by others or her own estimate. *Compare this with the last article*, *how does this relate to my trip* |
| **A case** | *Lay out the case* puts everything you read into one timeline and says what does not fit. Asked who did it, she names nobody |
| **Documents, code, what you copied** | *Analyse this document* gives its outline, figures, dates and open points. She says what an error means. *What did I copy*: read only when you ask, and never kept |
| **Places and trips** | A place in a mail brings up a map with the distance, the local time and what links it to your other places. *Plan my Kyoto trip* gives the days, the route and what does not fit, with buttons for the flight, train and hotel pages. She never books or pays |
| **Schedule, sums and timers** | Speaks up before what you kept begins, and gets the files for it ready. *What is 15% of this*, *split it by four*, *set a timer for ten minutes* |
| **Games** | Reads the board off the screen: the best move in 2048, the squares proven safe in Mines. A game she was never taught she goes by how it is built, or she reads its rules off the page |

### Talking and doing

| | |
|---|---|
| **Does what you say, without a model** | *Click save*, *scroll down*, *open a new tab*, *snap this to the left*, *replace Monday with Tuesday*, *make this bold*, *take dictation*, *search the map for Cusco*, or several in one breath: *open notepad and type Dear Sam*. All under the same rules, log and stop |
| **Talks** | Answers from what is under the reticle, goes on at *more*, understands *go deeper* and *map it*, jokes when asked. Free conversation needs a model: one on your computer, Claude, or any OpenAI-compatible server |
| **Quiet unless asked** | What she finds by herself she shows. She speaks when spoken to; `--chatty` changes that |
| **Her voice** | Angerona: warm, bright and quick, made on the processor, 94 MB, fetched once. Her tone goes with what she reads: grave over bad news, glad over good. Four more voices to choose from |
| **Hands tasks to NVIDIA NOCA** | *Have NOCA …* shows the exact task on a card and starts it only on your yes. What NOCA reports is shown, never obeyed. NOCA is a program of its own; no real task has been run this way yet |
| **Windows she makes** | Cards, tables, charts, forms and small apps, made on the spot. They stand in two tidy columns at the edges and leave when what they are about is gone |

### Learning, and staying out of the way

| | |
|---|---|
| **Fetches what she lacks** | A small start. She knows [what else there is](aurelia/hud/README.md#what-she-can-add-to-herself), and gets it when it is of use or when you ask. Large files can go to another drive: *store your files on F:* |
| **Learns, and asks** | *This is my bike*, and she knows it from then on. She can ask a free AI, a paid one or the council, after showing you what would be sent |
| **Can be checked** | What she saw and did is on record, on your computer, and [a second program](aurelia/hud/README.md#checking-her-work) goes over it |
| **Steps aside** | Ctrl+Alt+I and she ignores the screen, for homework, a film or a game. During a call she keeps to captions |
| **Lets go at once** | When Windows asks for an administrator, or the screen is locked, the normal pointer is back in a blink. If she ever falls over she comes back by herself and writes down why |
| **Updates** | Checks, downloads, verifies, installs and restarts by herself or with one button in the quick menu, and goes back when the new version does not start |

### Abilities with a switch of their own

In the menu under *Abilities*, each with its own guide. The last column says how it starts out.

| | | |
|---|---|---|
| [Lock-on for every sign, number and word](docs/abilities/lock-on.md) | Each piece of lettering in a video gets a targeting box that follows it, is cleared up when hazy, translated, looked up and logged, with a brief window at the side: website, map, and what it has to do with the rest | on |
| [Field report](docs/abilities/field-report.md) | "Field report": all she gathered from a video on one board, with a line for whatever ties two findings together, what does not fit, and what is still open | on |
| [Plane trace](docs/abilities/plane-trace.md) | A plane in a video is scanned, its tail number read and looked up, and its position now shown on a map that moves with it. "Show that plane in God's Eye View" follows it on the globe | on |
| [Vehicle scan](docs/abilities/vehicle-scan.md) | The same for every car, tram, bus, train, truck, motorcycle and boat: what it is, what stands on it, where its line runs and who runs it, or what is known of the model. Number plates are never looked up | on |
| [Person scan](docs/abilities/person-scan.md) | Rest on one person: uniform, clothes, and what they carry, each piece shown by itself. Nothing about who they are | on |
| [Knows what you are at](docs/abilities/aware.md) | Working, reading, watching, playing, in a call or away. From that she decides whether a word from her is welcome: a silent line first, her voice only for what cannot wait | on |
| [Glance and pointing](docs/abilities/pointing-and-glance.md) | *What am I missing here?*, *where is the third function down?*, *click the second link*, *read me the third paragraph* | on |
| [Short answers](docs/abilities/brevity.md) | The conclusion first, and the rest on one card | on |
| [Natural conversation](docs/abilities/natural-conversation.md) | Cut in at any time, *mm-hm* lets her go on, *hold on* and *go on*, a soft voice for a soft voice | on |
| [Widgets](docs/abilities/widgets.md) | *Watch the memory as a chart*, *pin that*, *bring it back*. A model or another program opens one with a single call | on |
| [Small apps](docs/abilities/small-apps.md) | *Make me a trip calculator from Lisbon to Porto*: sliders, figures, a chart and a map that follow each other | on |
| [Holograms](docs/abilities/holograms.md) | A 3D model to turn and take apart; *show me my system* and *show my branches* as a net of glowing nodes | on |
| [Tool servers (MCP)](docs/abilities/tool-servers.md) | Uses the tools of the servers you list, asks before each use until you trust one, and takes what they answer as data | on, none listed |
| [Carries on offline](docs/abilities/armour.md) | When the line or a service drops, a model on this computer takes over in the middle of the turn | on |
| [Watches over the computer](docs/abilities/perimeter.md) | What is unusual for this hour, and what is new at its edges. She only looks | on |
| [Your home](docs/abilities/home.md) and [modes](docs/abilities/modes.md) | Lights, scenes and warmth through your own Home Assistant; *workshop mode*, *back to normal* | on, until connected idle |
| [Good morning](docs/abilities/good-morning.md) | One quiet line when you come back, and the day in a window when there is something in it | on |
| [Sounds with a place](docs/abilities/sounds.md) and [small animations](docs/abilities/small-animations.md) | Each kind of event has its own sound, from the side it happens on; movement only where something is really going on | on |
| [Screen memory](docs/abilities/screen-memory.md) | *Pull up that terminal error I had on Tuesday*. Kept on this computer only | **off** |
| [Work ahead](docs/abilities/work-ahead.md) | A reply, a cause or a summary made ready in quiet moments. She never sends anything | **off** |
| [Notice what I copy](docs/abilities/aware.md#what-you-copy) | Tells a copied error, address or link from plain text, and offers the next step in one line | **off** |
| [AI sign reader](docs/abilities/sign-reader.md) | The signs she cannot make out go to an AI that sees, as small cut-outs: one on your computer first, else the one you pay for | **off** |
| [Hand gestures](docs/abilities/hand-gestures.md) | Take hold of her windows in front of a webcam, flick them away, or stop everything with an open palm | **off** |

Those that need a webcam, a microphone, Home Assistant, a tool server or a lost line were tested with made-up counterparts, not yet with real ones. Each guide says what it cannot do.

### Keys

| | |
|---|---|
| Ctrl+Alt+Space | Talk or type |
| **Ctrl+Alt+M** | **Quick menu**: her version, the update button and every setting |
| Ctrl+Alt+L | Hold on to what is locked, or let go |
| Ctrl+Alt+S | Mark everything on the screen, and again to clear it |
| Ctrl+Alt+W | *That's wrong*: she takes her next guess |
| Ctrl+Alt+I | Ignore the screen, and again to come back |
| Ctrl+Alt+R | Reticle off, with the normal pointer, and on |
| **Ctrl+Alt+Shift+F12** | **Stop everything** |

*Help* shows the rest, and *what can you add* what she could still fetch.

### How well it works

Measured, not promised. How each was counted is in [the guide](aurelia/hud/README.md).

| | |
|---|---|
| Signs in three street videos | 24 of 37 by herself, 31 of 37 with a free AI on the computer helping; a letter off still counts. Counted before 0.6.3 |
| Number plates | All 8 on clear photos, none of 8 smeared by a video: those get a box and no guess |
| Uniforms, on 92 people from photos and street films | 31 named, all 31 rightly; none on anybody in everyday clothes. Some that are half hidden she leaves unnamed. Her limits were set on these same pictures, so expect a little less on others |
| Clothes, on 32 people | Of 101 pieces named 70 were right, 23 there but with a wrong colour or sort, 8 not there |
| Country of a random street photo | Right at the first guess about 6 times in 10; about 99 in 100 where she says she stands by it |
| 48 random photos without any text | 34 named right, 7 named something else in the photo, 7 wrong or doubtful |
| A playing video, on the Windows test computer | 52 pictures a second with her, 57 without |
| From resting the pointer to the lock, on Windows | About a tenth of a second |

**What she still gets wrong:** ornate, handwritten and smeared signs, clumsy translations, small jewellery, and the model of a car, which is mostly only colour and type.

### Pictures

![A ferry in Helsingborg: the name on its side is locked on to, and at the right stands whose it is: a Danish ferry operator with its head office, its website and its facts](media/assistant-behind.jpg)

![A cargo aircraft at Taoyuan: boxes on its name, its tail number and the signs behind it, with the whole plane trace at the right and the flights in the air on a map](media/assistant-lockon.jpg)

![A tram in Prague: line 22 read off its front, where the line runs, who operates it, and the ends of the line on a map](media/assistant-vehicles.jpg)

![The field report on a walk through Vancouver: the street she worked out, how she knows, what came by when, and a board of which shops stand together](media/assistant-report.jpg)

![A night market in Taiwan: a lantern read and put into English, the signs already seen on the left, and a map that shows the island, because the town is not known](media/assistant-signs.jpg)

![A tram in Osaka, locked on to, with a sign beside the line read and put into English](media/assistant-tram.jpg)

![A cargo aircraft at Leipzig: the number read off its tail, and the country it is registered in](media/assistant-tail.jpg)

![A photo of Shibuya Crossing: what is on it, what one person wears piece by piece, and buttons to find something like it](media/assistant-wear.jpg)

![Istanbul from above in God's Eye View, beside the street video it belongs to](media/assistant-globe.jpg)

From earlier challenges:

![Where was this taken: the country, the state, the road and the spot, each step with what gave it away, and the road sign marked on the photo](media/assistant-where.jpg)

Of random street photos she gets the country right about six times in ten at the first guess; what she says she stands by is right about 99 times in 100.

![The war in Ukraine across four newsrooms: what happened when, where, who says what, what may come, and what it means for a made-up convoy](media/assistant-news.jpg)

![A Moon drawn on the wallpaper: she says it is the Moon, in a drawing of a night sky, and brings up what is known and new about it](media/assistant-drawn-moon.jpg)

![A van in a photo: named, then its parts found, with the reticle on a wheel](media/assistant-van.jpg)

![A playing video: locked on to a moving boat](media/assistant-boat.jpg)

![Mines, on its own page: the squares that are proven safe in green, the mines in red](media/assistant-game.jpg)

![A made-up case: who was where and when, by a statement and by the door log, and what does not fit](media/assistant-case.jpg)

![A trip to Peru planned from a mail and two notes: the way, the days, and pages to book it](media/assistant-peru.jpg)

- **Run it:** see the commands [above](#see-it-work). [The guide](aurelia/hud/README.md) also says what has
  not been tested yet. For free conversation, get a local model first: `ollama pull qwen3:4b`.
- **Small computers:** made to fit a GTX 1060, though not yet measured on one. Every feature is in every profile.
- **Private by default:** a model on your own computer, unless you choose another.
- **Built with** [NVIDIA NOCA](third_party/noca/README.md) (Apache-2.0) and
  [OpenUI](third_party/openui/README.md) (MIT). Places come from
  [GeoNames, Natural Earth and OurAirports](aurelia/data/README.md), usual English words from
  [SCOWL](third_party/scowl/COPYRIGHT), and names of shops and makes from the [name-suggestion-index](https://github.com/osmlab/name-suggestion-index), BSD 3-Clause; under [its terms](third_party/name-suggestion-index/LICENSE.md).
- **Works with [God's Eye View](https://github.com/bilawalsidhu/gods-eye-view)** by Bilawal Sidhu, a live 3D globe
  of public data (MIT). Say *show it on the globe* and she stands you where a photo was taken. None of it is in
  this repository: she fetches it from its own source the first time, and [says how](third_party/gods-eye-view/README.md).

---

## Storyline scenes

An app such as Consilium sends Aurelia a **storyline** as plain data: a few linked windows, what
ties them together, and the order to tell it in. Aurelia opens the windows beside what you are
looking at, draws leader lines between the elements that match, and narrates it one beat and
one window at a time, with back, pause, voice-off and quiet hours under your control.

![A storyline being told by the Aurelia HUD](media/storyline-briefing.png)

*The real code, drawn without a display. Not yet recorded on a Windows or macOS desktop.*

- **Run it:** `python -m pip install -e ".[hud]"` then `python -m aurelia.spatial --demo`.
  See [`aurelia/spatial`](aurelia/spatial/README.md).
- **Send it a scene:** the [Scene v1 contract](wire/scene/v1/README.md) defines the messages
  and the local bus at `ws://127.0.0.1:8765`. A scene says what things mean, never how they
  look, so it is drawn in whichever theme is active.
- **Trust:** a scene is data. Nothing in one is run, fetched or read as markup, and a choice
  you click is only reported to the app that asked.

---

## Concept demo: where it is going

[![Aurelia HUD concept demo: animated mockup of the reticle, Link Peek, window scan, Wire Bus and approval flow](media/aurelia-concept-demo.gif)](media/aurelia-concept-demo.mp4)

**This is a concept mockup, not footage of working software.** It is a scripted animation that shows the planned behaviour: the targeting reticle, Link Peek, the window scan with Calendar, Map and Contact panels, the Wire Bus, and the propose, approve, execute trust model. Watch the [full-quality MP4](media/aurelia-concept-demo.mp4) (63 s). The animation source is in [`tools/concept-demo/`](tools/concept-demo/).

---

## Unified vision and JARVIS ingestion

Aurelia HUD is the first subsystem of the larger Aurelia platform. The approved direction is to build the augmentation engine first, audit the existing JARVIS application, bridge it temporarily, migrate verified reusable capabilities, then retire the standalone installation only after feature parity, security validation, data migration and rollback tests. Preserve the original repository and Git history as an archive. No JARVIS source has been migrated as part of this documentation update.

Consilium AI, AngeronaSuite and Daedalus remain independent specialized providers connected through scoped Wire Bus interfaces. Future capabilities include natural voice, encrypted local memory, proactive assistance, mission management, named operational protocols, multimodal interaction, cross-device coordination and controlled self-improvement.

**Full specification:** the [Aurelia Unified Master Blueprint](docs/aurelia-unified-master-blueprint.md) is the single reference document. It merges the original master blueprint, the expanded blueprint and the ecosystem consolidation plan, and adds the focus, eye-tracking and instant-analysis design. The [Tool Center release contract](tool-center/v1/README.md) keeps provider discovery separate from signed-installer, compatibility and rollback acceptance.

See the [Unified development and JARVIS ingestion roadmap](docs/unified-roadmap.md) for the fifteen planned subsystems, sixteen companion capabilities, five research pillars, operating modes, autonomy levels, benchmark targets and migration acceptance gates. The [JARVIS migration audit and parity ledger](docs/jarvis-migration-audit.md) pins the first source baseline, maps settings and durable data, and names the evidence required before archive approval. The [JARVIS migration v1 tools](migration/jarvis-v1/README.md) provide deterministic read-only inspection plus backup-bound apply, verify and rollback for non-secret settings, tasks and projects. Imported settings remain staged and the tools have no archive operation.

See the [Aurelia execution roadmap](docs/aurelia-execution-roadmap.md) for current candidate evidence, provider order and the exact acceptance gates required before work is promoted. The implementation phases below describe build order; execution gate numbers are separate.

---

## The design it grew from

*From here on this is the original plan, written before most of the program. What runs today is under [The assistant](#the-assistant). Of what follows, the reticle, the lock, the boxes with details, the scan of a window, the cards and the hotkeys are built. **Not built:** eye tracking and everything that rests on it, starting at login, a second computer as a sensor, and macOS.*

Aurelia HUD is a Python + PySide6 app for **Windows 10/11** that is meant to run in the background from login. Windows is the primary platform. macOS is a secondary target for after the Windows version is stable, so the code keeps OS-specific parts behind adapters. It draws a transparent overlay that you can click straight through, and it adds four things to your desktop:

1. **Adaptive Targeting Reticle.** A reticle follows your pointer and uses spring-animated brackets to lock onto whatever you hover: text, links, images, or UI controls. Each lock gets a small entity tag (`[TXT]`, `[URL]`, `[EVT]`, `[LOC]`, `[CNT]`, `[SEC]`).
2. **Context & Action Engine.** Aurelia scans the active window (an email, a document, a web page) for things you can act on, such as dates, addresses, people, phones and links. It shows one-click **Calendar**, **Map** and **Contact** panels side by side.
3. **Bidirectional Wire Bus.** A local, permission-scoped API lets local LLMs (Ollama) and multi-agent systems (Consilium AI, AngeronaSuite, Project Cicero) *read* screen context and *drive* the HUD: point the reticle at things, spawn cards, and walk you through workflows step by step.
4. **Look-to-lock focus and instant analysis.** The mouse and your eyes drive the same lock-on. Move the mouse and the reticle snaps to objects; let go and it snaps to whatever you look at, on any monitor. Each lock opens an analysis panel that is already filled in, because Aurelia analyzed the object before you looked.

## Example: an appointment email

You open this email:

> *"Hi Luke, confirming our Thursday, Dec 17 sync at 14:30 with Marcus Vance (marcus.vance@example.com | 719-555-0194) at 415 S Sahwatch St, Colorado Springs, CO. Bring your laptop."*

Aurelia brackets the date `[EVT]`, the address `[LOC]` and the person `[CNT]` in amber, right on top of the email. It then opens three panels along the edge of the screen:

| Panel | What it shows | Actions |
|---|---|---|
| `[CALENDAR WIRE]` | Sync w/ Marcus Vance · Thu Dec 17, 14:30–15:30 · conflict check | **+ Add event** (native calendar or `.ics`) |
| `[MAP WIRE]` | 415 S Sahwatch St · mini map and route ETA | **Open route** · **Copy address** |
| `[CONTACT WIRE]` | Marcus Vance · email · phone | **+ Save contact** (OS contacts or vCard) |

**Execute all** runs all three actions with one click and folds the panels back into the reticle.

## Look, lock, analyze

This is the planned JARVIS-style interaction. Full detail is in [Part III of the blueprint](docs/aurelia-unified-master-blueprint.md#part-iii--focus-gaze-and-instant-analysis-new).

**One focus pointer, two inputs.** Mouse and gaze feed a single focus point. Whichever moved last is in control. Any mouse movement takes over instantly; when the mouse goes quiet, gaze resumes. Everything downstream sees only "focus locked on target X".

**Eye tracking that survives a monitor change.** One camera per monitor, all running all the time. A gaze arbiter picks the best camera every frame, so there is no switching delay when you turn to a screen that the first camera cannot see. A one-time calibration maps every camera into one shared screen space. A second machine (for example a Mac linked by Ethernet) runs a small sensor agent and joins the same space.

**Lock-on that forgives imprecise gaze.** Aurelia waits for a fixation, snaps to the nearest target, and keeps the lock sticky so it does not flicker between neighbours. Looking never clicks; a key, button, voice command or deliberate dwell confirms.

**Analysis panels that open instantly.** Panels come from a pre-built pool, so showing one takes a single frame. They fill in layers:

| Tier | When | Content |
|---|---|---|
| 0 | Same frame as the lock | Outline, tag, label and cached basics |
| 1 | Within a few hundred ms | Type, state, quick facts and actions from fast local analysis |
| 2 | Streaming after | Deeper analysis from Consilium and larger models |

Aurelia pre-analyzes visible targets in the background, within a resource budget, so a lock reveals what is already known. One live panel follows your focus, a key pins it, and panels always open beside the target.

**Coordination view.** A docked strip shows which agent is working on which target, with attribution inside each panel and a queue of proposed actions waiting for your approval.

| Sensor tier | Hardware | Good for |
|---|---|---|
| 1 | Webcams + software gaze estimation | Large targets and screen regions; the first build |
| 2 | Infrared eye-tracker bar per monitor | Individual UI controls |
| 3 | Eye-tracking glasses | Any screen, with no handoff at all |

## Reticle states

| State | Trigger | Behaviour |
|---|---|---|
| Roaming | Focus point moving (mouse or gaze) | Minimal crosshair follows the focus point |
| Target lock | ~120–200 ms dwell (mouse) or a gaze fixation | Brackets spring to the element's bounds and show a tag |
| Peek | ~300–500 ms dwell or modifier key | Translucent drawer slides open with a link preview, an analysis panel or text actions (Copy, Summarize, Explain, Broadcast to Hive) |
| Window scan | Hotkey, focus change, or agent command | Scans the whole window in one pass and opens the action panels |

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│ Layer 1  HUD Overlay (PySide6)                               │
│          transparent, always-on-top, click-through, multi-   │
│          monitor; input enabled only over active cards       │
├──────────────────────────────────────────────────────────────┤
│ Layer 2  Perception Engine                                   │
│          Accessibility wire: Windows UI Automation / macOS AX │
│          Vision wire: screen capture + local OCR fallback    │
│          Gaze wire: camera sensors + per-frame arbiter       │
├──────────────────────────────────────────────────────────────┤
│ Layer 3  Wire Bus                                            │
│          local IPC (named pipes / Unix sockets) + optional   │
│          authenticated LAN bridge, capability tokens         │
├──────────────────────────────────────────────────────────────┤
│ Layer 4  Entity & Action Router                              │
│          regex/parsers for URLs, dates, addresses, emails,   │
│          phones + optional local LLM extraction (Ollama)     │
│          → pluggable action executors                        │
└──────────────────────────────────────────────────────────────┘
```

### Wire Bus contract (draft)

The first executable contract is now published in [`wire/v1/`](wire/v1/):
JSON Schema definitions, approval/denial and failure fixtures, and contract
tests for approved context sharing, structured results, stale context, and an
offline Consilium provider. The topic and command catalog below remains the
broader planned surface; v1 deliberately starts with the narrow Council link.

**Streams** (what agents can read; each needs a scope):

| Topic | Payload |
|---|---|
| `hud.pointer.target` | Hovered element bounds, app name, UI role, text snippet or URL |
| `hud.window.entities` | JSON of events, locations, contacts and links found in the focused window |
| `hud.selection.capture` | Explicit text or region snapshots (dwell, hotkey or voice) |
| `hud.focus.target` | The locked target, its input source (`mouse` or `gaze`), monitor and confidence |
| `hud.panel.state` | Open panels, their targets, fill tier and pinned status |
| `hud.agent.status` | Which agent is working on which target |

**Commands** (what agents can drive):

| Command | Effect |
|---|---|
| `hud.reticle.lock(bbox, label, color)` | Point the reticle at a region on screen |
| `hud.card.spawn(card_payload)` | Show a card (AI summary, diff, security alert) near the cursor |
| `hud.guidance.step(workflow_steps)` | Walk the user through a UI flow (STEP 1/4, 2/4 …) |
| `hud.action.execute(wire_id, payload)` | Run a Calendar, Map, Contact or Clipboard action, after a permission check |
| `hud.panel.update(target_id, tier, payload)` | Stream analysis into the panel for a target |
| `hud.agent.report(task_id, status)` | Report progress for the coordination view |

Capability scopes: `READ_HOVER`, `READ_WINDOW`, `READ_FOCUS`, `SPAWN_OVERLAY`, `UPDATE_PANEL`, `EXECUTE_OS_ACTION`. Raw gaze samples and camera frames are never published on the bus. Agents get only the scopes you grant them. Any OS action needs your confirmation unless you have explicitly allow-listed it.

## Privacy & safety

A tool that reads your screen and accepts commands from other programs needs firm limits. These are design requirements, not extras:

- **Local-first.** Pictures of your screen stay on your computer unless you connect a model elsewhere or say yes to sending one. To look things up, she asks open services for the *name* of a thing, such as a sign, a place or a flight. `--no-research` stops that.
- **Blocklists.** Aurelia does not look at password managers, private browser windows and any window you name with `--private WORD`. Add your bank's name there yourself.
- **Instant kill switch.** Ctrl+Alt+Shift+F12 stops everything she is doing, and Ctrl+Alt+I makes her look away.
- **Scoped agent trust.** Every bus client authenticates and receives the smallest set of capabilities it needs. LAN access is off by default.
- **Treat screen text as untrusted.** Text Aurelia captures from the screen is data. It never becomes instructions for a connected agent without your confirmation, which guards against prompt injection from web pages and emails.
- **Visible indicator.** The HUD always shows when it is capturing the screen or a camera.
- **Gaze is opt-in and local.** Eye tracking is off until you enable it, per camera. Camera frames are processed in memory on the machine that captured them and are never stored or sent. Agents see only the target you locked, not where you looked.
- **Looking never executes.** A confirm action is always separate from looking, and blocklisted windows are never gaze targets.
- **Fair play.** Gaze lock-on in games is for single-player and offline use. Aurelia does not inject input into multiplayer or anti-cheat-protected sessions.

## Platform requirements

Windows 10/11 is the primary target. The macOS column shows the planned equivalents for a later port.

| | Windows 10/11 (primary) | macOS 13+ (later) |
|---|---|---|
| Overlay | Qt frameless + `WS_EX_TRANSPARENT` / layered window | Qt frameless + `NSWindow.ignoresMouseEvents` |
| Accessibility | UI Automation (`comtypes` / `uiautomation`) | AXUIElement (`pyobjc`), needs **Accessibility** permission |
| Screen capture | `mss` / Windows Graphics Capture | ScreenCaptureKit, needs **Screen Recording** permission |
| OCR | Windows.Media.Ocr or PaddleOCR / RapidOCR | Apple Vision (`VNRecognizeTextRequest`) |
| Camera (gaze) | Media Foundation / OpenCV | AVFoundation, needs **Camera** permission |
| Auto-start | Task Scheduler (OnLogon) or Startup registry key | User LaunchAgent (`RunAtLoad`, `KeepAlive`) |
| IPC | Named pipes | Unix domain sockets |

Python 3.11+ and PySide6 6.6+ are expected.

## Where things are

| | |
|---|---|
| `aurelia/sense` | What is on the screen: controls, words, shapes, movement, and what to snap to. A process of its own |
| `aurelia/reticle` | The reticle, the hidden pointer, and marks on the screen |
| `aurelia/mind` | Pictures, signs, places, news, conversation, voice and models |
| `aurelia/control` | Rules, approvals, the log, and NOCA's computer and terminal controllers |
| `aurelia/hud` | What ties them together; the abilities are in `aurelia/hud/features` |
| `aurelia/openui` | The language a model writes windows in |
| `aurelia/spatial` | Storyline scenes and the windows themselves |
| `aurelia/review` | The program that checks her record |
| `wire`, `migration`, `tool-center` | Public contracts and the JARVIS migration tools |
| `docs/abilities` | A guide for each ability with a switch |

## Roadmap

This is the conceptual subsystem sequence. Release promotion follows the evidence requirements in the [execution roadmap](docs/aurelia-execution-roadmap.md).

| Phase | Goal | Done when |
|---|---|---|
| **0 — Spikes** | Prove the risky parts on Windows | Click-through overlay, UI Automation hit-test at the cursor, OCR on a region, and a single-webcam gaze-region test each work in a throwaway script |
| **1 — Overlay + reticle** | Windows tray app, Task Scheduler auto-start, animated reticle | Reticle runs at 60 FPS with low CPU; auto-start and the kill switch work |
| **2 — Hover perception + lock-on** | Snap to text and links via UI Automation, with OCR fallback; focus pointer and lock-on engine driven by the mouse | Locks onto links in Chrome, Edge, Firefox and Outlook; sticky lock does not flicker |
| **3 — Window scan + action cluster** | Entity extraction plus Calendar, Map and Contact panels | The appointment-email demo works end to end |
| **4 — Link Peek + instant analysis panels** | Preview drawer, panel pool, layered fill, background pre-analysis | Tier 0 appears within a frame of a lock; pin, follow and dismiss work |
| **5 — Wire Bus + coordination view** | Local IPC with scoped tokens; Consilium AI and Ollama clients; agent strip | An agent reads `hud.focus.target` and streams a panel update |
| **6 — Gaze input (single camera)** | Webcam sensor, calibration, hold-to-engage, mouse/gaze takeover | Look-to-lock works on one monitor for large targets; nothing activates from looking alone |
| **7 — Multi-camera and cross-machine handoff** | Gaze arbiter, shared screen space, sensor agent on a second machine | The lock survives moving between monitors and between machines |
| **8 — JARVIS audit and bridge** | Inventory existing capabilities and establish a temporary adapter | Verified backup, feature inventory and scoped bridge tests |
| **9 — JARVIS ingestion** | Migrate reusable capabilities into Aurelia modules | Feature parity, migration integrity, security and rollback pass |
| **10 — Consolidation** | Retire standalone JARVIS and expand companion capabilities | Acceptance gates pass; original repository archived |
| **11 — macOS port and ecosystem** | Stable OS adapters, specialized providers and cross-device handoff | Signed, notarized macOS core and authenticated integration tests |
| **12 — Research and optimization** | Semantic cursor, dynamic interfaces, focus fusion, predictive intent and benchmarking | Reproducible results against documented baselines |

## Visual language

The canonical Aurelia project icon is the [cyan intelligence core emblem](media/aurelia-icon.svg). Future app, tray and installer packaging should use platform-appropriate derivatives of this asset.

Translucent obsidian panels `rgba(10,14,20,0.86)` · cyan `#00F0FF` for neutral locks and previews · amber `#FFB000` for actionable entities · crimson `#FF2A55` for threats · JetBrains Mono / Fira Code headers · chamfered corners, light scanlines, spring-damped motion. Panels flip at screen edges and stack so they never cover the text they came from.

## Contributing

This project is early. Please open an issue to discuss an idea before sending a large PR.

## License

No license has been chosen yet. Until one is added, all rights are reserved.
