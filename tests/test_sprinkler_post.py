"""The walk back to a Basic Sprinkler finds its dark post, and doesn't take a bee for it."""
import os
import sys
import unittest

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from modules.submacros.fieldDriftCompensation import fieldDriftCompensation

find = fieldDriftCompensation.getSprinklerPostInImage


def window(name, x, y):
    """A 1920x980 window of plain field with a cut-out of a real picture at (x, y)."""
    img = np.full((980, 1920, 3), (60, 140, 60), np.uint8)
    cut = cv2.imread(os.path.join(HERE, name))
    img[y:y + cut.shape[0], x:x + cut.shape[1]] = cut
    return img


class SprinklerPostTest(unittest.TestCase):
    def test_finds_the_post(self):
        for x, y in ((600, 300), (870, 420), (1200, 500)):
            found = find(window("sprinkler-post.png", x, y))
            self.assertIsNotNone(found)
            self.assertAlmostEqual(found[0], x + 91, delta=6)
            self.assertAlmostEqual(found[1], y + 79, delta=10)

    def test_finds_it_in_a_larger_window(self):
        img = cv2.resize(window("sprinkler-post.png", 870, 420), None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
        found = find(img, 1.5)
        self.assertIsNotNone(found)
        self.assertAlmostEqual(found[0] / 1.5, 961, delta=6)

    def test_a_bee_is_not_a_post(self):
        self.assertIsNone(find(window("sprinkler-post-bee.png", 870, 420)))

    def test_an_empty_field(self):
        self.assertIsNone(find(np.full((980, 1920, 3), (60, 140, 60), np.uint8)))

    def test_a_dark_wall(self):
        img = np.full((980, 1920, 3), (60, 140, 60), np.uint8)
        img[:, 900:1100] = (30, 25, 25)
        self.assertIsNone(find(img))


if __name__ == "__main__":
    unittest.main()
