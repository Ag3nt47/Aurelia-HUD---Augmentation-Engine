# Your home

Aurelia switches lights, scenes, music, blinds, warmth and switches in your home, and tells you how things stand there, through
your own [Home Assistant](https://www.home-assistant.io). Without one, this ability does nothing and costs nothing.

## Connecting

Say or type "connect my home". She asks for two things in a small window of her own:

1. the address of your Home Assistant, such as `http://homeassistant.local:8123`;
2. a key: in Home Assistant, your profile, *Security*, *Long-lived access tokens*, *Create token*.

An address outside your own network has to begin with `https`, since the key would else travel in the open.

## How to say it

| Say | What happens |
|---|---|
| "turn on the kitchen lights", "dim the desk lamp to 30 percent", "make the office lights blue" | at once |
| "turn on the lights" | in the room this computer is in, if you told her ("this computer is in the office"); else she asks which room |
| "turn off everything in the kitchen" | what can be switched off there |
| "movie night scene" | a scene of yours |
| "pause the music", "next song", "play Jazz FM in the kitchen" | a speaker or a television; what to play is one of the sources it has |
| "set the bedroom to 20 degrees", "make the living room warmer" | she asks first |
| "close the blinds" | at once |
| "lock the front door", "open the garage" | she asks first, each time |
| "is the front door locked?", "which lights are on?", "what's the temperature in the bedroom?" | an answer |
| "how is the house?" | a window: what is on, open, unlocked, playing |

Locks, doors, gates, the garage, the alarm and everything that heats are **always asked about**, whoever wants it, with the exact
call on the card. A yes to these has to be clicked or typed; a spoken one is not enough. The same goes for a scene that holds one
of them (also one you have hidden in Home Assistant), or that does not say what it holds. An alarm that wants a code is left to its own panel.

What a thing is she takes from its kind, and for a switch, a fan or a lamp from its name and its id, in English and with the common
words of German, French, Spanish, Italian and Dutch. **A switch whose name does not say that it is a lamp is asked about the first time**, since
a relay may be a kettle or a gate. After one yes your word is enough for that switch, until it is renamed. So if you say yes to a
heater she did not recognise as one, she will not ask again: give it a name that says so, and she asks each time.

"Stop" and "stop everything" are always meant for her, never for the music at home; say "stop the music" for that.

After a change she looks whether the thing says it is as you wanted, and tells you when it does not.

## What is kept, and where it goes

- The address, the room of this computer, and the switches you have said yes to, in `home.json` in her folder.
- The key in your system's keyring, if the optional package is there (`pip install keyring`). Without it she holds the key only
  until she quits and asks again when you next want something at home. It is never in a file of hers, in her log or in a message.
- What your home says is held in memory. It is asked when you ask her, once at her start if she has the key, and never in between.
- A language model, if you use one, can look at names and states and ask for a change like you do. If your model is an online one,
  the names and states it looks at go there. Routine changes it may make when you asked; a plug or switch, and all of the above, it
  has to ask you about.

"Forget my home" removes all of it from this computer, also while she is still connecting. The key itself you delete in Home Assistant. The switch is in the menu:
*Your home (Home Assistant)*.

## Not tried yet

Everything here was tested against a made-up Home Assistant that speaks the same interfaces, not against a real one, and with a
made-up keyring. Camera pictures, vacuum cleaners and searching for a song by name are not there.
