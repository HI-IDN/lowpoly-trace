import tempfile
import unittest
from pathlib import Path

try:
    from bench.svgdiff import compare
    from bench.truth_svg import write
except ImportError:       # the bench's extra packages are not installed
    compare = write = None

CUBE = "".join(f"v {x} {y} {z}\n" for x in (0, 1) for y in (0, 1) for z in (0, 1)) + "".join(
    f"f {' '.join(map(str, face))}\n" for face in
    ((1, 2, 4, 3), (5, 7, 8, 6), (1, 5, 6, 2), (3, 4, 8, 7), (1, 3, 7, 5), (2, 6, 8, 4)))


@unittest.skipIf(write is None, "bench packages missing")
class StageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        root = Path(cls.folder.name)
        obj = root / "cube.obj"
        obj.write_text(CUBE, encoding="utf-8")
        cls.truth = root / "truth"
        write(obj, cls.truth, name="cube", size_mm=80, mirror=False)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def test_the_perfect_trace_differs_in_nothing_from_itself(self):
        found = compare(self.truth, self.truth)
        self.assertEqual(found["pieces"]["true"], found["pieces"]["matched"])
        self.assertEqual((found["missing"], found["extra"], found["split"], found["wrong"]), ([], [], [], []))
        self.assertEqual(found["corners"]["wrong"], 0)
        self.assertGreater(found["folds"]["found"], 0)
        self.assertNotIn("missing", found["folds"])

    def test_a_misread_number_is_reported(self):
        traced = self.truth.parent / "traced"
        traced.mkdir()
        for file in self.truth.iterdir():
            (traced / file.name).write_bytes(file.read_bytes())
        table = traced / "edge-numbers.csv"
        lines = table.read_text(encoding="utf-8").splitlines()
        lines[1] = "999" + lines[1][lines[1].index(","):]
        table.write_text("\n".join(lines), encoding="utf-8")
        self.assertEqual([what for _, _, what, _ in compare(self.truth, traced)["wrong"]], ["misread"])


if __name__ == "__main__":
    unittest.main()
