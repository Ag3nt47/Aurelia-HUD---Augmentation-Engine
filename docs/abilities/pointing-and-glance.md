# Pointing with words, and a glance when you ask

## Pointing with words

Say which one you mean, the way you would to a person beside you. She marks it.

- "Where is the third function down?", "where is the last row", "show me the chart on my right monitor", "find the red button"
- "Click the second link", "right-click the last row", "double-click the first icon on the left"
- "Read me the third paragraph", "copy the line above", "what does the second function do?"
- "Click the button next to Save". After she has marked something: "the button next to it", "two lines down", "click it", "read it", "copy it".
- The other way round, "Where is this on the screen?" tells you: "the third line down, at the top left".

She knows lines, paragraphs, rows, columns, functions, classes, headings, links, buttons, check boxes, fields, tabs, icons, items, pictures and charts; first to twelfth and last; from the top, the bottom, a side or from the reticle; next to, above, below, left or right of; a side of the window; a screen; a colour.

What she looks through is the window under the reticle, or the screen you name. If something fits only by a guess, it is marked in the warning colour and she asks before she clicks. A click goes through the same approval as everything she does, and if the thing has moved she clicks nothing. A name alone ("click the save button") is found by name, as before.

With a model, it can point the same way (`point_to`). That only marks.

## A glance

"What am I missing here?", "Take a look", "Explain this".

- **With a model that sees**, it gets one picture: all your screens small, and below that the part around the reticle sharp. If the model is not on your computer, the caption says that a picture of your screens went to it.
- **With a model that does not see**, it gets the text that can be read in the window you are at.
- **Where nothing can read a picture** (neither Windows' own text reader nor Tesseract is there), no picture is made for any model, because nobody could tell whether a password stands in it. The model gets the text the apps tell of, and is told why.
- **Without a model**, she goes through what can be read and tells you by rule: an error, a field that has to be filled in and is empty, a greyed-out Send button, something not saved, a request in a text, two notes that disagree. The first is spoken, the rest is on a card.

A glance happens only when you ask, or when a model you are talking with needs it to answer you. Private windows are painted out, and so is a password field. Then she reads all screens at their own size and paints out every line that holds a key, a card number or a password, in the small part as well as in the sharp one. If that fails or takes longer than about fifteen seconds, no picture is made. Where the desktop does not tell her which windows there are, she cannot know which are private, and then no picture is made. She does not glance while you asked her not to look.

## What it keeps

Nothing on disk. What she marked last stays in mind for a minute, so that "it" means something.

## Switching it off

"Turn off pointing words" and "turn off glances", or the menu under Abilities.

## What was not tried

- On Windows and with several real screens. Both are tested with made-up screens only.
- Functions are found by how their first line looks. Unusual styles are missed, and only what is on the screen counts, not the whole file.
- A chart without a name is recognised by its size and shape only, so she says it is a guess.
- "Switch to the next tab" presses Ctrl+Tab, as before. "Where is the next tab?" counts along the row from the open tab, if the app tells which one that is.
- A password is known by what stands beside it ("password:", "api key"), a key by its form. One that stands alone, or that the text reader misreads, is not recognised and stays in the picture.
- Reading the screens first takes time: with Tesseract half a second to several seconds, more on large and full screens. With Windows' own reader it was not measured.
- How well a real model uses the two-part picture.
