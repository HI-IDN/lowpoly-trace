"""How a traced review SVG differs from the perfect one (bench.truth_svg), piece by piece.

Pieces are matched by page and centre; then corners, folds with their kinds, and each printed
number with its side.

    python -m bench.svgdiff bench/toad-truth bench/toad
"""

from __future__ import annotations

import argparse
import collections
import csv
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

PIECE_MM = 15.0     # a traced piece this close (centre to centre) to a true one is that piece
CORNER_MM = 1.0     # a true corner with no traced corner this close is wrong
FOLD_MM = 1.5       # a fold is found when both ends are this close
NUMBER_MM = 3.0     # a number is the same printed number when read this close to its place


def read_svg(path: Path) -> dict[str, dict]:
    """{piece: {"outline": points, "folds": [(a, b, kind)]}} in mm on the piece's own page."""
    root = ET.parse(path).getroot()
    corner = {int(e.get("id")[5:]): (float(e.get("x")), float(e.get("y"))) for e in root.iter()
            if e.tag.rsplit("}", 1)[-1] == "page" and e.get("x") is not None}
    groups = {e.get("id"): e for e in root.iter() if e.get("id", "").startswith("piece-")}
    pieces = {}
    for name, cut in groups.items():
        if not name.endswith("-cut"):
            continue
        piece = name[:-4]
        shift = np.array(corner[int(piece[6:8])])

        def lines(group):
            for element in group if group is not None else ():
                numbers = element.get("d", "").replace("M", " ").replace("L", " ").replace("Z", " ").replace(",", " ").split()
                if numbers:
                    yield np.array(numbers, float).reshape(-1, 2) - shift

        folds = [(line[0], line[-1], kind) for kind in ("mountain", "valley") for line in lines(groups.get(f"{piece}-{kind}"))]
        pieces[piece] = {"outline": next(lines(cut)), "folds": folds}
    return pieces


def read_numbers(path: Path) -> dict[str, list[dict]]:
    rows = collections.defaultdict(list)
    with path.open(newline="", encoding="utf-8") as handle:
        for r in csv.DictReader(handle):
            rows[r["piece"]].append(r)
    return rows


def review_svg(folder: Path) -> Path:
    """The folder's review SVG: the one named after its YAML, or the only one."""
    named = [folder / f"{y.stem}.svg" for y in folder.glob("*.yaml")]
    found = [f for f in named if f.is_file()] or sorted(folder.glob("*.svg"))
    if len(found) != 1:
        raise SystemExit(f"{folder}: expected one review SVG, found {len(found)}; run the trace first")
    return found[0]


def compare(truth: Path, traced: Path) -> dict:
    """Differences between the perfect trace in `truth` and the trace in `traced` (folders)."""
    true, got = read_svg(review_svg(truth)), read_svg(review_svg(traced))
    match, extra = {}, []
    for name, piece in got.items():
        near = [(np.linalg.norm(piece["outline"].mean(0) - q["outline"].mean(0)), other)
                for other, q in true.items() if other[6:8] == name[6:8]]
        distance, other = min(near, default=(np.inf, None))
        if distance < PIECE_MM:
            match[name] = other
        else:
            extra.append(name)
    twice = [t for t, n in collections.Counter(match.values()).items() if n > 1]
    corners, folds = [], collections.Counter()
    for name, other in match.items():
        piece, real = got[name], true[other]
        corners += [float(np.min(np.linalg.norm(piece["outline"] - c, axis=1))) for c in real["outline"]]
        for a, b, kind in real["folds"]:
            found = next((k for c, d, k in piece["folds"]
                          if max(np.linalg.norm(a - c), np.linalg.norm(b - d)) < FOLD_MM
                          or max(np.linalg.norm(a - d), np.linalg.norm(b - c)) < FOLD_MM), None)
            folds["missing" if found is None else "found"] += 1
            if found is not None:
                folds[f"{kind} read as {found}"] += 1
    true_numbers, got_numbers = read_numbers(truth / "edge-numbers.csv"), read_numbers(traced / "edge-numbers.csv")
    numbers, wrong = collections.Counter(), []
    for name, other in match.items():
        for r in true_numbers.get(other, []):
            at = np.array([float(r["x_mm"]), float(r["y_mm"])])
            near = [(np.linalg.norm(at - (float(s["x_mm"]), float(s["y_mm"]))), i)
                    for i, s in enumerate(got_numbers.get(name, []))]
            distance, i = min(near, default=(np.inf, None))
            s = got_numbers[name][i] if distance <= NUMBER_MM else None
            what = ("right" if s and (s["number"], s["side"]) == (r["number"], r["side"]) else
                    "not found" if s is None else "misread" if s["number"] != r["number"] else "wrong side")
            numbers[what] += 1
            if what != "right":
                wrong.append((name, r["number"], what, "" if s is None else f"{s['number']} {s['side']}"))
    return {"pieces": {"true": len(true), "traced": len(got), "matched": len(match)},
            "extra": extra, "missing": sorted(set(true) - set(match.values())), "split": twice,
            "corners": {"count": len(corners), "median_mm": float(np.median(corners)) if corners else 0.0,
                        "wrong": sum(c > CORNER_MM for c in corners)},
            "folds": dict(folds), "numbers": dict(numbers), "wrong": wrong}


def report(found: dict) -> str:
    p, c = found["pieces"], found["corners"]
    lines = [f"pieces: {p['true']} true, {p['traced']} traced, {p['matched']} matched",
             f"  not found: {found['missing']}", f"  extra: {found['extra']}", f"  traced as several: {found['split']}",
             f"corners: {c['count']}, median {c['median_mm']:.2f} mm off, {c['wrong']} more than {CORNER_MM:g} mm off",
             f"folds: {found['folds']}", f"numbers: {found['numbers']}"]
    return "\n".join(lines + [f"  {piece} {number}: {what} {read}".rstrip() for piece, number, what, read in found["wrong"]])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("truth", type=Path)
    parser.add_argument("traced", type=Path)
    args = parser.parse_args()
    print(report(compare(args.truth, args.traced)))


if __name__ == "__main__":
    main()
