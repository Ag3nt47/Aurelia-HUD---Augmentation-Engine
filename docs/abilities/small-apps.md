# Small apps

Aurelia can put a small calculator on the HUD that you work with: move a slider and the figures, the chart, the table or the map follow at once.

## How to say it

| Say or type | What comes up |
| --- | --- |
| "make me a trip calculator from Lisbon to Porto" | What the trip costs by car: fuel, nights, meals, per person, with a small map |
| "loan calculator for 200,000 at 3.5% over 20 years" | The monthly payment, the interest in all, and what is still owed over the years |
| "split calculator for 120 between 4" | A bill shared out, with a tip |
| "unit converter for weight" | One amount in every unit of its kind |
| "frequency slider" | A wave from 20 Hz to 20 kHz: its shape, its period, its nearest note |

These five need no model and no network. While one is up: "set people to 3", "pin that", "close that", "bring it back", and with the pointer on it "make it bigger".
"Open the trip planner" starts a program of that name, as before: say "make me" or "show me" for one of these. An app that is over (four others came after it, or small apps was switched off) is not brought back.
A double click on the name of a slider puts it back to where it began.

With a model connected you can ask for any other: "make me an app that shows how much paint I need". The model describes it with the tool `make_app`, Aurelia checks the description and draws it.

## What an app is made of

A description, and nothing else:

```json
{"title": "Paint",
 "inputs":  [{"id": "area", "label": "Wall", "kind": "slider", "min": 5, "max": 200, "value": 40, "unit": "m²"}],
 "values":  [{"id": "litres", "formula": "area / 10 * 2"}],
 "outputs": [{"kind": "figure", "label": "Paint", "formula": "litres", "unit": "l", "places": 1},
             {"kind": "chart", "label": "By area", "x": {"name": "a", "from": 5, "to": 200}, "series": [{"label": "Litres", "formula": "a / 5"}]}]}
```

Inputs are a slider, a number, a choice, a switch or a text. Outputs are figures, charts, tables and points on a map.

## Why there is no web page in it, and no script

Other programs draw such things with a web engine and let the model write the page. Aurelia does not, for two reasons. A web engine takes hundreds of megabytes of memory
beside a game. And a page with a script is a program from outside, running on your computer because a model, or a text the model has read, wrote it.
A description can only be sums. The formulas are read by a small parser of her own (`aurelia/mind/formula.py`), never by Python's `eval`: there is no way in them to open a file,
reach the network, or call anything but the listed functions. Each formula has a limit on its length and depth, each app on its inputs, outputs and size, and each round of working out
on its number of steps. An app that would take longer stops with a sentence. A field that asks for a password or another secret is refused.

## When it goes

An app belongs to what you were at when you asked for it. After three minutes at something else, with the app untouched, it folds into the dock and is as you left it when you open it again.
A pinned app stays. At most four are kept; the one untouched longest goes first.

## What it keeps

Nothing on disk. What you type into an app stays in memory until it is closed or the program ends. With a model connected, the model is told what stands in an app that is open, so that you can talk about it.

## Switching it off

"Turn off small apps", or the switch in the menu. Every app goes at once.

## Good to know

- The road in the trip calculator is an estimate: the straight line and a fifth more. It asks no route service, and says "about".
- Prices in it (fuel, a night, a meal) are starting values for you to change, not today's prices.

## Not tried yet

- On a real Windows desktop. It was tested on Linux without a screen, mouse and keyboard played by the tests.
- With a real model writing the descriptions. The tests send the tool call themselves, right ones and wrong ones.
