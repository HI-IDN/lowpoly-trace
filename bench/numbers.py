"""Score a synthetic template run and write its numbers as LaTeX macros (like the paper's).

Reads the pipeline output for data/<model>/ (drawn correctly) and data/<model>-flawed/
(deliberate faults, ground truth in flaws.csv, from bench/objtemplate.py) and, when present,
bench/results.csv. A fault
counts as caught when the pipeline reports it: a number of the fault that does not pair up
cleanly (any status but ok), a misread fixed or suggested for it, a trace fault or mirror
mismatch within REACH_MM of it, or a page whose piece count differs from the truth.

    python -m bench.numbers --data bench --model toad --bench /dev/null --out bench/toad-flawed/numbers.tex
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
from collections import Counter
from pathlib import Path
from statistics import mean

REACH_MM = 15.0
BENCH_METHODS = {"A-contours": "Contours", "B-potrace": "Potrace", "C-centerline": "Centerline", "T-oracle": "Oracle"}


def rows(path: Path) -> list[dict]:
    return list(csv.DictReader(path.open())) if path.exists() else []


def page_of(piece: str) -> int:
    return int(piece.split("-")[1])


class Run:
    """One pipeline run on a synthetic template, against its truth."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.numbers = rows(folder / "edge-numbers.csv")
        self.misreads = rows(folder / "number-misreads.csv")
        self.faults = rows(folder / "trace-faults.csv")
        self.mirror = [r for r in rows(folder / "mirror-mismatches.csv") if r.get("check", "ok") != "ok"]
        truth = folder.parent / folder.name.removesuffix("-flawed") / "truth"
        self.truth = {int(p.stem[-2:]): json.loads(p.read_text()) for p in sorted(truth.glob("page-*.json"))}
        readme = (folder / "README.md").read_text() if (folder / "README.md").exists() else ""
        self.pieces = {int(m[1]): int(m[2]) for m in re.finditer(r"^\| (\d+) \| \w+ \| [^|]* \| (\d+) \|", readme, re.M)}
        twins = re.search(r"(\d+) pairs of pieces are mirror images", readme)
        self.twins = int(twins[1]) if twins else 0

    @property
    def truth_labels(self) -> Counter:
        return Counter(e["label"] for page in self.truth.values() for p in page["pieces"] for e in p["edges"])

    def flagged(self) -> list[dict]:
        return [r for r in self.numbers if r["status"] != "ok"]

    def wrong_pages(self) -> list[int]:
        return [n for n, page in self.truth.items() if self.pieces.get(n) != len(page["pieces"])]

    def caught(self, flaw: dict) -> tuple[list[str], bool]:
        """(how the pipeline reported it, fixed without asking) for one injected fault."""
        numbers = set(flaw["numbers"].split())
        page, x, y = int(flaw["page"]), float(flaw["x_mm"]), float(flaw["y_mm"])
        close = lambda r: math.dist((x, y), (float(r["x_mm"]), float(r["y_mm"]))) < REACH_MM
        fixed = any(r.get("sure") == "applied" and (r["read"] in numbers or r["suggested"] in numbers) for r in self.misreads)
        how = sorted({r["status"] for r in self.flagged()
                      if r["number"] in numbers or (page_of(r["piece"]) == page and close(r))})
        if any(r["read"] in numbers or r["suggested"] in numbers for r in self.misreads):
            how.append("misread " + ("fixed" if fixed else "suggested"))
        if any(int(r["page"]) == page and close(r) for r in self.faults):
            how.append("trace fault")
        if any(r["number"] in numbers or r["twin_number"] in numbers for r in self.mirror):
            how.append("mirror mismatch")
        if page in self.wrong_pages():
            how.append("piece count")
        return how, fixed


def bench_means(path: Path) -> dict[str, dict[str, float]]:
    """Mean closed-piece share and cut/fold F1 per method on the clean 300 dpi rasters."""
    out: dict[str, dict[str, list[float]]] = {}
    for r in rows(path):
        if r["condition"] == "clean-300" and r["method"] in BENCH_METHODS and r["metric"] in ("F1_closed", "F3_macro_f1"):
            out.setdefault(r["method"], {}).setdefault(r["metric"], []).append(float(r["value"]))
    return {m: {k: mean(v) for k, v in d.items()} for m, d in out.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--bench", type=Path, default=Path("bench/results.csv"))
    parser.add_argument("--out", type=Path, default=Path("bench/summary/numbers.tex"))
    parser.add_argument("--model", required=True, help="data/<model>/ and data/<model>-flawed/")
    args = parser.parse_args()
    good, bad = Run(args.data / args.model), Run(args.data / f"{args.model}-flawed")
    flaws = rows(bad.folder / "flaws.csv")
    pieces = rows(good.folder / "truth" / "pieces.csv")
    labels = good.truth_labels
    read = Counter(r["number"] for r in good.numbers)
    results = []
    for flaw in flaws:
        how, fixed = bad.caught(flaw)
        results.append({**flaw, "reported": "yes" if how else "no", "fixed": "yes" if fixed else "no", "how": "; ".join(how)})
    with (bad.folder / "flaws-caught.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(results[0]))
        w.writeheader()
        w.writerows(results)
    macros = {
        "synFaces": sum(int(p["faces"]) for p in pieces),
        "synPieces": len(pieces),
        "synTwinPairs": sum(1 for p in pieces if p["twin"]) // 2,
        "synPages": len(good.truth),
        "synNumbers": sum(labels.values()),
        "synPairs": len(labels),
        "synCleanPieces": sum(good.pieces.values()),
        "synCleanTwins": good.twins,
        "synCleanRead": sum((read & labels).values()),
        "synCleanOk": sum(1 for r in good.numbers if r["status"] == "ok"),
        "synCleanFlagged": len(good.flagged()),
        "synFlaws": len(results),
        "synFlawsCaught": sum(r["reported"] == "yes" for r in results),
        "synFlawsFixed": sum(r["fixed"] == "yes" for r in results),
        "synFlawedOk": sum(1 for r in bad.numbers if r["status"] == "ok"),
        "synFlawedFlagged": len(bad.flagged()),
    }
    for method, scores in bench_means(args.bench).items():
        name = BENCH_METHODS[method]
        macros[f"bench{name}Closed"] = f"{scores.get('F1_closed', 0):.2f}"
        macros[f"bench{name}FoldFone"] = f"{scores.get('F3_macro_f1', 0):.2f}"
    lines = ["% Generated by bench/numbers.py (make obj) from a synthetic template",
             "% and bench/results.csv. Do not edit by hand."]
    lines += [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in macros.items()]
    args.out.write_text("\n".join(lines) + "\n")
    print(f"{macros['synFlawsCaught']} of {macros['synFlaws']} faults reported "
          f"({macros['synFlawsFixed']} fixed without asking); clean template: {macros['synCleanOk']} of "
          f"{macros['synNumbers']} numbers pair cleanly. Wrote {args.out}")


if __name__ == "__main__":
    main()
