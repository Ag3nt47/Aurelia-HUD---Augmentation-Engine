# Natural conversation

Aurelia can be cut into in the middle of a sentence, lets a "mm-hm" pass, answers sooner, and speaks softly to a soft voice.

## What it does

| You | She |
|---|---|
| start to speak while she speaks | turns herself down at once (about a fifth of a second) and listens |
| say "mm-hm", "right", "yeah", "I see" | goes on in the same sentence, as loud as before |
| go on speaking for about half a second | is silent, and keeps her place in case it was only a noise |
| say "yeah, skip that, just show the graph" | drops the rest of what she had to say and shows the graph |
| say "stop", "that's enough", "never mind" | stops; "Stopped." stands on the screen |
| say "hold on" or "wait" | holds her place for a minute and a half; "go on" goes on from the same word; anything else you ask, spoken or typed, is answered at once |
| say anything else | stops and answers it; your words need not hold her name |

Her own voice coming back from the loudspeakers does not interrupt her. She knows what she is playing, finds it in the microphone
(how late it comes, how strong each pitch of it is) and takes it out. With headphones nothing is taken out.

When what you said sounds complete, she takes it after a rest of about a third of a second instead of three quarters. If you stop in
the middle ("open the …") she waits as long as before.

**Softer.** From 22:00 to 07:00, and after you spoke clearly more quietly than you usually do, her voice is softer and slower and
her small sounds are lower. If you whisper, she answers in captions only. The same holds while another program has the microphone
(a call): captions, no small sounds but a warning, and she takes only what is said to her by name.

**Whisper mode**: "whisper mode", "speak softly", "keep your voice down". She speaks very softly and hears a softer voice.
"Speak normally" or "whisper mode off" ends it.

## What it needs, and what it keeps

- It opens no microphone. The setting *Microphone* in the menu stays as you chose it. To cut in by voice at any time it must be
  *Always, when called by name*; with *While the command bar is open* it works while the bar is open, and with *Off* not at all.
- Cutting in word for word needs her own voice. With the computer's voice she cannot know the sound she makes: then she stops when
  words were heard that are not her own, or at once when nothing of her comes back (headphones).
- It keeps a few seconds of sound, how loud you usually are and how your room sounds, in memory only. Nothing is written down or sent.
- It costs nothing while she is silent, and two or three hundredths of one processor core while she speaks with the microphone open.

## Switching it off

In the menu under her abilities, *Natural conversation*; or say "turn off natural conversation". She then stops at any loud sound, as she did before.

## Not tried for real

No microphone or loudspeaker was at hand. The parts were tested with made-up voices and rooms, and once by hand with her real voice and
a second synthetic voice in simulated rooms. A person who is very much quieter (14 dB and more) than her voice at the microphone is
not heard until she has turned down or paused. In a very reverberant room the first second of her first sentence may turn her down once by
mistake; she goes on by herself. How fast she is silent also depends on how much sound the system's audio buffer already holds.
Whether a whisper is written down well depends on the recogniser. A person is not told from a television: what is said aloud while she
speaks is taken as meant for her.
