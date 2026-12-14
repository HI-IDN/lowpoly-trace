"""Harder toads for the round trip: planted faults and an artificial scan.

Writes three folders under --out, each with a PDF and its YAML (and faults.csv where faults
are planted), ready to trace with `make CONFIG=<out>/<name>/<name>.yaml`:

    toad-scan          the clean template, printed and scanned, then cleaned up
    toad-faults        the bench's faults, plus a number that exists nowhere and a fake tab
    toad-faults-scan   both

    python -m bench.variants --out bench/toad-variants
"""

from __future__ import annotations

import argparse
import copy
import csv
import io
import math
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter
from shapely.geometry import Polygon

from .objtemplate import FAULTS, Flaws, ObjTemplate, page_svg, write_pdf, write_yaml


def rasters(pdf: Path, folder: str) -> list[Path]:
    """The PDF's pages as 300 dpi grey PNGs."""
    subprocess.run(["pdftoppm", "-r", "300", "-gray", "-png", str(pdf), f"{folder}/p"], check=True)
    return sorted(Path(folder).glob("p-*.png"))


def save_pdf(images: list, path: Path) -> None:
    images[0].save(path, "PDF", resolution=300.0, save_all=True, append_images=images[1:])


def scan(source: Path, target: Path, seed: int = 7) -> None:
    """The PDF as a scanner would give it back: skewed, uneven grey paper, blur, noise, JPEG."""
    rng = np.random.default_rng(seed)
    with tempfile.TemporaryDirectory() as folder:
        pages = []
        for file in rasters(source, folder):
            image = Image.open(file).convert("L")
            image = image.rotate(float(rng.uniform(-0.6, 0.6)), resample=Image.BICUBIC, fillcolor=255)
            grey = np.asarray(image, np.float32)
            h, w = grey.shape
            yy, xx = np.mgrid[0:h, 0:w]
            grey = grey * (0.93 + 0.05 * (xx / w) * float(rng.uniform(0.5, 1)) + 0.02 * (yy / h))
            image = Image.fromarray(np.clip(grey, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.7))
            grey = np.asarray(image, np.float32) + rng.normal(0, 6, (h, w))
            buffer = io.BytesIO()
            Image.fromarray(np.clip(grey, 0, 255).astype(np.uint8)).save(buffer, "JPEG", quality=75)
            pages.append(Image.open(io.BytesIO(buffer.getvalue())).convert("L"))
        save_pdf(pages, target)


def clean(source: Path, target: Path) -> None:
    """Flatten the paper to white and drop speckle, keeping grey: the trace tells black numbers
    from grey lines, so a pure black-and-white page reads every dash as a digit."""
    with tempfile.TemporaryDirectory() as folder:
        pages = []
        for file in rasters(source, folder):
            grey = cv2.imread(str(file), cv2.IMREAD_GRAYSCALE).astype(np.float32)
            paper = cv2.GaussianBlur(grey, (0, 0), 25)
            flat = np.clip(255 * grey / np.maximum(paper, 1), 0, 255).astype(np.uint8)
            flat = cv2.medianBlur(flat, 3)
            flat[flat > 215] = 255
            pages.append(Image.fromarray(flat))
        save_pdf(pages, target)


