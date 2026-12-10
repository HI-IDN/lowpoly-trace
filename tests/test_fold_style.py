import tempfile
import textwrap
import unittest
from pathlib import Path

import cv2
import numpy as np

from lowpoly_trace.config import FoldStyle, Project
from lowpoly_trace.detect import DASH_DOT_RUN_MM, PageDetector
from lowpoly_trace.model import FoldKind

# Bowser's fold lines (page 4 at 600 dpi), which the toad template now copies.
BOWSER = {"dashed": FoldStyle(dash=1.0, gap=1.3), "dash_dot": FoldStyle(dash=2.1, gap=1.3, dot=0.4)}
# Longer dashes than Bowser's: the default threshold reads both kinds as dash-dot.
LONG = {"dashed": FoldStyle(dash=2.4, gap=1.3), "dash_dot": FoldStyle(dash=4.0, gap=1.3, dot=0.4)}

HEAD = """\
project: t
source: {pdf: t.pdf, page_size: a4}
output: {default_sheet: a4}
materials: [{id: white, name: White, pages: [1]}]
"""


def load(folds: str) -> Project:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.yaml"
        path.write_text(HEAD + textwrap.dedent(folds), encoding="utf-8")
        return Project.load(path)


class FoldStyleConfigTests(unittest.TestCase):
    def test_missing_style_keeps_todays_behaviour(self):
        project = load("folds: {dash_dot: mountain, dashed: valley}\n")
        self.assertIsNone(project.fold_style)
        self.assertEqual(project.folds, {"dash_dot": FoldKind.MOUNTAIN, "dashed": FoldKind.VALLEY})
        self.assertIsNone(load("").fold_style)

    def test_style_is_parsed(self):
        project = load("""\
            folds:
              dash_dot: mountain
              dashed: valley
              style:
                dashed: {dash: 1.0, gap: 1.3}
                dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}
            """)
        self.assertEqual(project.fold_style, BOWSER)
        self.assertEqual(project.folds, {"dash_dot": FoldKind.MOUNTAIN, "dashed": FoldKind.VALLEY})

    def test_bad_styles_are_rejected(self):
        bad = [
            "{dashed: {dash: 1.0, gap: 1.3}}",                                       # dash_dot missing
            "{dashed: {dash: 1.0}, dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}}",      # gap missing
            "{dashed: {dash: 1.0, gap: 1.3}, dash_dot: {dash: 2.1, gap: 1.3}}",      # dot missing
            "{dashed: {dash: 1.0, gap: 1.3, dot: 0.4}, dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}}",
            "{dashed: {dash: -1, gap: 1.3}, dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}}",
            "{dashed: {dash: 1.0, gap: wide}, dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}}",
            "{dashed: {dash: 2.1, gap: 1.3}, dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}}",  # same dash
            "{dashed: {dash: 1.0, gap: 1.3}, dash_dot: {dash: 2.1, gap: 1.3, dot: 0.4}, dotted: {}}",
            "[1.0, 1.3]",
        ]
        for style in bad:
            with self.subTest(style=style), self.assertRaises(ValueError):
                load(f"folds: {{dash_dot: mountain, dashed: valley, style: {style}}}\n")


def dashed_line(pattern: tuple[float, ...], dpi: float = 180, length_mm: float = 40, width_mm: float = 0.25):
    """A horizontal fold drawn with the dash pattern (on, off, on, off, ... in mm) as a dash mask."""
    px = dpi / 25.4
    height = 40
    mask = np.zeros((height, round((length_mm + 10) * px)), np.uint8)
    y, t, i = height // 2, 0.5 * pattern[1], 0
    while t < length_mm:
        on = pattern[i % len(pattern)]
        if i % 2 == 0:
            x0, x1 = (5 + t) * px, (5 + min(t + on, length_mm)) * px
            cv2.line(mask, (round(x0), y), (round(max(x0, x1 - 1)), y), 1, max(1, round(width_mm * px)))
        t += on
        i += 1
    return mask, (5 * px, y), ((5 + length_mm) * px, y), px


def kind(detector: PageDetector, pattern, dpi: float = 180) -> FoldKind:
    mask, a, b, px = dashed_line(pattern, dpi)
    return detector._fold_kind(mask, a, b, px)


class FoldStyleDetectTests(unittest.TestCase):
    def test_threshold_from_style(self):
        self.assertAlmostEqual(PageDetector().dash_dot_mm, DASH_DOT_RUN_MM)
        # Bowser's style lands on the threshold the trace was tuned with on Bowser.
        self.assertAlmostEqual(PageDetector(fold_style=BOWSER).dash_dot_mm, DASH_DOT_RUN_MM, delta=0.02)
        self.assertGreater(PageDetector(fold_style=LONG).dash_dot_mm, 3.0)

    def test_bowser_sizes_read_with_and_without_style(self):
        for detector in [PageDetector(), PageDetector(fold_style=BOWSER)]:
            for dpi in [180, 300]:
                with self.subTest(style=detector.dash_dot_mm, dpi=dpi):
                    self.assertEqual(kind(detector, (1.0, 1.3), dpi), FoldKind.VALLEY)
                    self.assertEqual(kind(detector, (2.1, 1.3, 0.4, 1.3), dpi), FoldKind.MOUNTAIN)

    def test_longer_dashes_need_the_style(self):
        dashed, dash_dot = (2.4, 1.3), (4.0, 1.3, 0.4, 1.3)
        self.assertEqual(kind(PageDetector(), dashed), FoldKind.MOUNTAIN)   # the toad's old fault
        styled = PageDetector(fold_style=LONG)
        self.assertEqual(kind(styled, dashed), FoldKind.VALLEY)
        self.assertEqual(kind(styled, dash_dot), FoldKind.MOUNTAIN)

    def test_style_respects_which_kind_each_line_means(self):
        swapped = PageDetector(folds={"dash_dot": FoldKind.VALLEY, "dashed": FoldKind.MOUNTAIN}, fold_style=BOWSER)
        self.assertEqual(kind(swapped, (1.0, 1.3)), FoldKind.MOUNTAIN)
        self.assertEqual(kind(swapped, (2.1, 1.3, 0.4, 1.3)), FoldKind.VALLEY)


if __name__ == "__main__":
    unittest.main()
