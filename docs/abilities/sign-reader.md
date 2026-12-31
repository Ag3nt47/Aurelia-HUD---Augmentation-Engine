# Let an AI read signs I cannot

Aurelia reads the signs in a video with her own readers, on your computer. Handwriting, ornate letters and lettering
smeared by a moving camera often defeat them. Switched on, this hands those signs, and only those, to an AI that sees.

It is **off** until you switch it on: type "turn on the AI sign reader", or use the menu. A voice in the room does not switch it on.

## Which AI

1. **One on your computer**, if Ollama has a model that sees: `ollama pull qwen3-vl:4b` (about 3 GB). Nothing leaves your
   computer and it costs nothing. It needs the graphics card, so it waits until the video is over.
2. Otherwise **the one you pay for** (Claude, or the server you set). It is asked while the video plays, for at most
   20 sheets of six signs in one video. Never while online look-ups are switched off.

The council is not asked: it takes words, not pictures. *Who reads the signs?* tells you which one it is and how many it has read.

## What goes out

- Small pictures cut out around the letters, several on one numbered sheet. Never the whole video picture.
- No snapshot that overlaps a person she is following, and none whose letters may be a number plate. She cannot be certain:
  somebody behind a shop window can be in a cut-out, and a plate she misread as a word can slip through.
- Not her own guess at what it says, not the title of the video, and not where it is.

## What is believed

An AI likes to finish what it cannot read. So its answer stands only when it fits the letters Aurelia had read herself, or when
it comes out the same from a different snapshot on a different sheet. The rest is dropped. A reading that looks like a number plate is
never taken over. What stands is translated and looked up like any other sign, and in the list you can see how many were read for her.
