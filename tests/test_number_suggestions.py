import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

from lowpoly_trace.edges import EdgeTable
from lowpoly_trace.model import Label, PageLayout, Piece
from lowpoly_trace.symmetry import Symmetry


def label(number, length, tab=False, y=0.0):
    return Label((0, 0, 1, 1), (length / 2, y), 0.0, 3.0, np.zeros((1, 1), np.uint8), text=number, conf=96,
                 edge=((0.0, y), (float(length), y)), tab=tab)


def table(**pieces):
    """An edge table of pieces given as name=[labels], at 1 px per mm."""
    made = [Piece(name.replace("_", "-"), "white", [(0, 0), (90, 0), (90, 90)], labels=labels)
            for name, labels in pieces.items()]
    result = EdgeTable()
    result.add(PageLayout(1, "white", made), 1.0)
    return result


def written(edges, extra=()):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "number-misreads.csv"
        edges.write_misreads(path, extra=extra)
        with path.open(encoding="utf-8") as handle:
            return list(csv.DictReader(handle))


class SameLengthTests(unittest.TestCase):
    # 900 is printed where 207 belongs; 185 is a clean pair of the same length; 223 lost its mate.
    EDGES = dict(piece_02_01=[label("900", 84.4, y=1), label("185", 84.3, y=2)],
                 piece_07_01=[label("207", 84.4, tab=True, y=1), label("185", 84.4, tab=True, y=2)],
                 piece_08_01=[label("223", 84.4, tab=True)])

    def test_lists_every_unpaired_line_of_that_length_and_applies_none(self):
        rows = written(table(**self.EDGES))
        self.assertEqual({(r["read"], r["suggested"]) for r in rows}, {("900", "207"), ("900", "223")})
        self.assertEqual({r["sure"] for r in rows}, {"no"})

    def test_a_line_that_already_has_a_suggestion_gets_no_more(self):
        mirror = {"piece": "piece-02-01", "x_mm": "42.2", "y_mm": "1.0", "read": "900", "suggested": "207",
                  "partner_piece": "piece-07-01", "partner_x_mm": "42.2", "partner_y_mm": "1.0", "why": "mirror"}
        self.assertEqual([r["why"] for r in written(table(**self.EDGES), extra=[mirror])], ["mirror"])

    def test_lengths_that_differ_are_not_listed(self):
        self.assertEqual(written(table(piece_01_01=[label("900", 84.4)], piece_02_01=[label("207", 60.0, tab=True)])), [])


class MirrorSuggestionTests(unittest.TestCase):
    def predictions(self, mate):
        """The twin of 900's line pairs 317 with a line whose mirror image reads `mate`."""
        broken, twin_line = label("900", 84.4), label("317", 84.4)
        twin_mate, target = label("317", 84.4, tab=True), label(mate, 84.4, tab=True)
        edges = table(piece_02_01=[broken], piece_01_01=[twin_line], piece_08_01=[twin_mate],
                      piece_07_01=[target], piece_09_01=[label("185", 84.4)])
        symmetry = object.__new__(Symmetry)   # the twins are given, not found from outlines
        symmetry.twin_of = {"piece-08-01": "piece-07-01"}
        symmetry.mirror_line = {id(broken): ("piece-01-01", twin_line), id(twin_mate): ("piece-07-01", target)}
        return symmetry.predictions(edges.records())

    def test_a_number_that_already_has_a_clean_pair_is_not_suggested(self):
        self.assertEqual(self.predictions("185"), [])

    def test_an_unpaired_number_is_still_suggested(self):
        self.assertEqual([p["suggested"] for p in self.predictions("207")], ["207"])


if __name__ == "__main__":
    unittest.main()