def planted(template: ObjTemplate, pages: list):
    """A flawed copy of the pages and the list of what was planted."""
    names = template.piece_names
    # --- the bench's own five faults, on the largest pieces ---------------------------------
    plan = template.flaw_plan(list(FAULTS))
    flawed = Flaws(copy.deepcopy(pages), names, plan).apply()
    fpages, rows = flawed.pages, flawed.rows
    used = {part for _, part, _ in plan}
    by_id = {p.id: (pg, p) for pg in fpages for p in pg.pieces}
    order = [pid for pid, n in sorted(names.items(), key=lambda kv: -len(template.pieces[kv[1]])) if n not in used]
    taken = {l.text for pg in fpages for p in pg.pieces for l in p.labels}

    # --- a number that matches nothing ------------------------------------------------------
    pg, piece = by_id[order[0]]
    i = next(k for k, e in enumerate(piece.edges) if not e.tab)
    lab = next(l for l in piece.labels if l.text == piece.edges[i].label)
    orphan = next(str(n) for n in range(900, 1000) if str(n) not in taken)
    rows.append(dict(flaw="orphan-number", page=pg.page, piece=piece.id, part=names[piece.id],
                     x_mm=round(lab.center[0], 1), y_mm=round(lab.center[1], 1), numbers=f"{lab.text} {orphan}",
                     detail="an edge printed with a number that exists nowhere"))
    lab.text = orphan

    # --- a fake tab: a tab on a plain edge whose partner already carries the tab ------------
    def fits(pg, piece, poly):
        if not Polygon([(0, 0), (pg.width_mm, 0), (pg.width_mm, pg.height_mm), (0, pg.height_mm)]).buffer(-5).contains(poly):
            return False
        return all(Polygon(q.outline).buffer(1).intersection(poly).area < 1e-6 for q in pg.pieces if q is not piece)

    done = False
    for pid in order[1:]:
        pg, piece = by_id[pid]
        ring = [tuple(p) for p in piece.outline]
        centre = np.mean(ring, axis=0)
        for e in piece.edges:
            if e.tab:
                continue
            a, b = tuple(e.a), tuple(e.b)
            n_ring = len(ring)
            k = next((j for j in range(n_ring) if ring[j] == a and ring[(j + 1) % n_ring] == b), None)
            rev = False
            if k is None:
                k = next((j for j in range(n_ring) if ring[j] == b and ring[(j + 1) % n_ring] == a), None)
                rev = True
            if k is None:
                continue
            L = math.dist(a, b)
            if L < 25:
                continue
            u = (np.asarray(b) - a) / L
            nrm = np.array([-u[1], u[0]])
            if (centre - a) @ nrm > 0:
                nrm = -nrm
            h, inset = 6.0, 7.0
            c, d = tuple(np.asarray(b) + nrm * h - u * inset), tuple(np.asarray(a) + nrm * h + u * inset)
            tab = Polygon([a, b, c, d])
            if not fits(pg, piece, tab) or Polygon(ring).buffer(-0.01).intersection(tab).area > 1e-6:
                continue
            extra = [d, c] if not rev else [c, d]     # walk from ring[k] to ring[k+1] around the tab (d is a's side)
            piece.outline = ring[:k + 1] + extra + ring[k + 1:]
            piece.folds.append((a, b))
            e.tab = True
            rows.append(dict(flaw="fake-tab", page=pg.page, piece=piece.id, part=names[piece.id],
                             x_mm=round((a[0] + b[0]) / 2, 1), y_mm=round((a[1] + b[1]) / 2, 1), numbers=e.label,
                             detail="a glue tab on an edge whose partner already has the tab"))
            done = True
            break
        if done:
            break
    if not done:
        raise ValueError("no edge fits a fake tab")

    return flawed, fpages, rows


def write(obj: Path, out: Path) -> None:
    """The three variants; the template settings match `make toad`."""
    template = ObjTemplate(obj, "toad", size_mm=363, mirror=True)
    pages = template.build()
    mountains = template.mountain_folds
    flawed, fpages, rows = planted(template, pages)

    def variant(name, pgs, note, solid=frozenset(), faint=frozenset(), scanned=False, faults=()):
        folder = out / name
        folder.mkdir(parents=True, exist_ok=True)
        pdf = folder / f"{name}.pdf"
        vector = folder / f"{name}-vector.pdf" if scanned else pdf
        write_pdf([page_svg(p, mountains, solid, faint) for p in pgs], vector)
        if scanned:
            raw = folder / f"{name}-raw-scan.pdf"
            scan(vector, raw)
            clean(raw, pdf)         # the trace reads the cleaned scan
        write_yaml(folder / f"{name}.yaml", name, pgs, note)
        if faults:
            with (folder / "faults.csv").open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(faults[0]))
                writer.writeheader()
                writer.writerows(faults)
        print(f"Wrote {folder}")

    variant("toad-scan", pages, "Toad template, printed and scanned", scanned=True)
    variant("toad-faults", fpages, "Toad template with planted faults (faults.csv)",
            flawed.solid_folds, flawed.faint_labels, faults=rows)
    variant("toad-faults-scan", fpages, "Toad template with planted faults (faults.csv), printed and scanned",
            flawed.solid_folds, flawed.faint_labels, scanned=True, faults=rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--obj", type=Path, default=Path("bench/toad/toad.obj"))
    parser.add_argument("--out", type=Path, default=Path("bench/toad-variants"))
    args = parser.parse_args()
    write(args.obj, args.out)


if __name__ == "__main__":
    main()
