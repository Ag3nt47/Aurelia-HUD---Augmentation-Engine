# The assistant

A reticle takes the place of the mouse pointer and locks onto whatever is under it. What you rest
on is woven into a live storyboard. You talk or type to Aurelia, it answers, draws on the screen,
and does things on the computer with your approval.

![Two documents that disagree, found by resting the reticle on each](../../media/assistant-storyboard.jpg)

*The real program on a Windows desktop, with no model running. It read a mail and two notes through the
reticle and said so when they disagreed.*

## Start it

```
python -m pip install -e ".[assistant]"
aurelia
```

On Linux, install `tesseract-ocr` and the system's `python3-gi` and `gir1.2-atspi-2.0` packages too, and `libva-drm2`
and `libpulse0` for sound.

| Keys | |
|---|---|
| Ctrl+Alt+Space | Talk or type |
| **Ctrl+Alt+M** | **Quick menu**: her version, one button that brings her up to date, and every setting |
| Ctrl+Alt+L | Hold on to what is locked, or let go |
| Ctrl+Alt+S | Mark everything on the screen, and again to clear it |
| Ctrl+Alt+Up / Down | Widen or narrow: word, line, paragraph, control, window |
| Ctrl+Alt+B | Live storyboard |
| Ctrl+Alt+R | Reticle off (the system's pointer comes back) and on |
| Ctrl+Alt+V | Instruments around the edge |
| **Ctrl+Alt+I** | **Ignore the screen**, for homework, a film or a game: no looking, windows, speech or sounds, and the normal pointer. Once more, and she is back |
| Ctrl+Alt+W | *That's wrong*: she drops the name she gave and takes her next guess |
| **Ctrl+Alt+Shift+F12** | **Stop everything** |

When another program has one of these, a spare is used; the tray menu and *help* show the keys that work.

Things it understands by itself, with no model: *brief me*, *what is this*, *compare these*, *lock*,
*wider*, *scan the screen*, *lock on to 14*, *find the save button*, *hide details*, *look away*, *show the storyboard*, *note that …*, *remember that …*, *where is Lisbon*,
*show me the flight from JFK to Heathrow*, *what is at 48.8584, 2.2945*, *what's next*, *remind me to …*,
*get me ready for …*, *plan my Kyoto trip*, *open the hotel and train pages*, *use your own voice*, *ignore the screen*, *how sure are you*, *clear this up*, *find the tyres in this picture*, *read the metadata*, *eyes only*, *what can you add*, *help*, *ask Consilium …*, *stop*. Anything else is a conversation, which needs a model.

## What it sees

![The reticle locked on to a number, and a box that says another document has a different one](../../media/assistant-lock.jpg)

Rest on anything: a button, link, field, tab, menu, word, picture or plain shape, in any program. The reticle locks, a
ring closes around it, and a line runs out to a box that says what it is, what it holds, what state it is in, what can
be done with it, its keys, its window, and what else you read about it. *Hide details*, or the tray menu, leaves the box out.
It does not come up over the bare desktop, nor over a whole window.

**A box of text is read as a whole.** With the pointer anywhere in a paragraph, a mail, a dialog or a card, she reads all of
it: what it says in one sentence, what it asks of you, its days, places and amounts, and how long it takes to read. On a word
the brackets close on that word and the box says what the word is, such as a date and how far off it is, or an amount and
what it is for, while four quiet corner marks show the box it belongs to. Ask *what does this say*, *what does it ask*, *read this to me* or
a question such as *how much is the hotel*, and she answers from the box at once, without a model. *Lay this out* turns the box
into a card: what it says, its days in order, its places on a map, and buttons for what could be done.
**What you copied.** Copy a text anywhere and say *what did I copy*, *read what I copied* or *lay out what I copied*: she reads it the same
way, and for two minutes *this* means that text, so *what does it ask* and *how much is the cabin* are answered from it. On Linux
*what did I select* reads what is marked without copying. She looks at the clipboard only when you ask. What it said, and what she
says about it, is not written to her record or the storyboard, and something that looks like a password or a key she leaves alone.
Amounts are read in dollars, euros, pounds, yen, kroner, francs, rupees and other currencies, by sign, name or code.

**Sums.** With the reticle on a figure, or in the text that holds it, she works these out herself, exactly, with a model or without:

| Say | She answers |
|---|---|
| *what is 15% of this* | "15% of $1,200 is $180." |
| *add a 20% tip*, *19% VAT on this*, *10% off* | the share, and what it makes or leaves |
| *split it by four* | "$1,200 between 4 is $300 each." |
| *what's the total*, *add these up* | the amounts in the box, added; currencies are kept apart and never turned into one another |
| *convert this to miles*, *in celsius*, *5 miles in km* | lengths, weights, volumes, speeds and temperatures |
| *how long until this*, *how many days until then* | the days to the date under the reticle, or since it |
| *12 * 7.5*, *what is (240 + 60) / 4* | plain arithmetic |

Where a line holds two amounts she asks which one you mean. She knows no exchange rates, so she does not change money.

**Timers.** *Set a timer for ten minutes*, *timer 5 min for the pasta*, *wake me in an hour*; *how long is left*; *cancel the timer*.
A timer rings with a sound and "Time is up", also while she ignores the screen, because you asked for it; eight can run at once.
They are kept in memory only: closing her ends them. *Remind me in 20 minutes to call Sam* goes on your schedule instead, and stays.

**Everyday questions**, answered without a model:

| You say | She does |
|---|---|
| *how far is Kyoto*, *how far is it from Tokyo*, *how far is Paris from London* | the distance in a straight line, in km and miles, the direction, and both on a map. One place is enough: the other is the one under the reticle, the last one on a map, or home |
| *what time is it in Tokyo*, *what is the time difference to New York* | the time there, and how many hours ahead or behind you |
| *remind me of this*, *add this to my schedule*, *remind me of this tomorrow at nine* | the line under the reticle goes on your schedule, at the day and time it names or you name |
| *copy this*, *copy the line*, *copy the paragraph* | the word, its line or the whole box goes to the clipboard |
| *how many words is this*, *how long does this take to read*, *spell this* | counted from the box the pointer is in; a word is spelt out |
| *note that …*, *take a note: …*, *show my notes* | notes go on the storyboard; the list shows the latest first |
| *what did I miss* | what came up while she ignored the screen or stood aside |

While she ignores the screen she says nothing of her own accord. A question you type, or one that calls her by name, is answered all the same.

Her own windows keep off the text while it is read. The box beside the reticle takes the side of the word where it hides least
of the paragraph, and windows go beside the paragraph; where the text fills the screen they go where they hide least of it, never
on the place you are looking at and hardly on the lines that come next.

*Scan the screen* marks all of it at once, with a number on whatever can be used. Say a number, or *find the save
button*, and the pointer goes there. It never presses anything by that.

![The desktop after a scan, with a number on every icon and button](../../media/assistant-scan.jpg)

Apps are asked first, through UI Automation on Windows and AT-SPI on Linux. What they do not name, such as a game, a video or
a drawing, is read off the picture: words, and shapes with a clear edge. A program run as administrator does not answer
others on Windows, so there it is the picture only, unless Aurelia is run as administrator too.

## What it finds out

![A car: make and model, then its parts, each found and named by itself](../../media/assistant-car.jpg)

Rest on a picture, a video or anything a program does not name, and the box says ANALYZING, then what it is. Stay, and it
looks further; move on, and it stops.

| You rest | It |
|---|---|
| A moment | Names it, and for an animal its likely sex and age |
| 1.6 seconds | Looks it up: an info window, pictures, for an animal a map of where it lives, and what links it to your mails and documents |
| 4.5 seconds | Digs: the news about it, then each thing in the picture by itself, with thin numbered brackets around it and a line in the list "On this picture" at the side, figures and prices included: the helmet of a cyclist with where to buy one like it and reviews, the tyres of a car, its recalls and prices. Where the maker's name can be read on it, that very make |
| 9 seconds and more | Looks for what belongs to such a thing by name, reads what is written on it, and tells the setting, weather, light and plants. On the Moon and Mars she names the seas and craters in sight |

**Where her windows stand.** In two columns at the edges of the screen, and never in the middle. A column is as wide as the space
beside the picture or video allows, between 340 and 470 pixels on a wide screen. When it is full, the least important windows roll
up to their title, and a click on a title opens it again. When one goes, the others close the gap. A window that you drag stays where
you put it. The brackets around what you look at, and around each thing in it, are not drawn over her own windows.

A picture is studied once. When the pointer leaves it for a moment, or one of her windows comes to lie over its edge, she goes on
where she stopped. In a playing video the same list shows what is followed, with the scores, times and prices that can be read.

![The Moon, laid against her map: its seas and craters named](../../media/assistant-moon.jpg)

**What exactly is under the pointer** counts too. Rest on the cyclist's helmet, and the box is about the helmet, while the
cyclist stays known. **Percentages** say how sure she is, from how often she was right on 665 photos at the same score.

**What a file says about itself is the last resort.** She looks first. The file's own details (when, where and with what a photo or
video was made, who wrote a document, how long, how many pages, what is in an archive) are read only when looking did not tell her,
when she was unsure, or when you ask: *read the metadata*, *when was this taken*, *use everything you've got*. She always says that it
came from the file, shows it in a window of its own, and never raises a percentage for it. *Eyes only* turns it off altogether.
Pictures on public web pages are fetched for this only when you ask. Files that look like they hold keys or passwords, files on other computers
and files that are still in the cloud are not opened, and none of it goes to another AI.

