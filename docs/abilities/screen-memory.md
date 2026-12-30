# Screen memory

Aurelia can remember what was on your screen and find it again. **It is off until you switch it on**, and everything stays on your computer.

## Switching it on and off

- Type *turn on screen memory*, or tick **Abilities → Screen memory** in the menu. Said aloud it is not switched on, so that no voice in the room can do it.
- While it is on, a small mark **SCREEN MEMORY** stands at the lower left, also when the instruments are hidden.
- *Stop remembering* pauses it and keeps what is there. *Start remembering* goes on.
- *Turn off screen memory* ends it **and deletes everything it kept**. Said aloud, it stops at once and asks before it deletes; after a *no* it stays paused with what it has. Closing Aurelia deletes nothing.
- While it is off, words that another order or your model can answer are left to them.

## Asking

- *Pull up that terminal error I had on Tuesday.* *What was I reading about tides?* *What was I working on yesterday afternoon?* *When did I last see the lease?*
  A window shows what it was, when, and the line that matters. **Open it again** opens the page or file, by the same rules as everything Aurelia opens. **The next one** goes through what else fits. **Forget this** deletes it.
- Times she understands: today, this morning, yesterday afternoon, last night, on Tuesday, last week, over the weekend, two days ago, the last two hours, before lunch, at 3, between 9 and 11, on 3 December. She always looks back; a weekday is the last one there was. *Last week* is the calendar week before this one, *the last week* is the seven days up to now.
- *Compare the table in front of me with the PDF I had open this morning.* Rows with the same name are laid side by side, those that differ first. What was is on the left, what is now on the right. Columns are matched by their headings where both have them, and amounts in different currencies or units never count as the same.
- *What belongs to Falcon?* Files, sites, places and names that stood on the same windows, or around them in time. Rest on one, and lines lead to the windows it stood on.
- You can say it yourself: *Maria belongs to Falcon. Falcon is my project. Maria is my colleague.* A name counts as a person only when you said so; nobody is guessed. Only a short, plain statement is taken that way, at most five words for the name.

A model you talk to gets two tools, `recall_screen` and `what_belongs`. If that model runs on somebody's server, the pieces it asks for (four at most, a few hundred letters each) go there.

## What is kept, and what never is

- The text the senses have read anyway, with app, title, address and time: when you go on to another window, or after 15 seconds on one. No pictures. A window that still says much the same is not kept twice. Of a long page only what the app hands over is kept, mostly about 4,000 letters around the place you look at, and at most 12,000.
- If an app says nothing of what it shows, the words are read off the picture of its window: once for each stay, only while your hand rests, and at most every two minutes.
- Never: private windows (password managers, private browsing, banking, and your own list), a window in which the pointer was on a password field, anything while Aurelia does not look, ignores the screen, or a full-screen app is in front. Passwords, keys and card numbers in a text are struck out before it is written down. Addresses lose who is signed in, tokens and long keys.
- *Never remember this app*, *never remember this site* or *never remember example.com* adds to your own list and deletes what there was. The list outlives a switching off.
- 30 days and 60 megabytes at most; the oldest goes first. *Keep what I see for 7 days* changes the days. The size can be changed in `rules.json`, which is read when she starts.

It lies in the folder `seen` of Aurelia's own folder, as one SQLite file that only your user can read. It is not encrypted.

## Forgetting

*Forget the last hour*, *forget yesterday*, *forget this window*, *forget this app*, *forget everything* (said aloud, she asks once). If part of the time was not understood, she deletes nothing and asks. A window that was open during that time goes as a whole. It is taken out of the file and the index, not only marked as gone. A solid-state drive may still hold old blocks, which no program can prevent.

The storyboard and the flight record are other things and have their own switches. The storyboard keeps what you rested on, and the flight record notes the titles of what was looked at. What she tells you out of the screen memory by rule is not written into that record, but what a model tells you in its own words is.

## What is untested

- Tried in the real program on Linux, with an editor through accessibility and a terminal read off its picture. **Not yet tried on Windows**, nor with real browsers, PDF readers or spreadsheets.
- Finding by meaning goes by words, kinds of things and spelling. *Car* does not find *automobile*. No embedding model is used.
- Where one table has more than 100 rows that the other lacks, only names written alike are paired.
- A PDF or table is compared by the part that was read while it was open, not by the file on the disk.
