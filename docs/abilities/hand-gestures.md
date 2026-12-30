# Hand gestures

Aurelia's own windows can be moved, held, opened and put away by hand, in front of a webcam. It is off until you switch it on.

## What it does

| Your hand | Her windows |
|---|---|
| thumb and index finger together, near one of her windows | she takes hold of it, and it follows your hand |
| fingers apart | it stays there; near the left or right edge it takes its place in the column |
| a flick with the fingers opening | it goes to the next screen on that side, with the other windows of the same matter; with no screen there, to that edge |
| an open palm, held still for 0.6 seconds | she stops talking and all her windows stay as they are; a second palm lets them go on |
| the palm kept up a second longer | all her windows go away; a question that waits for your yes stays |
| two hands drawn apart | a window opens wide, with all it holds; one that is rolled up opens |
| two hands brought together | it is folded again; once more, down to its title |

With two hands the window meant is the one the mouse is on, else the one handled last, else the newest.

A small ring shows where your hand is, only near her windows. It closes as your fingers do, and fills while a palm is held up; the
notch on it is where "stay" ends and "away" begins. Windows that were told to stay go on by themselves after 15 minutes.

By word, while it is on: "what gestures are there?", "freeze the windows", "unfreeze".

**No gesture clicks.** They reach windows of hers and nothing else: not the mouse, not another program, not a button, and no
question is answered by hand.

## Switching it on and off

In the menu under her abilities, *Hand gestures (camera)*; or type "turn on hand gestures". Said aloud it is not enough, so that no
voice in the room opens the camera. "Turn off hand gestures" works both ways.

The first time she fetches two small networks (8 MB): the MediaPipe palm detector and hand landmarks by Google, in the ONNX form of
the OpenCV Zoo, Apache-2.0. "Remove the hand tool" takes them away.

## The camera, and what is kept

- **CAMERA ON** stands at the top left of the main screen from before the camera opens until it has been let go. While she
  finds no camera, it shows for a moment at each new try. The camera's own light is up to the camera.
- The pictures stay in a small process of their own, one at a time, and are gone once they were looked at. They are not written
  down, not sent, and not handed to her other parts or to a model. What leaves that process is "took hold", "moved to here".
- Nobody is recognised: the networks know the joints of a hand, and nothing about whose it is.
- The process ends and the camera is free whenever she is not to look: "look away", "ignore the screen", a full-screen app or game,
  an admin prompt, and while another program is on a call. It takes up to three seconds until she notices a call; if a call
  program finds the camera taken, switch the gestures off first.

## What it costs

Nothing when off. On, measured on a four-core machine with still pictures at 30 a second: about 3 % of one core while no hand is
there (it looks twice a second), about 14 % with one hand in sight (fifteen times a second), and about 120 MB of memory. What
the camera's driver needs comes on top.

## Not tried for real

- No webcam was at hand. The whole way from a film to the gesture was run in the real process, with a film made of a still photo.
  How cameras open, and whether several can be told apart, was not tried on Windows; the first camera is used.
- The shapes were checked once by hand on 89 freely licensed photos of people showing hand signs: 28 of 32 open palms were
  taken for one, 12 of 16 pinches, and no palm was seen in 57 photos of a fist, one or two fingers and a pinch.
  Movements (flick, two hands) were only tested with made-up hands.
- Poor light, gloves, and hands more than about a metre and a quarter from a usual webcam will not work well.
- An open palm held still at somebody else in the room is taken for one that is meant for her.

The photo in the tests (`tests/python/pictures/two_hands.jpg`) shows two hands and no person. It is from the test data of TensorFlow.js
models (`hand-pose-detection/test_data/hands.jpg`), Apache-2.0.