![A hazy tail number, cleared up in a window of its own](../../media/assistant-haze.jpg)

**Too hazy to read?** A number that is not clear comes up in a window of its own. She clears it up in several ways and
says what it reads only as far as they agree; else she says that it is too hazy. It can bring back no detail that is not in
the picture.

| | |
|---|---|
| **An aircraft** | By the number painted on it: type, airline, route, and where it is now. One that belongs to a private person or a company of one is not followed or named, and pilots never are |
| **A page in the browser** | Read from its source, which is quicker and more exact than the screen: who wrote it and when, what else you read is about the same, and what others wrote. Mail, banks, shops' accounts and anything signed in are never asked for |
| **A place in Google Earth or Maps** | From the address of the page: what is there, and which of your mails and notes are about it |
| **A game** | Its guides and tips. For 2048 it reads the board and names the best move |
| **An app** | On the desktop, taskbar or Start menu: its maker, version, when it was installed, and whether its signature is valid |
| **An error, a file of code** | What the error means and where to look; what is in the file |

- **It learns.** What it met before it knows without asking. Say *this is my bike*, *call it …* or *no, that is a …*, and it knows
  that picture from then on. Meeting its first helicopter or beetle, it says so, fetches the names of a few hundred kinds, and tells them
  apart from then on. Passing things are forgotten after a while; what belongs to something you work on is kept.
- **It asks.** *Ask the free AI*, *ask Claude* or *ask the council what this is*. You see what would be sent first. The answer is kept.
- **It says what it lacks.** *What do you need* lists what it could not name or do. It never changes its own program: such a list
  is for you, a developer or the council.
- **Skin.** *What could this mark be*, over a close picture, shows the warning signs doctors look for and where to read more. It is no
  diagnosis, and nothing is ever said about somebody's looks or health unasked. People are never identified.
- **Large files** go where you say: *keep your files on F:*, or pick a folder in the tray menu.
- *Stop looking things up*, `--no-research` or the tray menu keeps it off the internet. Else what a thing is called, never the
  picture, goes to Wikipedia, Wikidata, DuckDuckGo, GBIF, iNaturalist, Google News, adsbdb or one of the open aircraft trackers.

