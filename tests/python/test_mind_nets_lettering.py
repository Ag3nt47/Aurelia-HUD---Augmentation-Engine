"""Where lettering stands: also where it climbs, and also where it is small."""

import types

import cv2
import numpy as np

from aurelia.mind.nets import Nets


def nets(mark):
    """With a detector that gives the chart it is told to, for the size of what it is shown."""
    found = Nets(types.SimpleNamespace(), 1)
    asked = []

    def run(_, given):
        tall, wide = given["x"].shape[2:]
        asked.append((wide, tall))
        chart = np.zeros((tall, wide), np.float32)
        mark(chart)
        return [chart[None, None]]
    found._net = lambda *a, **k: types.SimpleNamespace(run=run)
    return found, asked


def test_a_line_that_climbs_is_found_and_a_faint_smear_is_not():
    def slanted(chart):
        cv2.fillPoly(chart, [np.array([[200, 300], [440, 120], [448, 132], [208, 312]])], 0.95)
    boxes = nets(slanted)[0].lettering(np.zeros((736, 1280, 3), np.uint8), 1280)
    assert len(boxes) == 1 and boxes[0][0] <= 200 and boxes[0][0] + boxes[0][2] >= 448
    assert not nets(lambda chart: cv2.rectangle(chart, (200, 200), (400, 230), 0.4, -1))[0].lettering(np.zeros((736, 1280, 3), np.uint8), 1280)


def test_a_part_of_the_street_is_looked_at_from_nearer_and_told_in_the_whole_picture():
    def near_the_middle(chart):
        cv2.rectangle(chart, (chart.shape[1] // 2, 100), (chart.shape[1] // 2 + 100, 130), 0.95, -1)
        cv2.rectangle(chart, (chart.shape[1] - 60, 200), (chart.shape[1] - 1, 230), 0.95, -1)
    found, asked = nets(near_the_middle)
    left, right = (found.lettering(np.zeros((720, 1280, 3), np.uint8), 1280, part=part) for part in (0, 1))
    assert all(wide == 1280 for wide, _ in asked)
    assert len(left) == 1 and 340 < left[0][0] < 365                   # the one at the cut is left to the other part
    assert len(right) == 2 and 905 < right[0][0] < 925 or 905 < right[1][0] < 925
