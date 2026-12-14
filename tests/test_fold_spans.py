"""Folds the toad trace still lost once its slits were right: one merged with a fold almost in
line past an outline corner, and short corner-to-corner folds printing under 60 % ink."""
import unittest

import cv2
import numpy as np

from lowpoly_trace.detect import PageDetector
from lowpoly_trace.model import Fold, FoldKind

PX = 180 / 25.4


def outline(points) -> np.ndarray:
    return (np.asarray(points, np.float32) * PX).reshape(-1, 1, 2)


def mask(lines) -> np.ndarray:
    """Ink mask with each (a, b, share) line's first `share` of every 2.3 mm printed."""
    ink = np.zeros((round(150 * PX), round(150 * PX)), np.uint8)
    for a, b, share in lines:
        a, b = np.asarray(a, float) * PX, np.asarray(b, float) * PX
        length = np.linalg.norm(b - a)
        u, period = (b - a) / length, 2.3 * PX
        for t in np.arange(0, length, period):
            cv2.line(ink, tuple((a + u * t).round().astype(int)),
                     tuple((a + u * min(t + share * period, length)).round().astype(int)), 1, 1)
    return ink


def span(polygon, support, a, b) -> list[tuple]:
    fold = Fold(tuple(np.asarray(a) * PX), tuple(np.asarray(b) * PX), FoldKind.VALLEY)
    detector = PageDetector()
    detector.px = PX
    spans = detector._span_piece([fold], outline(polygon), support, PX)
    return [tuple(tuple(int(v) for v in np.round(np.asarray(p) / PX)) for p in (s.a, s.b)) for s in spans]


class FoldSpanTests(unittest.TestCase):
    def test_line_running_past_a_corner_into_blank_paper_stops_at_the_corner(self):
        # A notch corner at (70, 80). The fold below it was merged with the first dash of the
        # next fold, so the line ends 5.6 mm past the corner, and past it the paper is blank.
        corner = (70, 80)
        polygon = [(30, 20), (110, 20), (110, 140), (30, 140), (30, 85), corner, (30, 75)]
        support = mask([((70, 140), corner, 0.5), ((70, 77.5), (70, 74.4), 1.0)])
        spans = span(polygon, support, (70, 74.4), (70, 138))
        self.assertIn(sorted([corner, (70, 140)]), [sorted(s) for s in spans])

    def test_corner_to_corner_fold_needs_less_ink_than_one_ending_on_an_edge(self):
        # The same line, about 54 % ink once the mask is dilated, in two pieces.
        a, b = (40, 20), (40, 60)
        support = mask([(a, b, 0.23)])
        hexagon = [(20, 30), a, (60, 30), (60, 50), b, (20, 50)]
        square = [(20, 20), (60, 20), (60, 60), (20, 60)]
        self.assertEqual(len(span(hexagon, support, a, b)), 1)
        self.assertEqual(len(span(square, support, a, b)), 0)


if __name__ == "__main__":
    unittest.main()
