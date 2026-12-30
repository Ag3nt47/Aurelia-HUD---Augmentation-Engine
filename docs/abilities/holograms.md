# Holograms: models to look into, and what runs here as a net

A window at the edge of the screen with something three-dimensional in it: a model from a file, or a net of glowing nodes for what runs on this computer or for the branches of a Git repository. Drag to turn it,
use the wheel to come nearer, double-click to see it as at first, click a part or a node to have its facts beside it.

## Models

- "Show me this model" with the reticle on the file, or with the file open in front. Or by name: "show me the model gear.stl", "open the 3d model gear". Names are looked for in the folders that are open in Explorer, on the desktop, and in Downloads, Documents and the like.
- "Turn it", "stop turning", "show it from above" (front, back, left, right, below).
- "Take it apart" or "explode it", and "put it back together".
- "Highlight the shaft": one part and its facts.
- "How big is it", "is it closed", "how many triangles does it have".

She reads `.obj`, `.stl` (text and binary), `.glb` and `.gltf`, and says what it is: its size, its triangles, its parts, whether it is closed, and its volume when it is. A model with open edges, or whose faces disagree about which side is out,
gets no volume. An `.obj` or `.stl` does not say its unit, so the figures are "in the units of the file"; a `.glb` or `.gltf` is in metres. Where the file names no parts, the pieces that hang together are the parts. Parts that overlap are each counted in full.

### Figures on its parts

"Put the temperatures on it" colours each part from cold to hot, with a scale beside it. The figures come from:

- a table beside the model: for `gear.stl` a `gear.csv` or `gear-temperatures.csv`, a part and a figure on each line;
- the file itself, where a part of a `.glb` carries a `temperature` or `value` among its extras;
- you: "the lid is at 60 degrees".

With none of these she says so. She makes no figures up, and parts without one stay grey. "Take the temperatures off" clears them.

**There is no solver.** Asked for a stress test, a crash test or how much it bears, she says plainly that she cannot compute that.

## What runs here

- (Say "show me": "open docker" starts the program Docker, and "open" with the name of a node starts that program too.)
- "Show me my system", "show me my containers": this computer in the middle, round it its services, the programs that wait for connections (with their ports, and whether other computers can reach them), and Docker's containers by project.
  Dashed lines say who talks to whom or waits for whom.
- "Show my branches", or "show the branches of rocket": the branches of the repository in front, each hanging where it was begun, with how far it is ahead and behind, its last commit, and whether it is merged. The repository is found from the window's title,
  an open folder, or the folder a terminal stands in.
- "What has failed": what is wrong, by name.

What fails is red, has a ring and pulses slowly: a service that ended with a fault, a container that ended with an error, keeps starting again or fails its health check, a merge or rebase that was left unfinished.
A service that is merely stopped has not failed. The net is read again every 30 seconds while it is up. A new fault then is one silent line.

A connected model has all of this in the one tool `hologram`.

## What is read, what is kept, what is sent

Everything is read and nothing is changed. Of other programs she reads the name, memory, start time and ports, never the command line, since that can hold a key. Docker is asked only if its own program is installed and set to this computer; one that is set to
another computer is left alone. Git gets only commands that read, and the repository's own settings cannot start a program through it. The authors of commits are not shown.

Nothing is written to disk, and she sends nothing by herself. If you use a cloud model and it calls the tool, it gets the names and states in the answer. A closed hologram can be brought back for ten minutes, then its memory is freed.
A private window is not looked at.

## Limits

80 MB and 500,000 triangles a file. A model is thinned out once to at most 5,500 lines and 7,500 points, and only that is kept and drawn. While it turns, at most 24 pictures a second are drawn, and coarser ones when a picture takes longer than 4 ms. At rest there is no timer; while a failing node pulses, 8 small pictures a second.
It turns by itself for 15 seconds when it comes up, and up to ten minutes when told to, by word or with its Turn button. In front of a full-screen program it stands still. If the system asks for less motion, it does not turn by itself and nothing pulses.

A model that asks for files outside its own folder is refused, as is one with compressed (Draco, meshopt) or sparse figures. Colours, textures and animations are not shown.

## Switching it off

"Turn off holograms", or the switch in the menu. What is still being read then does not come up any more.

## Not tried yet

- Windows: the list of its services with their error codes, finding the repository from a terminal there, and the time a picture takes there.
- A running Docker and a running systemd: both were tested with recorded answers only.
- Models from the common programs: the tests make their own files.
