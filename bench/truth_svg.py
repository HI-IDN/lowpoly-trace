"""The toad template as a perfect trace, written from the template's own geometry.

The review SVG, `edge-numbers.csv` and `mirror-mismatches.csv` that a flawless trace of
`make toad`'s clean PDF would give. Folding it shows what lowpoly-fold does when nothing was
misread; comparing a real trace with it (bench.svgdiff) shows what the trace got wrong.

    python -m bench.truth_svg --out bench/toad-truth
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import numpy as np

from lowpoly_trace import edges, model, symmetry

from .objtemplate import ObjTemplate, write_yaml

PAGE_STEP_MM = 230.0    # pages side by side in the review SVG, as the trace lays them out


def layouts(template: ObjTemplate, pages: list) -> list[model.PageLayout]:
    """The template's pages as the trace would have detected them, at 1 px = 1 mm."""
    mountains = template.mountain_folds
    found = []
    for page in pages:
        pieces = []
        for k, piece in enumerate(page.pieces, 1):
            folds = [model.Fold(a, b, model.FoldKind.MOUNTAIN if (piece.id, i) in mountains else model.FoldKind.VALLEY)
                     for i, (a, b) in enumerate(piece.folds)]
            labels, used = [], set()
            for edge in piece.edges:
                middle = (np.asarray(edge.a) + np.asarray(edge.b)) / 2
                near = [(np.linalg.norm(np.asarray(l.center) - middle), i) for i, l in enumerate(piece.labels)
                        if l.text == edge.label and i not in used]
                if not near:
                    continue
                i = min(near)[1]
                used.add(i)
                printed = piece.labels[i]
                labels.append(model.Label((0, 0, 1, 1), printed.center, printed.angle, 3.0, np.zeros((1, 1), np.uint8),
                                          text=edge.label, confident=True, conf=100.0, paired=True,
                                          edge=(edge.a, edge.b), tab=edge.tab))
            pieces.append(model.Piece(f"piece-{page.page:02d}-{k:02d}", page.style["material"], piece.outline,
                                      holes=piece.holes, folds=folds, labels=labels))
        found.append(model.PageLayout(page.page, page.style["material"], pieces))
    return found


def review_svg(found: list[model.PageLayout], sizes: list[tuple[float, float]]) -> str:
    """The parts of the review SVG that lowpoly-fold and bench.svgdiff read."""
    out = ['<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">']
    for layout, (width, height) in zip(found, sizes):
        out.append(f'<inkscape:page id="page-{layout.page:02d}" x="{(layout.page - 1) * PAGE_STEP_MM:.3f}" y="0.000" '
                   f'width="{width:g}" height="{height:g}"/>')
    for layout in found:
        left = (layout.page - 1) * PAGE_STEP_MM
        points = lambda line: " ".join(f"{x + left:.3f},{y:.3f}" for x, y in line)
        for piece in layout.pieces:
            out.append(f'<g id="{piece.id}" data-material="{piece.material}">')
            out.append(f'<g id="{piece.id}-cut">'
                       + "".join(f'<path d="M {points(ring)} Z"/>' for ring in [piece.outline, *piece.holes]) + "</g>")
            for kind in model.FoldKind:
                out.append(f'<g id="{piece.id}-{kind.value}">'
                           + "".join(f'<path d="M {points((f.a, f.b))}"/>' for f in piece.folds if f.kind == kind) + "</g>")
            out.append(f'<g id="{piece.id}-draw">' + "".join(
                f'<text x="{l.center[0] + left:.3f}" y="{l.center[1]:.3f}" '
                f'transform="rotate({l.angle:.2f})">{l.text}</text>' for l in piece.labels) + "</g></g>")
    out.append("</svg>")
    return "\n".join(out)


def write(obj: Path, out: Path, name: str = "toad", size_mm: float = 363.0, mirror: bool = True) -> Path:
    """Write <name>.svg, <name>.yaml and the two tables into `out`; the defaults match `make toad`."""
    template = ObjTemplate(obj, name, size_mm=size_mm, mirror=mirror)
    pages = template.build()
    found = layouts(template, pages)
    measured = [(layout, 1.0) for layout in found]
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{name}.svg").write_text(review_svg(found, [(p.width_mm, p.height_mm) for p in pages]), encoding="utf-8")
    table = edges.EdgeTable()
    for layout, mm in measured:
        table.add(layout, mm)
    table.write(out / "edge-numbers.csv")
    symmetry.Symmetry(measured).write(out / "mirror-mismatches.csv", table.records())
    made = obj.parent / f"{name}.yaml"      # the YAML `make toad` wrote, next to the mesh's truth copy
    if not made.is_file():
        made = obj.parent.parent / f"{name}.yaml"
    if made.is_file():
        shutil.copy(made, out / f"{name}.yaml")
    else:
        write_yaml(out / f"{name}.yaml", name, pages, "Perfect trace of the template (bench.truth_svg)")
    return out / f"{name}.svg"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--obj", type=Path, default=Path("bench/toad/toad.obj"))
    parser.add_argument("--out", type=Path, default=Path("bench/toad-truth"))
    args = parser.parse_args()
    print(f"Wrote {write(args.obj, args.out)}")


if __name__ == "__main__":
    main()
