"""Slits whose two cut lines merge before the tip (the toad's spot and hat fans): the outline
must run to the tip, so that the folds of the fan around it are found."""
import math
import unittest
from pathlib import Path

import cv2
import numpy as np

from lowpoly_trace.detect import PageDetector
from lowpoly_trace.render import PageImage

DPI = 180
PX = DPI / 25.4
GREY = (127, 127, 127)


def line(img, a, b, dash=None):
    a, b = np.asarray(a, float) * PX, np.asarray(b, float) * PX
    if dash is None:
        cv2.line(img, tuple(np.round(a).astype(int)), tuple(np.round(b).astype(int)), GREY, 2, cv2.LINE_AA)
        return
    on, off = dash[0] * PX, dash[1] * PX
    length = np.linalg.norm(b - a)
    u = (b - a) / length
    t = 0.0
    while t < length:
        p, q = a + u * t, a + u * min(t + on, length)
        cv2.line(img, tuple(np.round(p).astype(int)), tuple(np.round(q).astype(int)), GREY, 2, cv2.LINE_AA)
        t += on + off


def fan(centre, radius, slit_deg, slit_mm, corners=8):
    """A flat fan piece: corners on a circle, the first rim edge replaced by a slit to the
    centre that opens slit_deg (cut only slit_mm in from the rim when shorter than the radius)."""
    c = np.asarray(centre, float)
    at = lambda deg, r=radius: c + r * np.array([math.cos(math.radians(deg)), math.sin(math.radians(deg))])
    rim = [at(slit_deg / 2 + i * (360 - slit_deg) / (corners - 1)) for i in range(corners)]
    tip = at(0, radius - slit_mm) if slit_mm < radius else c
    return [tip, *rim], tip


def page(pieces) -> PageImage:
    img = np.full((round(297 * PX), round(210 * PX), 3), 255, np.uint8)
    for outline, folds in pieces:
        for a, b in zip(outline, outline[1:] + outline[:1]):
            line(img, a, b)
        for a, b in folds:
            line(img, a, b, dash=(1.0, 1.3))
    return PageImage(1, img, DPI, (210.0, 297.0), Path("synthetic.png"))


def nearest_corner(outline, point) -> float:
    return min(math.dist(point, (x / PX, y / PX)) for x, y in outline)


class SlitTipTests(unittest.TestCase):
    def test_narrow_slit_runs_to_its_tip_and_keeps_its_folds(self):
        outline, tip = fan((80, 80), 60, slit_deg=4, slit_mm=60)
        folds = [(tip, corner) for corner in outline[2:-1]]
        layout = PageDetector().detect(page([(outline, folds)]), "white")
        self.assertEqual(len(layout.pieces), 1)
        piece = layout.pieces[0]
        self.assertLess(nearest_corner(piece.outline, tip), 1.0)
        self.assertEqual(len(piece.folds), len(folds))

    def test_closed_slit_is_cut_back_in(self):
        # A 10 mm slit 0.6 mm wide at its mouth, in from the top edge: the fill closes all of it.
        tip = (60.0, 60.0)
        outline = [(30.0, 50.0), (59.7, 50.0), tip, (60.3, 50.0), (90.0, 50.0), (90.0, 110.0), (30.0, 110.0)]
        folds = [(tip, (30.0, 110.0)), (tip, (90.0, 110.0))]
        layout = PageDetector().detect(page([(outline, folds)]), "white")
        self.assertEqual(len(layout.pieces), 1)
        piece = layout.pieces[0]
        self.assertLess(nearest_corner(piece.outline, tip), 1.0)
        self.assertEqual(len(piece.folds), len(folds))

    def test_fold_dash_merged_with_a_corner_is_not_a_slit(self):
        square = [(30.0, 30.0), (90.0, 30.0), (90.0, 90.0), (30.0, 90.0)]
        layout = PageDetector().detect(page([(square, [((30.0, 30.0), (90.0, 90.0))])]), "white")
        self.assertEqual(len(layout.pieces[0].outline), 4)


if __name__ == "__main__":
    unittest.main()