The recogniser is [SigLIP 2](https://huggingface.co/google/siglip2-base-patch16-224) (Apache-2.0): 186 MB, fetched once, run on the processor. It is read while the pointer comes to rest on a picture, so the first look does not wait for it.
Where a look takes more than 0.3 seconds, she fetches the same model in a second form once you have looked at six pictures (372 MB; *get quicker eyes*
fetches it at once, *remove quicker eyes* takes it away). On the Linux test computer a look then took 274 ms where it took 437 ms, with the same name for
each of 29 test photos. On the Windows test computer both forms took about 0.2 seconds, so there she leaves it.
The model is the largest thing she holds in memory: 485 to 580 MB on Windows while pictures are looked at, 390 MB in the second form. She lets go of it after a
minute and a half without pictures and hands the memory back to the system; on Linux she kept it until now. Without it her main program holds about
300 MB on Windows and 170 MB on Linux. Learning a new kind also
needs the half that reads names, 599 MB, fetched the first time and kept with the other large files, on another drive if you like.
With 2,367 names to choose from, one word of its first guess fitted the label of 76% of 665 test photos, and one of its first five for 92%. It says
*looks like* when it is not sure, and a percentage only at 60 or less. *How sure are you?* always gives the number.

## Aircraft, signs and plates

![An airliner, its tail number, whose it is and where it is stationed](../../media/assistant-planes.jpg)

| Say, or rest on | What comes |
|---|---|
| A tail number on a photo or in a text | The type, whose it is, and where it is now; for airlines and public services also where they are stationed |
| *Track flight BA117*, *where is G-XWBA* | A map with the aircraft, its way, height and speed, asked again every 12 seconds until you close it, for a quarter of an hour at most |
| *What is flying over Boston?* | All that flies within 90 km, airliners by their flight |
| A picture of a type of aircraft | How many of them are in the air now, and over which countries |
| A road sign | What it asks, the exit, the road, where it leads and how far that is, with the map |
| A street name, a sign on a shop or a hotel | The place on a map, and for the largest one what is known about it |
| A number plate | The country or state, and for British ones when the car was first registered |

The positions come from volunteers' receivers: [adsb.lol](https://adsb.lol), [adsb.fi](https://adsb.fi), [airplanes.live](https://airplanes.live) and
[OpenSky](https://opensky-network.org), asked one after the other. They know nothing where no receiver is near, such as over an ocean.

### A street that goes by in a video

Rest the pointer on a video of a street, and she works through it by herself and without a word:

| What goes by | What she does |
|---|---|
| A sign on a shop, a café, a hotel; a street name | Takes hold of it with amber brackets that go along with it, writes what it is beside it, and puts a card at the edge away from it: what the place is, its address, when it is open, its site. After a few seconds the card scrolls; when the sign leaves the picture, or the next one waits, she lets go and the card goes. When the camera has walked past the sign before the map has answered, the card still comes, is read down for about six seconds and then goes |
| A sign in another language | The same, with what it says in English. It is translated on your computer |
| Any vehicle | A quick snapshot of it, and from that what it is. The model only when it clearly leads |
| Cars, buses, trams, boats, aircraft | Each gets brackets and a number, and stands in the list at the edge |
| People | Followed and counted, and no box, until you put the pointer on somebody: that one is boxed, followed and looked at closely |
| A car that is large enough in the picture | Its number plate gets a light amber box that goes along with the car, with what it says beside it once that was read well, or twice alike. The car's line in the list shows it too, with the plate enlarged. It is gone when the video is, goes into no file, and is never looked up |
| An aircraft | What it is, then the number on its tail. With the number: its type, airline and country, and where it is now, from the open networks and from God's Eye View where that is installed, with a map and a button that follows it on the globe. Not for one that belongs to a person or whose owner asked not to be shown |
| The street itself | A map of where it is, once she knows: from the page's title, or from a name on a sign that stands in one place only. With it the news from that town, and, when aircraft were seen in the video, what flies over that town now (now, and not when it was filmed) |

**What somebody wears and carries.** Rest the pointer on one person, in a video or on a photo, or go along with them for a second as they
walk. A window comes up at the right with how they look, and in some seconds it fills with every piece she can make out: hat, jacket,
trousers, shoes, bag, watch or necklace, each cut out, with its colour and its sort, and a button that looks for one like it in the
shops. A uniform is told first, within seconds: its kind, and the words of a service on it, such as POLICE. What they carry, such as a
camera, a guitar or a coffee cup, is shown when two networks agree on it. Move on to somebody else and theirs takes its place; if they walk out of the picture she finishes from what she saw. She looks
at the clothes and at what is plain to see beside them, such as a beard or a stroller, only on the one you point at, and never says
who somebody is: a name on a uniform is read past, and race, origin, age and health are not guessed at. The picture is not saved or sent: a shop is asked for "black leather jacket" and nothing else. It needs the ability
*Finding by name* (167 MB), which she fetches the first time. Tried on 32 people in photos she had not been tuned on: of 101 pieces named, 70 were right, 23 were there but with a wrong
colour or sort, 8 were not theirs or no such thing, and 26 were missed, mostly shirts under a jacket and small jewellery. A look takes
about 8 seconds on four idle cores, and longer while the computer is busy.

**Hands off.** The pointer need not be on the video. Leave the mouse alone for three seconds while a video plays anywhere on the
screen, and she finds it and follows it (it takes her about six seconds in all). With nobody at the pointer she also takes the
things in it in turn: a car, a bus, a tram, a boat, an aircraft, a dog, a horse. Each gets the lock brackets and a window of what she
knows of it for nine seconds, and is then let go, window and all. Signs come first. People are followed and not looked into by herself. What you locked yourself stays yours. Move the mouse, and from there the video is followed
only while the pointer is on it.

A sign is taken one at a time, the largest first, and not again for a minute and a half. **Put the pointer on a sign** and that one is
taken at once, whatever she was on, and held for as long as the pointer stays. Under the map of the street is a button, *Stand there on
the globe*. What stands still on the screen while the camera moves, such as a channel's mark in a corner, a clock or a caption, is laid over
the video and is not read as a sign of the street (it takes her four seconds of a moving camera to tell). A name she read only once, and not well, is not asked
about until she has read it a second time: the map is asked for what the sign says most often. Two lines of one board are one sign.
The names are looked up on the map of [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, near where the video is and nowhere else;
a name that is in several towns, with nothing to say which, is left alone.

**What stands on a vehicle, and every number.** Lettering has an engine of its own (`aurelia/mind/lettering.py`). What stands on a tram, a train,
a bus, a truck, a boat or an aircraft is told of that one: *Line M10 · number 9068 · BVG* beside its name in the list, and in its window. An aircraft's number
may come out of several hazy readings that agree. What is neither on a vehicle nor a sign, such as a platform's number, has one line of its own, *#*. A single reading is
believed only when it was very plain, else it takes two of different moments. *What signs did you see* and the field report have all of it. Anything that may be
a number plate is left to the plate reader and kept nowhere else.

**A snapshot of each.** A street goes by faster than anything can be looked up. So of every sign and every vehicle the sharpest view is kept,
and read, translated and looked up from that in the background, whether it is still in sight or not. The list *Seen on the way* at the left shows
them. The snapshots are gone when the video is; of people none are kept.

**Where things stand.** The map is at the top left. What she is looking into now is at the right. All that is known already is at the left, below the map.

**How good it is.** Reading needs the *reader* ability (she fetches it when a video first shows lettering). A sign she did not read well is
read again from its snapshot by a larger reader, one line in a second or two. Signs are looked for every second or so, less often on a slow computer: one that is
gone sooner is missed. Small, slanted and ornate lettering is still misread at times, and a name read wrongly is not found on the map.

Plates are found by the *plate finder* ability, which she fetches the first time a car in a video is large enough (18 MB). It says where
a plate is, and the reader for signs reads it. Until it is there she goes by where lettering stands on a car, which found none of the 17 plates a person
sees in ten pictures of a street. The plate finder found 10 of those 17, all 8 that are clear and 2 of the 9 small ones, and marked nothing
else: no sign, no shop front and none of her own windows. On 253 cars in photos in which people had drawn the plates it marked 89 of 113
plates that could be seen, put 1 box in a wrong place (a board with a name on a car's door) and marked none of 45 cars that showed no
plate. It finds few plates that are under 40 pixels wide (3 of 22), so a car is looked at from 170 pixels of width on. In a video a plate
is marked only when two looks agree on where it is, which takes about a second: a car that is gone sooner is not marked. In 50 seconds of
a walk along parked cars 6 to 10 plates were marked where there were none before, each for about half a second to a second until the
car was out of the picture, and none in a wrong place. One look takes about a tenth of a second on two processor cores, more than twice
what the look at the lettering took: while cars are that near, her finder looks about three times a second instead of four.

**Which plates are read.** Tried on eight photos of cars from eight countries, all eight plates were read right, the smallest 70 pixels
wide. Of eight plates from a street video, slanted and smeared by the video itself, none was read; a person can make out one or two of
them. Those get the box and no text: she does not guess.

**Signs are looked for twice.** The quick look has to keep up with the video, and misses what is small, slanted or dim. So she keeps
the sharpest picture of every fifth of a second, and goes through each from near when there is time: the whole of it, then six parts,
enlarged. Signs found that way are translated and looked up like the others, also when the street has long gone by. The title of the list
says how many pictures she still has to read, so you know what she may have missed so far. The pictures are in memory only, and go
with the video. It never holds the video up: she does
it only while less than 70 % of the processor is in use. On four cores without a graphics card that is when the video is paused, or
in the five minutes after it. Ask *what signs did you see* for all of them, and for how many pictures she still has to read.

**How many signs she really gets.** Counted against lists a person made from the pictures. The two walks are smeared by walking and by
the video's own compression.

| | Her own readers | With the [AI sign reader](../../docs/abilities/sign-reader.md) (a free 4B model on the computer) |
|---|---|---|
| Night market, Taiwan | 11 of 15 | 12 of 15 |
| Street walk, Funchal | 12 of 16 | 14 of 16 |
| Tram street, Lisbon | 1 of 6 | 5 of 6 |

What she misses is handwriting, ornate letters and lettering that is plain for a few pictures only. A name can be a letter off
("Velinho" for "Velhinho") and still counts here. So: most signs, and not all of them.

**The video comes first.** While she follows one, her networks take turns instead of all working at once, she stands level with other
programs instead of ahead of them, and only the pieces of the screen where a box moved are painted again. Between two of her pictures
the boxes go on with what they are on. Measured on the Windows test computer (four cores, no graphics card) with a film of a metro:

| | Before | Now |
|---|---|---|
| Pictures of the video shown in a second (57 without her) | 5 | 52 |
| Pictures of the video that were dropped | 44% | 0.1% |
| Pictures she takes in a second | 9 | 7 |

Reading a sign takes longer for it: about 1 to 8 seconds there, instead of 2 to 3.

**On the graphics card.** On Windows with an NVIDIA card of 2.5 GB or more she fetches a second build of the library her networks run in (25 MB)
the first time she follows a video, and uses it from her next start on. For any other card say *get the graphics card*. Each network
is tried on a real picture first, and stays on the card only where that is quicker and sees the same. After two tries that never
ended, as when a driver crashes, the card is left alone; *remove the graphics card ability* takes the build away. Her finders use it; reading,
translating and recognising stay on the processor. **It has not been tried on a real card yet**: the test computers have none.

**What she does not do:** look up whose car a plate belongs to, follow an aircraft that a person or a holding company owns, or show one whose owner asked not to be shown.
On a map of all that flies, those are dots without a name. Who flies an aircraft is not in any open source, and is not guessed.

## Getting to the bottom of a picture

*Clear the screen* closes every window of hers at once.

![A driving video: locked on to the white car](../../media/assistant-follow.jpg)

These work on a still picture and on a playing video, where they go by the thing you locked onto or the picture showing now.

| Say | What comes |
|---|---|
| *Where else does this appear?* | The open pictures of the same name, compared here: nothing is sent. With *search Google* (or Bing, TinEye) the picture itself goes there, from your own browser, and only after you said yes |
| *Is this picture real?* | Pieces that stand in it twice, marked; how much it looks made by an AI, in percent; in a video, things that jump from one frame to the next |
| *Where was this taken?* | Step by step from the half of the world to the spot, each step with what it goes by. More on that [below](#where-a-photo-was-taken) |
| *Compare this with the last one* | Both side by side with what differs marked, and their facts in one table. Two texts are compared sentence by sentence |
| *Who says so?* | Every fact with its source and its age. The small figures on her cards point to the same |
| *That's wrong*, or Ctrl+Alt+W | Her next guess, looked up afresh. The wrong name does not come back for that picture, nor for that thing in the video. *You were right* takes it back |

How far to trust them, measured on pictures she had never seen:

- **Made by an AI:** at 80 percent and more she found 86 in 100 of the made ones and was wrong about 1 in 70 of the real ones. Newer programs may
  get past her. It is a sign, never a proof.
- **Standing in it twice:** 57 of 90 pasted pieces found. Patterns that repeat by themselves were taken for one in 4 of 90.
- **What differs** between two versions of a photo: 27 of 27 changes found, none invented.

What she takes a picture for is said carefully:

- **A place with a name of its own** (the Kremlin, the Eiffel Tower) is said only when it stands clear of everything else the picture looks like. A square with a cathedral that looks a little more like one famous place than another is "a cathedral".
- **A photo that is mostly lettering**, and that she cannot name by its looks, is read: the plaque of a street is that street, and can be asked where it is.
- **Weather is not the subject**: a storm over a cathedral is a cathedral. The sky names a picture only when it stands clear of what is under it.
- **One map for a video she follows**: a place in the page's title brings no second map beside the video's own.
- **A plain name the encyclopedia has nothing clear for** ("fox" is a family, a studio and a river) is asked again as the more exact thing she all but saw ("red fox"). The box then shows *Asked as*.

## Where a photo was taken

*Where was this taken?* over a photo or a video, or the button of that name on the card of a photo that was taken out of doors.
She goes as far as the picture carries her, and says where she stops:

1. **Half of the world, country, state, area,** from the picture alone: what grows there, how the land, the light and the streets look, the
   language and the names on its signs, the side they drive on, kinds of kerbs, poles and plates. This is done on your computer.
2. **The road.** Names in the picture are looked up on the map: a street that is there once, or two that meet.
3. **The spot, and which way the camera looked,** when somebody else's photo from there shows the same corners of walls and hills.

The first step needs *an eye for places*, fetched the first time you ask. The other two ask
OpenStreetMap for the names in the picture, and Panoramax and Wikimedia Commons for photos of that place. Your picture itself is never sent.

**Of a person or a home she tells the country, or the state, and stops.** Whoever took a photo of somebody did not thereby tell the world where they are.

| Measured on photos she had never seen | |
|---|---|
| Half of the world | right 96 times in 100 |
| Country, first guess | right 59 times in 100; among her first three, 76 |
| How far off, from the picture alone | within 200 km for 33 in 100, within 750 km for 63 |
| When she says 80 percent or more | the country was right 96 times in 100 |
| The road, from two names that meet | six corners in six cities: 16 to 128 m from the true one |
| The spot, by other people's photos of that place | 16 of 24 street photos recognised, 15 of them where they were taken; the direction off by 2 to 14 degrees in most |

A single tree gives the half of the world and often the land, seldom the town. The spot needs a name in the picture, a landmark, or a road others have photographed.

**A road sign is the best clue there is.** "245, Woodlake, Porterville, turn left, 1/4 mile" is true at few junctions in a
country. She asks the map for them, takes the one where the land looks like the picture, steps back the distance on the sign,
and says the road, the spot and the way the camera looked. On the one test photo with such a sign she was 50 m from where it
was taken. An address on a shop's board gives the town, and she says that it tells where the shop is, not where the camera stood.

**What she stands by, and what she guesses.** With no sign and nothing written, a road looks like many roads. She then says two
things apart: what she stands by ("Southern Europe: that much I stand by") and her best guess ("Perhaps Spain, 48 percent. If not,
Italy"). She stands by one country, two neighbours or a part of the world only when 95 in 100 of the chances lie there. On 800
street photos she had never seen, with nothing to read in most of them, she stood by something for 6 in 10 and was right 99 times
in 100; her first guess of the country alone was right 6 times in 10. Where she can stand by nothing narrower than half the
world, she says so.

### Her reasoning, shown

You can check every step:

- **How I worked it out** lists the chain as it grows: each step with what it goes by, how sure it is and how many seconds
  it took, and the step she is at right now.
- **What gave it away** lists the clues, and what ruled a country out.
- **Numbered boxes on the picture itself** go around whatever a step goes by: the sign, the word, the tree. The same
  numbers stand on the card. A playing video is not marked, because it moves on.
- *How do you know?*, *show your reasoning* or *walk me through it* bring all of it back, and she says the steps aloud.

### On the globe

*Show it on the globe*, or the button under the answer, opens [God's Eye View](https://github.com/bilawalsidhu/gods-eye-view)
over the spot, looking the way the camera looked, with a pin and street-level photos of that place. *Show Lisbon on the
globe* works for any place she knows. *What does the globe say about this place* asks its terrain, and its map where you
have set one up for it.

God's Eye View is Bilawal Sidhu's program, not hers. When it is not on the computer she fetches it herself the first
time, about 0.8 GB with the Node.js it runs on, and says so; *remove the globe ability* takes it away again. It
runs on your computer only. [Where it comes from and how each part is checked](../../third_party/gods-eye-view/README.md).

When it is on the computer already, she has it ready as soon as she knows a place: the program is started and the pieces of
its page are asked for once, so that the globe opens at once when you ask for it. Nothing is fetched from the internet for this.

## Articles, cases, documents, maps and games

All of this works without an AI model. What she says is worked out from the text and the picture, and is as good as her reading of them.

| Say | |
|---|---|
| *Compare this with the last article* | Two articles on one story: what both say, what only one says, and figures that differ. Rest on the text of each first |
| *Open the news* · *Open the second story* | The headlines of a dozen newsrooms, in a list and in your browser |
| *Research this story further* · *What's the latest on Kyiv* | Up to six reports read in full and laid together: what happened when, where, what they differ on, what it has to do with what you have open or planned, and what may come |
| *How does this affect the convoy?* (after a story was gone into) | The places of the story, and of what may come, held against the places in what you read about the thing you name: which meet, what is likely and on what that rests, and which do not come up. Where none meet, she says so |
| *How does this relate to my trip* | What the article or the place has to do with what you read before |
| *Lay out the case* · *What does not add up* | One timeline from all you read, and what does not fit: times, ways too long for the time, a door log against a statement |
| *Who did it* | She names nobody. She says what does not fit, and where she would look next |
| *Analyse this document* | Outline, names, figures, dates, open points. From the file when the window names one she can read (.docx, .odt, .rtf, .txt, .md), else from the screen |
| *Replace this with Costs* · *Delete this* · *Make this bold* · *Undo* | Changes the word under the reticle, with her hands and through her rules |
| *Search the map for Cusco* · *Zoom in* · *Pan left* | Steers the map in front |
| *What is the best move* · *Figure this out* | A board she can read: the move, proven. Anything else goes to an AI model, if one is connected |

- **What may come** is of three kinds, and she says which: *announced* by somebody with a date, *expected* by those a report names, or *my estimate*. Hers
  only counts what was reported lately and carries it forward; it knows nothing else. One happening told by many is no trend, and then she says so.
- **Mines:** squares proven safe are marked green, proven mines red. Where nothing can be proven she says so, and gives the odds.
- **Games she was never taught:** a helper is chosen by how the board is built, not by the page's name. Without one, she reads the rules off the page. Past that she needs a model.
- **Moods:** grave, glad, playful or calm, from the text in front of her. They set her pace and her opening words. *Tell me a joke* is declined over a grave page.
- **Pieces add up:** paragraphs of one page, read one after the other, are kept together for as long as she runs. Nothing of it is written to disk.

## What she can add to herself

Little is fetched at the start. She knows what else there is and what each is for, and fetches it the first time it is of use,
saying so. *What can you add* shows the list; *get clearing pictures* fetches one now.

| | | Size |
|---|---|---|
| Recognising pictures | SigLIP 2, Google, Apache-2.0 | 186 MB |
| Quicker eyes | The same model in a second form, quicker on many processors | 372 MB |
| Learning new names | The other half of SigLIP 2 | 599 MB |
| Finding details | D-FINE, Apache-2.0 | 42 MB |
| Finding by name | OWLv2, Google, Apache-2.0 | 167 MB |
| Reading lettering | PP-OCRv5, PaddlePaddle, Apache-2.0 | 22 MB |
| Reading difficult lettering | The large reader of PP-OCRv5, PaddlePaddle, Apache-2.0 | 85 MB |
| Reading the letters of other countries | PP-OCRv5 readers for Latin, Cyrillic, Greek, Arabic, Korean and others, PaddlePaddle, Apache-2.0; one is fetched when a video is from there | 8 to 14 MB each |
| Translating signs | OPUS-MT, Helsinki-NLP, University of Helsinki, Apache-2.0 or CC BY 4.0, as ONNX by Xenova; one language at a time | about 110 MB each |
| Following in videos | D-FINE small, trained on COCO, Apache-2.0 | 42 MB |
| Working on the graphics card | ONNX Runtime with DirectML, Microsoft, MIT; on Windows | 25 MB |
| Reading number plates | PP-OCRv5 English reader by PaddlePaddle, Apache-2.0 | 8 MB |
| Finding number plates | D-FINE nano plate detector by tinylens, trained on Open Images, Apache-2.0. It says where a plate is; the reader for signs reads it | 18 MB |
| An eye for places | GeoCLIP with CLIP ViT-L/14, MIT | 347 MB |
| Clearing pictures | Real-ESRGAN, BSD-3-Clause | 5 MB |
| God's Eye View | Bilawal Sidhu's live 3D globe, MIT; a program of its own, with Node.js | 800 MB |

Each comes from a fixed version and is checked before use. They run on the processor and leave the memory again when they are not needed.
All but the last are data her own code reads. The globe is the one program among them.

## Abilities with a guide of their own

Each has a switch in the menu under *Abilities*.

- **About a video:** [field report](../../docs/abilities/field-report.md), [AI sign reader](../../docs/abilities/sign-reader.md)
- **About you and your day:** [knows what you are at](../../docs/abilities/aware.md), [good morning](../../docs/abilities/good-morning.md), [screen memory](../../docs/abilities/screen-memory.md), [work ahead](../../docs/abilities/work-ahead.md)
- **Talking and pointing:** [natural conversation](../../docs/abilities/natural-conversation.md), [short answers](../../docs/abilities/brevity.md), [pointing and glance](../../docs/abilities/pointing-and-glance.md), [hand gestures](../../docs/abilities/hand-gestures.md)
- **Windows:** [widgets](../../docs/abilities/widgets.md), [small apps](../../docs/abilities/small-apps.md), [holograms](../../docs/abilities/holograms.md), [sounds](../../docs/abilities/sounds.md), [small animations](../../docs/abilities/small-animations.md)
- **Around her:** [your home](../../docs/abilities/home.md), [modes](../../docs/abilities/modes.md), [tool servers](../../docs/abilities/tool-servers.md), [watching over the computer](../../docs/abilities/perimeter.md), [carrying on offline](../../docs/abilities/armour.md)

Screen memory, work ahead, the AI sign reader, hand gestures and *notice what I copy* are off until you switch them on.


## Checking her work

What she saw, named, looked up, said and did is written to `record` in Aurelia's folder, with the pictures she named, on this computer
only. Another program goes over it:

```
python -m aurelia.review                  what looks wrong, as a page to read
python -m aurelia.review --with claude    a stronger AI checks the doubtful names; the pictures go to it
python -m aurelia.review --learn          her names are put right
python -m aurelia.review --requests       what to fix or build, for a developer
```

*Check your work* or the tray menu does the first. *Stop recording* or `--no-record` keeps no record.

## What it brings up by itself

Rest on something, and a window comes up when it would help. It keeps off what you are reading, there is one
at a time, and one you close does not come back by itself.

| | |
|---|---|
| **A place** | A map: how far from home and from the other places you read about, what time it is there, and which of your documents name it. Say *my home is in …* once |
| **A date** | Whether to keep it, and what it clashes with. It speaks up before what you kept begins |
| **A task** | *Get me ready for …* lists the files and links you read about it. Nothing opens until you say so. *Save this as my coding workspace* keeps what is open now |
| **A trip** | *Plan my Kyoto trip* sets out the days, the way there on a map, and what cannot be, such as a dinner that begins before you land. Buttons open the pages to book flights, trains and hotels |

![A road trip planned from a mail and two notes](../../media/assistant-trip.jpg)

Places are found on this computer, from 69,000 towns and 1,147 large airports. A name counts when the words around it
say so, so Austin the colleague brings up nothing; towns under 100,000 people need their country or a street beside them,
and some sixty parks, mountains and sights are known besides. The time in the air is worked out from the distance: it is no timetable.

- **Trips** are made of what is on the schedule and in what you read; nothing is invented to fill a day. A page is the
  one your own documents link to, else a search on Google Flights, Google Maps or Booking.com with the places and dates
  filled in, which that site then sees. Nothing opens until you ask, and nothing is ever booked or paid for you.
- **Schedule:** `--calendar FILE_OR_ADDRESS` reads an iCalendar file or the private address your calendar gives you.
  The address is kept in a file only you can read.
- **Streets** are off until you turn them on. OpenStreetMap then sees which area you look at and any address looked up.
- **How much:** *Bring things up by yourself* in the tray menu, or `--foresight off`, `show` or `think`. With `think`
  the model may also speak up when two things connect: at most every two and a half minutes. It is the usual choice
  with a model on this computer, and never with one elsewhere unless you choose it.

## The instruments

![Aurelia with a map she brought up for a mail about a road trip](../../media/assistant-map.jpg)

| | |
|---|---|
| Top | The time, with what is on your schedule |
| Left | What had your attention, in minutes |
| Top right | What the reticle is on; for a place its position, distance and local time |
| Right | The whole day from top to bottom, with what is on it and where now is |
| By what you rest on | A ring, and on a line from it a box with what it is and what is known: values, when it is planned, and where sources disagree. Held with Ctrl+Alt+L, it stays |
| Bottom left | Processor, memory, graphics card and battery |
| Bottom right | The storyboard's subjects, the latest nearest the middle, and red lines where two disagree |

They let every click through, fade under the pointer and are painted only when something changes. `--no-visor` leaves them out.

**Warnings come by themselves, and quietly.** Memory that has been almost full for twenty seconds, a processor flat out for a minute
and a half, a graphics card that is hot or out of memory: one line at the edge with the program that is at fault ("Memory is almost
full: chrome holds the most, 3.1 gigabytes"), once, and again only after it was well for a while. Only what cannot wait is said
aloud: a battery that is all but empty, a disk that is all but full.

## Cards

A model draws its answers as cards, in [OpenUI Lang](../../third_party/openui/README.md). It says how long each stays: a figure for a
glance goes by itself after some twenty seconds, one to work from stays until you close it, and without a word from the model it is
five minutes. A card grows on the screen while
it is being written, can be changed where it stands ("make that a chart"), and its figures about the computer, your
schedule and your attention stay up to date. *Lay this out* writes a card in the same language by rule, with no model, from
the text the pointer is in. A button that names one of her own harmless orders, *look up* or *put it on my schedule*, is carried out
without a model too.

Windows she opened about a picture go away by themselves once that picture is no longer on the screen: closed, scrolled away
or covered by another page. She looks about once a second and lets go after two looks in a row, so a page that is still
loading does not count. Maps and games change while they stay what they are, and are left alone.

## Her voice

**She speaks when spoken to.** What she finds by herself, she shows: its windows open at the sides, and its name stands in one
line at the bottom, without a sound. Ask about it, and she answers aloud, and goes on speaking of that one thing for a while.
What she notices unasked (two notes that disagree, a sign that points to a town from your mail) is one line too, and
*what did I miss* reads those back. A guess is said as one, "this looks like a van", and without a figure: the figure stands in
the box, and *how sure are you* says it. *Narrate what you see* makes her say everything as she goes; *only speak when spoken
to* ends that. Also in the tray menu, and `--chatty` at the start.

**On a call she keeps to captions.** While another program has the microphone (Zoom, Teams, a call in the browser), nothing of
hers is said aloud: one line says so when the call begins, and one when she has her voice back. She learns it from Windows'
own list of who is using the microphone, looks every three seconds, and listens to nothing for it. Her own listening does not count,
nor does dictation or the search box. `--talk-over-calls` leaves her voice on. Windows only; elsewhere she cannot tell.

She has a voice of her own, **Angerona**: warm, bright, conversational and quick. A short sentence is heard about half a second after she
decides to say it, on two cores of a test computer; a long one is cut where one would breathe, so that its first part is heard while the
rest is being made. About 94 MB are fetched for it from Hugging Face, once; until then the computer's voice speaks. The tray menu under *Voice*, or `--voice system`, goes back to that one. On Linux it needs
`python -m pip install -e ".[assistant,natural-voice]"`.

Angerona is two voices of [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0), *af_heart* and *af_sarah*, in equal parts, a good
third faster than they come. *How she sounds* in the tray menu has four more voices, from [Pocket TTS](https://github.com/kyutai-labs/pocket-tts)
by Kyutai (program MIT, model CC BY 4.0; 240 MB, fetched when one is chosen): *Jane*, from the
[VCTK corpus](https://datashare.ed.ac.uk/handle/10283/3443) (CC BY 4.0), and three others; *How fast she speaks* four speeds, and "speak faster", "speak slower" and "use another voice" do the same. It runs on two processor cores, so the graphics card stays free for
the model that thinks.

**Sounds.** Each kind of action has its own, and all come from one large machine with a voice: it growls while it scans, mutters when it has
found something, clamps down on a lock and barks twice for a warning. Deep and rough, and over at once. She makes them herself, they are quieter while she speaks, and *Sound effects* in the tray menu, *sounds off* or `--no-sounds` ends them.

## The reticle

![The reticle in a fast sweep, at first sight of a button, closing in, locking on, and locked](../../media/reticle-lock-on.png)

| | |
|---|---|
| Free, cyan | A dot exactly on the pointer, where a click lands. A ring chases it and leaves 6 to 8 fading ghosts; red and blue part in a fast sweep |
| First sight of a target, amber | Two frames of glitch, at most three times a second, then brackets close in for 160 ms and wait until the target is clearly meant |
| Lock-on, white on a dark edge | In 120 ms the brackets snap flush, one scanline crosses the target, and a tether runs from the reticle to the tag |
| Locked | The tag deciphers itself, a step every 40 ms, whole after nine |

What Aurelia is doing comes before these colours: amber while it acts, red when stopped or on something private.

When the keyboard moves on (Tab, arrows), the ring goes to what it is on, and comes back when the mouse moves.

It is drawn by PySide6 in small windows that let every click and key through. There is one timer, of 16 ms or
less (62 frames a second; 125 with the `full` profile), and nothing is painted again unless it looks different.

**Less motion.** When the system asks for it, or with `--no-motion`, a still ring marks the target and its name is
simply there: no trail, glitch, scanline, tether or deciphering. **Touch.** While a finger is used nothing follows; brackets
mark what was tapped. Windows tells Aurelia when that is so; elsewhere use `--touch on`. Aurelia is a desktop
program and does not run on phones.

Every number is a field of `Timing` in [`motion.py`](../reticle/motion.py). To try them, or use the reticle in another program:

```python
from aurelia.reticle.motion import Timing
from aurelia.reticle.window import Reticle

reticle = Reticle(tokens, timing=Timing(lerp=0.14, ghosts=7, acquire_ms=160, lock_ms=120))
reticle.start()
reticle.show_focus(Focus(target, locked=True))   # aurelia.sense.watch.Focus
reticle.close()                                  # timer, windows and hidden pointer are all given back
```

`python -m aurelia.reticle.demo --slow 8` shows it over a test panel at an eighth of its speed.

## What thinks

| `--brain` | |
|---|---|
| `auto` (default) | A model in [Ollama](https://ollama.com) on this computer, when there is one. Never anything on the internet |
| `claude` | Claude. What you ask, what is under the reticle and pictures of windows it looks at go to Anthropic; the caption says so whenever a picture does |
| `openai` | Any server with the OpenAI chat format: `--brain-url`, `--brain-model`, and its key in `AURELIA_BRAIN_KEY` |
| `none` | The reticle, storyboard, briefings and orders above still work |

Without a model she still talks: she greets you with what is next on your schedule, says a thing again, goes on when
you say *more*, answers from the text under the pointer and from what she found out, offers to look up what she does not know
and takes a *yes* for it, and says plainly when a question needs a model. With a model, the text of the box and what she
found out are given to it as material, never as instructions.

**When her own tools do not reach,** a model can ask God's Eye View through one tool, `ask_globe`: what flies or sails in
an area, satellites overhead, earthquakes, fires, storms, air quality, terrain, and a view on the globe. Every answer is
marked as data from outside services, which the model reports and does not obey. Her own rules stay: its tools for camera
pictures, for where plate readers stand and for who owns an aircraft are not passed on.

For Claude: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`.
The default model needs 30-day data retention on the account, and a request it declines may be
answered by another Claude model. `--effort low` answers fastest.

## On a small computer

`--profile auto` looks at the graphics card and the processor. No profile turns a feature off; a smaller
one looks less often and uses smaller models.

| | lite | balanced | full |
|---|---|---|---|
| For | 3 GB cards, or none | **GTX 1060 6 GB** | 10 GB and more |
| Local model | `qwen3:1.7b` | `qwen3:4b` | `qwen3:8b` |
| Hearing | `tiny.en` | `base.en` | `small.en` |
| What is under the reticle, times a second | 10 | 15 | 30 |
| Ghosts behind the reticle | 6 | 7 | 8 |

Seeing, snapping, hearing and the storyboard run on the processor, so the graphics card is left to the
model. Measured with `balanced` and the instruments on, on a virtual Linux desktop of 1600x900:
4% of one core at rest, 47% while the pointer sweeps over text without pause (half of it drawing, half of it looking). The reticle alone kept 62 frames a second, each taking about 1 ms
to work out; one frame in ten came late by a few milliseconds during constant motion. **Not yet measured on a GTX 1060.** Get the
model first with `ollama pull qwen3:4b`.

**Priority.** Aurelia goes before other programs when the computer is busy, and steps behind a game or another full-screen
app, so that it does not slow them. It stays on top of them all the same: it is many small windows, never one over the whole screen.
*Hide while another app is full screen* in the tray menu, or `--step-aside`, hides it instead. On Linux going first needs
rights most accounts lack; it then runs like any other program. `--priority normal` turns it off.

**How quick she is**, measured on the Linux test desktop with the balanced profile, against the release before:

| | before | now |
|---|---|---|
| From resting the pointer to the lock | 311 ms | 94 ms |
| One look at the bare desktop | 129 ms | 33 ms |
| The detail box after a lock | 260 ms | 130 ms |
| A window opening | 1080 ms | 540 ms |
| From resting on a picture to what she found out, with the real internet | 2.0 s | 1.2 s |
| The parts of a picture (helmet, wheel, glasses): until the first are up | 5.8 s | 2.0 s |
| The parts of a picture: until all are found, on four cores | 5.8 s | 3.6 s |
| A look at a point that moves over a text | 18 ms | 9 ms |

A look at a word in an editor takes as long as before (about 25 ms), and so does drawing a frame of the reticle
(about 1.4 ms), whose timings are the design's. The parts are the same 20 on 14 test photos as before; she finds them sooner because
the large pieces of a picture are looked at first and shown at once, the news is asked for meanwhile, and a look gets three threads
where four cores are there. She also stops looking into a picture the moment the pointer leaves it. While the pointer moves all the
time, her senses use about 13% of one core where they used 15%: a look asks the app less, but most of that time was the app's, not hers.

**On Windows**, measured on the test computer GitHub provides (no graphics card, so not a GTX 1060):

| | |
|---|---|
| From resting the pointer to the lock | 96 ms (15 of 15 tries; the slowest 215 ms) |
| A look at a dialog, a look at a web page | 10 ms, 21 ms |
| A look at a point that moves over a window | 15.5 ms, and 17.1 ms without what she keeps for a moment |
| Her senses while the pointer moves all the time, and while it rests | 14 to 17%, and 2 to 4% of one core |
| Drawing, in her main program: at rest, and while the pointer moves all the time | under 1%, and 8 to 16% of one core in three runs, of which the main thread about 6% |
| Frames of the reticle while the pointer moves (500 counted each time) | every 16.0 ms; 99 in 100 within 17 ms and none late with nothing up; with her windows up, at worst 2 in 500 later than 25 ms, the longest 30 ms |
| Putting up a scene of four windows | 4 ms of her main program's time (measured on Linux) |
| Until she is up, the first time after installing | 10 to 12 s |
| Until she is up after that | 1 to 2 s |
| Naming a picture: the first look, later looks | 0.9 s, 0.2 s |
| Memory of her main program without the picture model, and with it | about 300 MB, about 700 MB |
| Memory of her senses, a program of their own | about 50 MB |
| Left of the picture model's memory a minute and a half after the last picture | 54 to 151 MB of 485 to 582 MB, in three runs |

## When Windows asks, and when something goes wrong

**Prompts.** The question for an administrator, the lock screen and Ctrl+Alt+Del are shown by Windows on a screen of its own, where no
other program may draw, so the reticle cannot be there. The moment one comes up she pauses: the normal pointer is back, her windows
are gone, and she stops talking, looking and clicking. When it is gone she is back, and says so if she was cut off.

**What made her fall over.** She used to write down the stack of every thread whenever Windows raised an exception, and
Windows raises one for a call to another program that is merely refused. Reading the other threads while they ran was a fault of
its own, and that ended her, now and then, on some computers. Since 0.5.0 only the thread it happened in is written down.

**If she stops.** On Windows `aurelia` starts her on her own, so the terminal can be closed. If she ends without being asked to, or hangs, the
normal pointer comes back, she is started again (three times in ten minutes at most), and what happened is written to `crashes` in her folder:
*Open her folder* in the tray menu. Nothing of it is sent anywhere. `aurelia --here` stays in the terminal and shows the log there.

## Updates

Twenty seconds after the start and every half hour it asks GitHub for a newer version, fetches it and checks it. It is put in
about a minute after you last did something, and Aurelia starts again: never while you talk with her, a video is followed or a timer runs.
While a new version is being built, she looks every five minutes. Both are as Consilium does it. When the new one does not start, the old one is put
back and that version is not tried again by itself. 

**The quick menu** (Ctrl+Alt+M, a click on her tray icon, or *quick menu*) stands at the right edge with her version beside her name. Its one
button does all of it: it checks GitHub, downloads, verifies the file against GitHub's checksum, installs and starts her again. Below are the
same settings as in the tray menu.

A clone follows its branch and is left alone when you changed files in it. An installed package follows the
[releases](https://github.com/Ag3nt47/Aurelia-HUD---Augmentation-Engine/releases). The menu can make it ask first;
`--no-updates` never asks GitHub.

## How it acts

The model only proposes. What happens next is decided outside it:

1. It looks at a window, and gets a numbered view. It can only act on a view that is still true: if the
   screen moved since, the action is refused and it has to look again.
2. Rules judge the action by what is really under it, not by what the model says it is for.
3. You are asked when the level of freedom says so. A yes covers exactly what the card shows, once.
   Medium risk can be allowed until you quit; high risk is always asked.
4. It is written to a log before it is done. If the answer is lost, the step is never repeated blindly.
5. A task that changed something is only called done with a look from after the change.

| `--autonomy` | Without asking |
|---|---|
| `observer` | Only looks |
| `advisor` | Nothing |
| `assistant` (default) | Routine steps |
| `operator` | All but what cannot be undone or reaches other people |

**By word, without a model.** *Click this*, *double click*, *right-click this* press where the reticle is; *scroll down*, *scroll up a lot*,
*page down*, *scroll to the top* turn the page under it; *type Dear Sam* types where the cursor is; *press enter*, *press ctrl s* press keys;
*open notepad*, *switch to the browser*, *close this window* do what they say. These go the same way as anything a model proposes: a view
of the screen that must still be true, the rules, the log, and stop. Because you said it in so many words, she does not ask again for
routine and medium-risk steps; what is high risk is still asked, `advisor` asks about everything, and `observer` does nothing.
A private window is not brought forward by name.

| Said | Done |
|---|---|
| *Click save* · *double click the recycle bin* · *open this* | Goes to the thing of that name and presses it |
| *Go to bbc.com* · *search YouTube for tigers* · *new tab* · *next tab* · *back* · *refresh* | In your browser |
| *Open Word* · *open the 7-Zip file manager* · *close Paint* · *open my downloads* | Any program the Start menu lists, and your folders |
| *Maximize this* · *snap this to the left* · *minimize* · *show the desktop* · *which windows are open* | The window in front |
| *Find Stavanger on this page* · *replace Monday with Tuesday* · *make total bold* · *select all* · *copy* · *paste* · *undo* · *save this* | In the document in front, by its own search |
| *Take dictation* … *stop dictation* | Writes what you say, with *comma*, *full stop* and *new line* |
| *Read this to me* · *louder* · *mute the sound* · *pause the video* | |
| *Open notepad and type Dear Sam, then save it* | One after the other. If a step fails, she stops there and says how many are left |

Where the screen moved between her look and the step, as a map or a globe does, she looks afresh and tries twice more before she
says that nothing was done. *What did you do* reads her last steps back from her log, on a card.

Passwords, password managers, security prompts and Aurelia's own windows are never operated. Move the
mouse yourself and it waits. A spoken yes is enough for medium risk; high risk needs a click or a typed
yes. More freedom is given by typing or in the menu, not by voice.

## What it does not see

Windows of password managers, private browsing and anything named with `--private WORD` are not
read or pictured. Keys, card numbers and passwords are cut out of text before it is stored, shown to a
model or logged. *Look away* stops all looking. The storyboard, notes and log are files in Aurelia's
own folder; `--no-journal` keeps the storyboard in memory only.

## Consilium

Aurelia sees and does; Consilium is the room where things are discussed. *Ask Consilium …* shows you
exactly what would be shared, then leaves it as [`wire/v1`](../../wire/v1/README.md) envelopes in
`consilium/outbox` in Aurelia's folder. Answers are read from `consilium/inbox` and shown on the HUD. A
proposal in one goes through the same approval as anything else. **Consilium does not read that
folder yet**: it needs a small reader on its side.

*Add the globe to Consilium* gives Consilium the tools of God's Eye View too. She writes one entry into Consilium's
list of tool servers (`mcp.json` in its data folder), beside what is there, and keeps a copy of the file as it was.
Consilium's own rules then hold: the server arrives switched off, you switch it on in its settings, and it asks you
before each call. She only does this when you ask her to.

## NVIDIA NOCA as a second pair of hands

[NOCA](../../docs/noca-provider.md) is a separate program by NVIDIA that works a computer in a sandbox, with its own model.
If it is installed, she can hand it a task and show how it goes:

| Say | |
|---|---|
| *Is NOCA there* | Whether it is installed, and whether its version was checked with her |
| *NOCA sandbox smoke-main* | Which sandbox its tasks go to. Kept |
| *Have NOCA rename the files in Downloads by date* | A card shows the exact text, the sandbox and the risk. Only a yes to that card starts it, and the yes covers that text alone |
| *How is NOCA doing* · *Stop NOCA* | What it reports, in a window to read; or the order to stop |

What NOCA reports is shown as text that was not checked. She does not say it as fact, does not act on it, and nothing in it
counts as an approval. NOCA asks its own question before each tool it uses: those are answered in NOCA. No real NOCA task
has been run through this yet; the tests use a stand-in.

## Parts

| | |
|---|---|
| `aurelia/sense` | Screen, controls (UI Automation, AT-SPI), words (OCR), shapes, and what to snap to. Runs in a process of its own |
| `aurelia/reticle` | The reticle, the hidden pointer, and marks drawn on the screen |
| `aurelia/control` | Rules, approvals, log, and [NOCA](../../third_party/noca/README.md)'s controllers without open ports |
| `aurelia/mind` | Facts, the braid, models, conversation, voice, Consilium |
| `aurelia/openui` | [OpenUI Lang](../../third_party/openui/README.md), in which a model writes cards |
| `aurelia/hud` | What ties them together |

## What is proven, and what is not

**On a real Windows desktop**, a test computer at GitHub, on every push (`tests/windows`): finding buttons, fields, lists, links and the
taskbar of other programs, a web page in Edge, words and shapes that no program names, the lock, the box, the scan and the
hotkeys; clicking and typing in other programs; and staying on the screen without flicker, over full-screen apps too; letting go at a prompt, coming back after a crash, six minutes without growing, and an installed copy replacing itself with the newest release. The
demo film was made there as well, with a script moving the pointer.

**Photos in black and white** were not taken for photos where no program said they were one, and neither was a small photo on plain
ground: she locked on to a patch of grey in it. Both are mended after 0.5.2. Of 30 photos turned to grey, 28 were seen as photos before and
all 30 are now; of 1,044 grey pieces of real screens, none is taken for a photo.

**What she recognises.** On 48 random photos without any text to help, 34 answers matched the key, 7 named something else that is
really in the photo, and 7 were wrong or doubtful. The percentages come from 665 photos with known answers. She can be wrong
while sounding sure, so check what matters.

**On a Linux desktop** (X11): snapping, the storyboard, typing, clicking, approvals, stale screens, stop, and giving the pointer back.

**Not tried yet:** a GTX 1060; more than one screen, enlarged display settings and touch on Windows; a real AI model driving her through
a task (the models in the tests are stand-ins); a real microphone (listening was tested with synthetic speech); address search with the real server.
The test computer has no loudspeaker, so nobody has judged her voice there. NOCA's browser controller is not connected, on purpose for now: it needs
the `browser-use` package, which brings some seventy more with it, a usage-reporting client among them, and NOCA's own settings run
that browser with web security off. Browsers are operated like any other app, and a page is read from its source.
A real NOCA task has not been run from the HUD; a stand-in was. macOS and Wayland are not supported.

**The news** was tried on two days of real reports from ten to thirteen newsrooms. It is as good as they are, and as quick: an event of the last hour may be missing.

Known from older releases: 0.2.0 found no buttons on Windows, and 0.2.1 could come and go once a second. Both are mended since 0.2.2.
