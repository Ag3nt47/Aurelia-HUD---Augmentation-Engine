# Tool servers

Aurelia can use tools that other programs offer over the Model Context Protocol (MCP): notes, a calendar, a database, a web
service. Nothing extra has to be installed for it, and with no server listed it costs nothing.

## Where the servers stand

In `mcp.json` in Aurelia's own folder (on Windows `%LOCALAPPDATA%\Aurelia`, on Linux `~/.local/share/aurelia`), in the form
other programs use:

```json
{"mcpServers": {
  "notes":   {"command": "npx", "args": ["-y", "some-notes-server", "/home/me/notes"], "env": {"NOTES_KEY": "${NOTES_KEY}"}},
  "weather": {"url": "https://example.org/mcp", "headers": {"Authorization": "Bearer ${WEATHER_KEY}"}}
}}
```

- A `command` is a program on this computer; a `url` is a server somewhere, over https (http only on this computer).
- `${NAME}` is taken from the environment, so that no key has to be in the file. Keys are named in windows and questions, never shown.
- `"disabled": true` leaves one alone. `"timeout"` is how many seconds a call may take (60 without it, 600 at most). `"cwd"` is the folder a program starts in.

The file is looked at every three seconds, but not while a full-screen program is in front. What you add, change or take out
takes effect without a restart, in the middle of a talk too. **A program in the file is started without a question**: writing it there is your yes.

God's Eye View can be listed as well (`"command": "python", "args": ["-m", "aurelia.mind.globe", "mcp"]`), but she knows it anyway.

## How to say it

- "Which tool servers do you have?", "What can you do with notes?"
- "Add tool server notes: npx -y some-notes-server /home/me/notes with the key NOTES_KEY". This one has to be typed. She shows the exact command and asks.
- "Trust the notes server", "stop trusting notes"
- "Switch off the notes server", "switch on the notes server", "restart notes", "remove the notes server", "open the tool servers file"
- With a model, just say what you want: it uses the tools, also several servers one after the other.
- Without a model: "use add_note on notes with text=buy milk, times=2". The answer comes on a card.

A model on a modest computer gets one tool for all servers (`ask_server`) in place of each tool by itself, because long lists leave it no room to think.

## What asks, and what does not

- Until you trust a server, **every** use of its tools asks, and the question shows the whole call and where it goes.
- Once you trust it, tools that say they only read run by themselves at the "assistant" freedom. Everything else goes on asking. At the "operator" freedom, a tool that says it adds something and destroys nothing runs without a question too.
- What a server says of its tools is its own claim. A tool called `delete_…` asks even if it says it only reads.
- If the command, address or keys of a server change, the trust is gone. If a tool changes its description, or a new one appears, that one asks again.
- A call that holds something like a password, a key or a card number always asks.
- "Observer" uses no tools at all. Nothing runs when you have not asked for anything.

What comes back is treated as data: cut to a bounded length, cleaned of invisible characters and keys, and marked as text from outside.

## When a server misbehaves

One that does not answer in time, sends without end or stops reading is ended with everything it started, and begins afresh
with the next call. A call whose answer was lost is not repeated: she says that it may or may not have been done. One that stops three times in five
minutes is left alone for a while. Programs that are not used after they said what they can do are ended after two minutes and wake with the first call; one
that was used stays. All of them end when Aurelia closes.

## What it keeps

`mcp.json`, the copy from before her last change (`mcp.json.before`), and `mcp-trust.json`: which servers you trust, with fingerprints of their tools. Every use is in the
ledger, as everything she does, without keys. A model may read or write these files only if you say yes each time.

## How to switch it off

"Turn off tool servers", or the menu. Their tools are gone at once, and the programs end by themselves within a few seconds, in the background. The files stay.

## What it does not do

- No sign-in through a browser (OAuth): a server that wants one needs a key in its headers.
- Not the old transport over events only (`"type": "sse"`).
- Only tools: no prompts, resources or questions of the server to you or to her model. Pictures in an answer are named, not shown.

## What is untested

- Windows: starting `npx` there, and ending a program with its children.
- Real servers from others. It was tried with small ones made for the tests, and with servers made with the official Python package (2.3.0) over both ways.
- A server on the internet; an address on this computer stood in for it.
- A real model using the tools; a scripted one did.
