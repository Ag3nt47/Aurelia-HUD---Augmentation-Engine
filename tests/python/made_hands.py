"""Hands made from numbers, for the tests of gestures: no camera, no picture, no person."""

import math

import numpy as np

# An open hand with its fingers up, measured from the middle of its palm, in widths of a picture it fills to a third.
OPEN = np.array([[-0.018, 0.147], [0.078, 0.137], [0.146, 0.076], [0.188, 0.009], [0.234, -0.039], [0.09, -0.032], [0.125, -0.137], [0.139, -0.203],
                 [0.146, -0.255], [0.03, -0.046], [0.044, -0.165], [0.049, -0.241], [0.049, -0.301], [-0.026, -0.042], [-0.027, -0.149], [-0.033, -0.22],
                 [-0.038, -0.272], [-0.075, -0.026], [-0.093, -0.107], [-0.106, -0.161], [-0.117, -0.203]])


def hand(x=0.5, y=0.4, closes=0.0, large=0.6, lean=0.0, fist=False, shake=0.0, chance=None):
    """``closes``: 0 is open, 1 is thumb and index finger together. ``shake``: how much each point trembles."""
    points = OPEN.copy()
    if fist:
        for first in (5, 9, 13, 17):
            points[first + 1:first + 4] = points[first] + np.array([[0, -0.03], [0.005, 0.03], [0, 0.05]])
        points[4] = points[6] + (0.01, 0.03)
    meet = (points[4] + points[8]) / 2
    for tip, joints in ((4, (3, 2)), (8, (7, 6))):
        goes = (meet - points[tip]) * closes
        points[tip] += goes
        points[joints[0]] += goes * 0.6
        points[joints[1]] += goes * 0.2
    c, s = math.cos(math.radians(lean)), math.sin(math.radians(lean))
    points = points * large @ np.array([[c, s], [-s, c]]) + (x, y)
    if shake:
        points += (chance or np.random.default_rng(1)).normal(0, shake, points.shape)
    return np.concatenate([points, np.zeros((21, 1))], 1)
