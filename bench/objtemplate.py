"""Papercraft template PDFs from any OBJ, plus a deliberately flawed copy to test the reader.

Faces are grouped by `usemtl` (one cardstock each) and unfolded breadth first into pieces of at
most --max-faces that fit an A4 page; every cut edge gets a number printed twice and one glue tab.
Pages are drawn the way the reader expects real templates: grey solid cuts, grey dashed valley and
dash-dot mountain folds (seen from the printed inside), black edge numbers next to their line.
With --faults the same pages are printed again with deliberate faults (FAULTS), listed with page
and position in flaws.csv; bench/numbers.py scores which ones the pipeline reports.

Materials of the same colour (`Kd` in the OBJ's mtllib) share one cardstock. --mirror cuts the
model the same way on both sides of the plane x = mid (the left pieces are mirror twins of the
right ones; pieces on the plane are their own mirror). --print draws a template to cut and fold
rather than to test the reader: black lines (the same dashed valleys and dash-dot mountains), a
header with the card colour and a 50 mm scale bar, one SVG per page in svg/. The reader takes
black for number ink, so --print writes no reader YAML and no flawed copy.

Fold lines use Bowser's dash lengths (FOLD_STYLE), the usual Pepakura look the reader was tuned
on; the YAML says so under folds: style.

    python -m bench.objtemplate --obj model.obj --faults numbers     # data/model/, data/model-flawed/
    python -m bench.objtemplate --obj toad.obj --size-mm 363 --mirror --print --max-faces 30
"""

from __future__ import annotations

import argparse
import copy
import csv
import io
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.signal import fftconvolve
from shapely import affinity
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .model import Page
from .synth import A4, GAP, MARGIN, Solid, Style, TemplateGenerator, Unfolder

LINE_GREY = "#808080"               # cut and fold lines grey, numbers black (detect.py)
PACK_MM = 1.0                       # raster cell for packing pieces onto pages
HEADER_MM = 12.0                    # --print: strip above the pieces for title, card and scale bar


class ObjMesh(Solid):
    """Triangles of a Wavefront OBJ (polygons fan-split), scaled so the longest side of its box
    is size_mm; one material per face from `usemtl` (default "white"). Faces should wind
    counter-clockwise seen from outside, as OBJ files do; that decides mountain or valley."""

    def __init__(self, path: Path, size_mm: float):
        v, faces, mats, material = [], [], [], "white"
        self.colour: dict[str, tuple[float, float, float]] = {}     # material -> Kd, from the mtllib
        for line in path.read_text().splitlines():
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "mtllib" and (path.parent / " ".join(parts[1:])).exists():
                self._read_mtl(path.parent / " ".join(parts[1:]))
            elif parts[0] == "v":
                v.append([float(x) for x in parts[1:4]])
            elif parts[0] == "usemtl":
                material = parts[1].lower()
            elif parts[0] == "f":
                idx = [int(q.split("/")[0]) for q in parts[1:]]
                idx = [i - 1 if i > 0 else len(v) + i for i in idx]
                for i in range(1, len(idx) - 1):
                    faces.append((idx[0], idx[i], idx[i + 1]))
                    mats.append(material)
        v = np.array(v)
        v -= v.min(axis=0)
        self.v = v * (size_mm / float(np.ptp(v, axis=0).max()))
        self.part = [(m, 0) for m in mats]
        self._index(faces)

    def _read_mtl(self, path: Path) -> None:
        name = None
        for line in path.read_text().splitlines():
            parts = line.split()
            if parts and parts[0] == "newmtl":
                name = " ".join(parts[1:]).lower()
            elif parts and parts[0] == "Kd" and name:
                self.colour[name] = tuple(float(x) for x in parts[1:4])

    def mirror(self, tol: float = 1e-3) -> tuple[dict[int, int], dict[int, int]]:
        """Vertex and face maps of the reflection x -> mid - x, mid half way across the box.
        Raises ValueError when the mesh is not symmetric to within tol (mm)."""
        mid = (self.v[:, 0].min() + self.v[:, 0].max()) / 2
        flipped = self.v * [-1, 1, 1] + [2 * mid, 0, 0]
        mv = {}
        for i, p in enumerate(flipped):
            d = np.linalg.norm(self.v - p, axis=1)
            j = int(np.argmin(d))
            if d[j] > tol:
                raise ValueError(f"--mirror: vertex {i + 1} has no mirror image within {tol} mm")
            mv[i] = j
        index = {frozenset(f): n for n, f in enumerate(self.faces)}
        mf = {}
        for n, f in enumerate(self.faces):
            m = index.get(frozenset(mv[v] for v in f))
            if m is None:
                raise ValueError(f"--mirror: face {n + 1} has no mirror image")
            mf[n] = m
        self.mid = mid
        return mv, mf

    def outward(self, f: int) -> np.ndarray:
        a, b, c = (self.v[i] for i in self.faces[f])
        n = np.cross(b - a, c - a)
        return n / np.linalg.norm(n)

    def convex(self, f: int, g: int, key: tuple[int, int]) -> bool:
        k = next(v for v in self.faces[g] if v not in key)
        return float(self.outward(f) @ (self.v[k] - self.v[key[0]])) < 0


class ObjTemplate(TemplateGenerator):
    """A template from an OBJ: per material, faces unfolded breadth first into nets of at most
    max_faces that fit A4, each cardstock packed onto its own pages."""

    def __init__(self, path: Path, name: str, size_mm: float = 250.0, max_faces: int = 10, seed: int = 1,
                 mirror: bool = False, printing: bool = False):
        self.name = name
        self.rng = random.Random(seed)
        self.style = Style(cut_mm=0.3, fold_mm=0.25, dash=FOLD_DASHES["dashed"], label_mm=2.5)
        self.printing = printing
        self.header_mm = HEADER_MM if printing else 0.0
        self.solid = ObjMesh(path, size_mm)
        self.unfolder = Unfolder(self.solid, 1.0, self.rng, max_faces=max_faces)
        self.unfolder.limit = (self.unfolder.limit[0], self.unfolder.limit[1] - self.header_mm)
        # one cardstock per colour: materials with the same Kd share the first one's card
        by_colour, self.card = {}, {}
        for m in dict.fromkeys(m for m, _ in self.solid.part):
            c = self.solid.colour.get(m)
            self.card[m] = by_colour.setdefault(c, m) if c is not None else m
        self.solid.part = [(self.card[m], k) for m, k in self.solid.part]
        materials = list(dict.fromkeys(m for m, _ in self.solid.part))
        self.MATERIAL_ORDER = tuple(materials)
        self.MATERIALS = {m: m for m in materials}
        self.mv, self.mf = self.solid.mirror() if mirror else ({}, {})
        self.apart: set[tuple[int, int]] = set()
        self._unfold()

    def _unfold(self) -> None:
        mirror, apart = bool(self.mv), self.apart
        self.pieces, self._nets, self.twin = {}, {}, {}
        for material in self.MATERIAL_ORDER:
            faces = [f for f, (m, _) in enumerate(self.solid.part) if m == material]
            if not mirror:
                for i, net in enumerate(self.unfolder.nets(faces, apart)):
                    self._add(f"{material}-{i + 1}", net)
                continue
            # Faces on the plane only join each other across edges that cross it, so their nets
            # are symmetric; the right side is unfolded and the left side is its mirror image.
            centre = [f for f in faces if self.mf[f] == f]
            right = [f for f in faces if self.mf[f] != f and self._side(f) > 0]
            n = 0
            for net in self.unfolder.nets(centre, apart):
                n += 1
                self._add(f"{material}-{n}", net)
            for net in self.unfolder.nets(right, apart):
                n += 1
                self._add(f"{material}-{n}r", net)
                self._add(f"{material}-{n}l", self._mirror_net(net))
                self.twin[f"{material}-{n}r"], self.twin[f"{material}-{n}l"] = f"{material}-{n}l", f"{material}-{n}r"

    def _add(self, name, net) -> None:
        self.pieces[name] = list(net[0])
        self._nets[name] = net

    def _side(self, f: int) -> float:
        return float(np.mean([self.solid.v[v][0] for v in self.solid.faces[f]]) - self.solid.mid)

    def _mirror_net(self, net):
        placement, joined = net
        mv, mf = self.mv, self.mf
        flipped = {mf[f]: {mv[v]: np.array([-p[0], p[1]]) for v, p in pos.items()} for f, pos in placement.items()}
        return flipped, [(mf[f], mf[g], tuple(sorted(mv[v] for v in key))) for f, g, key in joined]

    def material(self, piece: str) -> str:
        return piece.rsplit("-", 1)[0]

    def flaw_plan(self, kinds: list[str]) -> list[tuple[str, str, str]]:
        """Each requested fault on its own piece, largest pieces first."""
        order = sorted(self.pieces, key=lambda n: -len(self.pieces[n]))
        if len(order) < len(kinds) + 1:
            raise ValueError(f"{len(order)} pieces: too few for {len(kinds)} faults and a number to borrow")
        return [(kind, order[i], FAULTS[kind]) for i, kind in enumerate(kinds)]

    def _layout(self, shapes):
        return self._pages(shapes, self._placements(shapes))

    def build(self) -> list[Page]:
        """Pages; where a seam inside one piece got no tab, its faces are kept apart and the
        model unfolded again (a few rounds), so every cut edge can be glued."""
        for _ in range(4):
            pages = self._build()
            new = {k for k in self._untabbed_keys if k not in self.apart}
            if not new:
                break
            if self.mv:
                new |= {tuple(sorted(self.mv[v] for v in k)) for k in new}
            self.apart |= new
            self._unfold()
        return pages

    def _build(self) -> list[Page]:
        s = self.solid
        nets = self._nets
        names = list(self.pieces)
        tree = {key for _, joined in nets.values() for _, _, key in joined}
        where: dict[tuple[int, int], list[tuple[str, int]]] = {}
        for name in names:
            for f in nets[name][0]:
                for _, key in s.neighbours(f):
                    if key not in tree:
                        where.setdefault(key, []).append((name, f))
        # two-digit numbers like real templates, more digits when there are too many edges for that
        numbers = self.rng.sample(range(10, 100 if len(where) <= 90 else 10 + 2 * len(where)), len(where))
        shapes = {}
        for name in names:
            placement, joined = nets[name]
            tris = [Polygon([placement[f][v] for v in s.faces[f]]) for f in placement]
            folds = [tuple(map(tuple, (placement[f][k[0]], placement[f][k[1]]))) for f, _, k in joined]
            shapes[name] = {"tris": tris, "body": unary_union(tris), "folds": folds, "tabs": [], "cuts": [],
                            # The printed side is the inside: a fold that bulges out is a valley
                            # there (dashed), one that dips in a mountain (dash-dot). Tabs are valleys.
                            "mountains": {i for i, (f, g, k) in enumerate(joined) if not s.convex(f, g, k)}}
        tab_face: dict[tuple[int, int], int] = {}
        self.untabbed: list[str] = []
        self._untabbed_keys: list[tuple[int, int]] = []
        for (key, copies), number in zip(sorted(where.items()), numbers):
            sides = []
            for name, f in copies:
                pos = nets[name][0][f]
                k = next(v for v in s.faces[f] if v not in key)
                sides.append((name, f, pos[key[0]], pos[key[1]], pos[k]))
            first = 0
            if self.mv:     # the twin seam's tab, if it has one, decides: same side, mirrored
                twin = tab_face.get(tuple(sorted(self.mv[v] for v in key)))
                if twin is not None and len(sides) == 2 and sides[1][1] == self.mf[twin]:
                    first = 1
            tab_side = self._tab_side(shapes, sides, first)
            if tab_side is None and len(sides) == 2:
                self.untabbed.append(str(number))
                self._untabbed_keys.append(key)
            elif tab_side is not None:
                tab_face[key] = sides[tab_side][1]
            for idx, (name, f, a, b, inner) in enumerate(sides):
                shapes[name]["cuts"].append(dict(a=tuple(a), b=tuple(b), inner=inner, label=str(number),
                                                 tab=idx == tab_side, partner=None))
        pages: list[Page] = []
        self.piece_names: dict[str, str] = {}
        self.mountain_folds: set[tuple[str, int]] = set()
        for material in self.MATERIAL_ORDER:
            group = [n for n in names if self.material(n) == material]
            laid = self._layout([shapes[n] for n in group])
            for page in laid:
                page.page = len(pages) + 1
                page.style = {**page.style, "material": material}
                for piece in page.pieces:
                    name = group[int(piece.id[1:]) - 1]
                    piece.id = f"P{len(self.piece_names) + 1:02d}"
                    self.piece_names[piece.id] = name
                    self.mountain_folds |= {(piece.id, i) for i in shapes[name]["mountains"]}
                    for i, e in enumerate(piece.edges):
                        e.id = f"{piece.id}:E{i + 1:02d}"
                pages.append(page)
        by_label: dict[str, list] = {}
        for page in pages:
            for piece in page.pieces:
                for e in piece.edges:
                    by_label.setdefault(e.label, []).append(e)
        for pair in by_label.values():
            pair[0].matches, pair[1].matches = pair[1].id, pair[0].id
        return pages

    def _placements(self, shapes):
        """Fewer pages than shelf packing: each net, largest first, goes to the first page and
        the highest place where it fits, trying every 10 degrees. Outlines are rasterised at
        PACK_MM and kept GAP apart; a page keeps MARGIN free, and the reader's footer strip."""
        k = 1 / PACK_MM
        width, height = round((A4[0] - 2 * MARGIN) * k), round((A4[1] - 2 * MARGIN - self.header_mm) * k)
        outlines = [unary_union([s["body"], *s["tabs"]]) for s in shapes]
        order = sorted(range(len(shapes)), key=lambda n: -outlines[n].area)
        pages: list[list] = []
        free: list[np.ndarray] = []                     # occupied cells per page
        for n in order:
            best = None
            for angle in range(0, 360, 10):
                shape = affinity.rotate(outlines[n], -angle, origin=(0, 0))
                minx, miny, _, _ = shape.bounds
                mask = _raster(affinity.translate(shape.buffer(GAP / 2), -minx + GAP / 2, -miny + GAP / 2), k)
                if mask.shape[0] > height + GAP * k or mask.shape[1] > width + GAP * k:
                    continue
                for p, used in enumerate(free + [np.zeros((height + round(GAP * k), width + round(GAP * k)), bool)]):
                    spot = _first_fit(used, mask)
                    if spot is not None:
                        y, x = spot
                        key = (p, y + mask.shape[0], x)
                        if best is None or key < best[0]:
                            best = (key, p, angle, mask, y, x, minx, miny)
                        break
            if best is None:
                raise ValueError(f"net {n} does not fit on a page")
            _, p, angle, mask, y, x, minx, miny = best
            if p == len(free):
                free.append(np.zeros((height + round(GAP * k), width + round(GAP * k)), bool))
                pages.append([])
            free[p][y:y + mask.shape[0], x:x + mask.shape[1]] |= mask
            # Cell 0 is MARGIN - GAP/2 on the page; the outline starts GAP/2 into its mask.
            pages[p].append((n, angle, MARGIN + x / k - minx, MARGIN + self.header_mm + y / k - miny))
        return pages

    def _label(self, a, b, inner, text):
        """Like synth's, but closer to its line (as printed templates do): the glyphs end
        0.6 mm inside the edge, well within the reader's 3 mm reach."""
        label = super()._label(a, b, inner, text)
        a, b, c = map(np.asarray, (a, b, label.center))
        mid = (a + b) / 2
        n = (c - mid) / np.linalg.norm(c - mid)
        centre = mid + n * (0.5 * label.height + 0.6)
        label.center = (round(float(centre[0]), 4), round(float(centre[1]), 4))
        return label

    @staticmethod
    def piece_name_of(group, piece) -> str:
        """Name of a just-laid-out piece (ids are still P01.. in group order)."""
        return group[int(piece.id[1:]) - 1]

    def _tab_side(self, shapes, sides, first: int = 0) -> int | None:
        """Tab on the first copy, or the other if it would overlap; narrower if neither fits."""
        for height in (6.0, 4.0, 2.5):          # a narrower tab where a full one would overlap
            for idx in (first, 1 - first):
                name, f, a, b, inner = sides[idx]
                tab = self._tab_h(a, b, inner, height)
                sh = shapes[name]
                if tab.intersection(sh["body"]).area > 1e-6 or any(tab.intersection(t).area > 1e-6 for t in sh["tabs"]):
                    continue
                sh["tabs"].append(tab)
                sh["folds"].append((tuple(a), tuple(b)))
                return idx
        # A seam inside one piece (around a cone tip) closes a gap that narrows to nothing at the
        # shared corner: a triangular tab, widest at the open end, fits there.
        (n0, _, a0, b0, i0), (n1, _, a1, b1, _) = sides
        shared = [p for p in (a0, b0) if any(np.allclose(p, q) for q in (a1, b1))]
        if n0 == n1 and shared:
            tip = np.asarray(shared[0])
            end = np.asarray(b0 if np.allclose(tip, a0) else a0)
            u = (end - tip) / np.linalg.norm(end - tip)
            n = np.array([-u[1], u[0]])
            if (np.asarray(i0) - tip) @ n > 0:
                n = -n
            sh = shapes[n0]
            for height in (6.0, 4.0, 2.5):
                tab = Polygon([tip, end, end + n * height - u * height])
                if tab.intersection(sh["body"]).area < 1e-6:
                    sh["tabs"].append(tab)
                    sh["folds"].append((tuple(a0), tuple(b0)))
                    return 0
        return None

    @staticmethod
    def _tab_h(a, b, inner, height) -> Polygon:
        a, b = np.asarray(a), np.asarray(b)
        length = np.linalg.norm(b - a)
        u = (b - a) / length
        n = np.array([-u[1], u[0]])
        if (np.asarray(inner) - a) @ n > 0:
            n = -n
        h = min(height, 0.3 * length)
        inset = min(1.2 * h, 0.3 * length)     # tapered ends, so a tab at a narrow gap clears its neighbour
        return Polygon([a, b, b + n * h - u * inset, a + n * h + u * inset])


def _raster(shape, k: float) -> np.ndarray:
    """Boolean cells covered by a polygon whose bounds start at the origin."""
    _, _, maxx, maxy = shape.bounds
    img = Image.new("1", (int(math.ceil(maxx * k)) + 1, int(math.ceil(maxy * k)) + 1), 0)
    ImageDraw.Draw(img).polygon([(x * k, y * k) for x, y in shape.exterior.coords], fill=1, outline=1)
    return np.asarray(img, bool)


def _first_fit(used: np.ndarray, mask: np.ndarray):
    """Topmost, then leftmost (row, col) where mask fits inside used without overlap."""
    h, w = mask.shape
    if h > used.shape[0] or w > used.shape[1]:
        return None
    overlap = fftconvolve(used.astype(float), mask[::-1, ::-1].astype(float), mode="valid")
    rows, cols = np.nonzero(overlap < 0.5)
    if not len(rows):
        return None
    i = np.lexsort((cols, rows))[0]
    return int(rows[i]), int(cols[i])


# Fault kinds and what each does; flaw_plan puts each on its own piece.
FAULTS = {
    "fold-as-cut": "a fold printed as a solid cut line",
    "seam-gap": "one corner moved 2.5 mm, so its seam no longer closes",
    "duplicate-number": "an edge printed with another pair's number",
    "missing-number": "an edge number left out",
    "illegible-number": "an edge number printed 1 mm high in light grey",
}
NUMBER_FAULTS = ["duplicate-number", "missing-number", "illegible-number"]


class Flaws:
    """Applies a fault plan [(kind, piece name, detail)] to a copy of the pages and remembers
    where each fault is for scoring."""

    def __init__(self, pages: list[Page], names: dict[str, str], plan):
        self.plan = plan
        self.pages = copy.deepcopy(pages)
        self.names = names
        self.solid_folds: set[tuple[str, int]] = set()
        self.faint_labels: set[tuple[str, int]] = set()   # printed light grey, like line art
        self.rows: list[dict] = []

    def _find(self, name: str):
        for page in self.pages:
            for piece in page.pieces:
                if self.names[piece.id] == name:
                    return page, piece
        raise KeyError(name)

    def apply(self) -> "Flaws":
        for kind, name, what in self.plan:
            page, piece = self._find(name)
            at, numbers = getattr(self, "_" + kind.replace("-", "_"))(page, piece)
            self.rows.append(dict(flaw=kind, page=page.page, piece=piece.id, part=name, x_mm=round(at[0], 1),
                                  y_mm=round(at[1], 1), numbers=" ".join(numbers), detail=what))
        return self

    @staticmethod
    def _plain(piece):
        """Numbered edges, plain ones (no tab) first."""
        return sorted(range(len(piece.edges)), key=lambda i: piece.edges[i].tab)

    def _fold_as_cut(self, page, piece):
        i = 0                                    # the first folds are the net's own (not tab bases)
        self.solid_folds.add((piece.id, i))
        a, b = piece.folds[i]
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), []

    def _move(self, piece, point, step):
        centre = np.mean(piece.outline, axis=0)
        d = np.asarray(point) - centre
        new = tuple(np.round(np.asarray(point) + d / np.linalg.norm(d) * step, 4))
        same = lambda p: math.dist(p, point) < 1e-6
        piece.outline = [new if same(p) else p for p in piece.outline]
        piece.folds = [tuple(new if same(p) else p for p in f) for f in piece.folds]
        for e in piece.edges:
            e.a, e.b = (new if same(e.a) else e.a), (new if same(e.b) else e.b)
        return new

    def _corner(self, piece, step):
        e = piece.edges[self._plain(piece)[0]]
        touched = [x.label for x in piece.edges if e.b in (x.a, x.b)]
        return self._move(piece, e.b, step), touched

    def _seam_gap(self, page, piece):
        return self._corner(piece, 2.5)

    def _duplicate_number(self, page, piece):
        i = self._plain(piece)[1]
        # Borrow a number from a piece no other fault touches, so each fault keeps its own numbers.
        targets = {part for _, part, _ in self.plan}
        pool = [p for p in page.pieces if self.names[p.id] not in targets] or \
            [p for pg in self.pages for p in pg.pieces if self.names[p.id] not in targets]
        other = next(e.label for p in pool for e in p.edges)
        old = piece.labels[i].text
        piece.labels[i].text = other
        return piece.labels[i].center, [old, other]

    def _missing_number(self, page, piece):
        i = self._plain(piece)[0]
        label = piece.labels[i]
        text, label.text = label.text, ""
        return label.center, [text]

    def _illegible_number(self, page, piece):
        i = self._plain(piece)[0]
        piece.labels[i].height = 1.0
        self.faint_labels.add((piece.id, i))
        return piece.labels[i].center, [piece.labels[i].text]


# --- output ---------------------------------------------------------------------------------

# How folds are drawn, in mm: Bowser's template measured on its page 4 at 600 dpi (70 folds),
# dashed = valley and dash-dot = mountain seen from the printed side. Both the grey benchmark
# pages and --print use it, and write_yaml copies it into the YAML for the reader.
FOLD_STYLE = {"dashed": {"dash": 1.0, "gap": 1.3},
              "dash_dot": {"dash": 2.1, "gap": 1.3, "dot": 0.4}}
FOLD_DASHES = {"dashed": (FOLD_STYLE["dashed"]["dash"], FOLD_STYLE["dashed"]["gap"]),
               "dash_dot": tuple(FOLD_STYLE["dash_dot"][k] for k in ("dash", "gap", "dot", "gap"))}


def page_svg(page: Page, mountains=frozenset(), solid_folds=frozenset(), faint_labels=frozenset(),
             printing: dict | None = None) -> str:
    """The printed page: grey solid cuts, grey dashed valley and dash-dot mountain folds, black
    numbers (empty ones left out). With printing (title, pages, card, colour) a template to cut
    and fold instead: the same lines in black and a header with the card and a 50 mm bar."""
    def path(points, closed):
        d = "M " + " L ".join(f"{x:.3f} {y:.3f}" for x, y in points)
        return f'<path d="{d}{" Z" if closed else ""}"/>'
    st = page.style
    valley_dash, mountain_dash = (" ".join(f"{d:g}" for d in FOLD_DASHES[k]) for k in ("dashed", "dash_dot"))
    ink = "black" if printing else LINE_GREY
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{page.width_mm}mm" height="{page.height_mm}mm" '
           f'viewBox="0 0 {page.width_mm} {page.height_mm}" fill="none" stroke="{ink}">',
           f'<rect width="{page.width_mm}" height="{page.height_mm}" fill="white" stroke="none"/>']
    if printing:
        top, right = MARGIN, page.width_mm - MARGIN
        out.append(
            f'<g stroke="none" fill="black" font-family="DejaVu Sans">'
            f'<text x="{MARGIN}" y="{top + 3.5}" font-size="4.2" font-weight="bold">{printing["title"]} — page '
            f'{page.page} of {printing["pages"]} — print on {printing["card"]} card</text>'
            f'<text x="{MARGIN}" y="{top + 7.3}" font-size="2.5">Print at 100 % (not fit to page): the bar is 50 mm. '
            'Cut the solid lines. Fold on the printed side, which goes inside: dash-dot = mountain, dashed = valley.</text>'
            f'<text x="{MARGIN}" y="{top + 10.3}" font-size="2.5">Glue each tab to the edge with the same number. '
            'Left and right pieces are mirror twins.</text></g>'
            f'<path d="M {right - 50} {top + 2} H {right}" stroke-width="0.6"/>')
    for piece in page.pieces:
        cuts = [path(r, True) for r in [piece.outline, *piece.holes]]
        cuts += [path(f, False) for i, f in enumerate(piece.folds) if (piece.id, i) in solid_folds]
        folds = [path(f, False) for i, f in enumerate(piece.folds)
                 if (piece.id, i) not in solid_folds and (piece.id, i) not in mountains]
        dash_dot = [path(f, False) for i, f in enumerate(piece.folds)
                    if (piece.id, i) not in solid_folds and (piece.id, i) in mountains]
        if printing:
            out.append(f'<g id="{piece.id}"><g stroke-width="0.3" stroke-linejoin="round">{"".join(cuts)}</g>'
                       f'<g stroke-width="0.25" stroke-dasharray="{valley_dash}">{"".join(folds)}</g>'
                       f'<g stroke-width="0.25" stroke-dasharray="{mountain_dash}">{"".join(dash_dot)}</g>'
                       + _labels(piece, faint_labels) + "</g>")
            continue
        out.append(f'<g id="{piece.id}"><g stroke-width="{st["cut_mm"]}" stroke-linejoin="round">{"".join(cuts)}</g>'
                   f'<g stroke-width="{st["fold_mm"]}" stroke-dasharray="{valley_dash}">{"".join(folds)}</g>'
                   f'<g stroke-width="{st["fold_mm"]}" stroke-dasharray="{mountain_dash}">{"".join(dash_dot)}</g>'
                   + _labels(piece, faint_labels) + "</g>")
    out.append("</svg>")
    return "\n".join(out)


def _labels(piece, faint_labels) -> str:
    return '<g stroke="none" fill="black" font-family="DejaVu Sans">' + "".join(
        f'<text x="{l.center[0]:.3f}" y="{l.center[1]:.3f}" font-size="{l.height * 1.35:.2f}" '
        + ('fill="#b0b0b0" ' if (piece.id, i) in faint_labels else "")
        + 'text-anchor="middle" dominant-baseline="central" '
        f'transform="rotate({l.angle:.2f} {l.center[0]:.3f} {l.center[1]:.3f})">{l.text}</text>'
        for i, l in enumerate(piece.labels) if l.text) + "</g>"


def write_pdf(svgs: list[str], path: Path) -> None:
    import cairosvg
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for svg in svgs:
        for page in PdfReader(io.BytesIO(cairosvg.svg2pdf(bytestring=svg.encode()))).pages:
            writer.add_page(page)
    writer.add_metadata({"/Title": "Synthetic papercraft template", "/Author": "", "/Creator": "bench.objtemplate"})
    with path.open("wb") as fh:
        writer.write(fh)


def write_yaml(path: Path, project: str, pages: list[Page], note: str) -> None:
    by = {}
    for page in pages:
        by.setdefault(page.style["material"], []).append(page.page)
    lines = [f"project: {project}", "", f"# {note}", "# Generated by bench/objtemplate.py (make obj); edit the code, not this file.",
             "source:", f"  pdf: {project}.pdf", "  page_size: a4", "", "folds:", "  dash_dot: mountain", "  dashed: valley",
             "  style:                      # how the lines look, in mm",
             *(f"    {kind}: {{{', '.join(f'{k}: {v:g}' for k, v in FOLD_STYLE[kind].items())}}}"
               for kind in ("dashed", "dash_dot")), "",
             "output:", "  default_sheet: a4", "", "materials:"]
    for material, nums in by.items():
        lines += [f"  - id: {material}", f"    name: {material.capitalize()} cardstock", f"    pages: {nums}"]
    path.write_text("\n".join(lines) + "\n")


def generate(out: Path, template: "ObjTemplate", name: str, plan, note: str) -> None:
    """Write data/<name>/ (PDF, YAML, truth) and, when plan is not empty, data/<name>-flawed/."""
    pages = template.build()
    ids = {template.piece_names[pc.id]: pc.id for pg in pages for pc in pg.pieces}
    good_dir, bad_dir = out / name, out / f"{name}-flawed"
    (good_dir / "truth").mkdir(parents=True, exist_ok=True)      # the flawed copy shares this truth
    for stale in (good_dir / "truth").glob("page-*.json"):
        stale.unlink()
    for page in pages:
        page.to_json(good_dir / "truth" / f"page-{page.page:02d}.json")
    with (good_dir / "truth" / "pieces.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["piece", "part", "material", "twin", "faces"])
        for page in pages:
            for piece in page.pieces:
                part = template.piece_names[piece.id]
                w.writerow([piece.id, part, page.style["material"], ids.get(template.twin.get(part), ""),
                            len(template.pieces[part])])
    mountains = template.mountain_folds
    if template.printing:
        svgs = [page_svg(p, mountains, printing=dict(title=name, pages=len(pages), card=_card_text(template, p)))
                for p in pages]
        (good_dir / "svg").mkdir(exist_ok=True)
        for stale in (good_dir / "svg").glob("*.svg"):
            stale.unlink()
        for p, svg in zip(pages, svgs):
            (good_dir / "svg" / f"{name}-p{p.page:02d}.svg").write_text(svg, encoding="utf-8")
        try:
            write_pdf(svgs, good_dir / f"{name}.pdf")
        except ImportError:
            print("cairosvg is not installed: no PDF, the pages are in", good_dir / "svg")
    else:
        write_pdf([page_svg(p, mountains) for p in pages], good_dir / f"{name}.pdf")
        write_yaml(good_dir / f"{name}.yaml", name, pages, f"{note}, drawn correctly.")
    s = template.solid
    with (good_dir / "truth" / f"{name}.obj").open("w") as fh:
        fh.write(f"# {note} (bench/objtemplate.py), mm\n")
        fh.writelines(f"v {x:.3f} {y:.3f} {z:.3f}\n" for x, y, z in s.v)
        for f, (a, b, c) in enumerate(s.faces):            # material per face, like fold3d.obj
            fh.write(f"usemtl {template.MATERIALS[s.part[f][0]]}\nf {a + 1} {b + 1} {c + 1}\n")
    faults = ""
    if plan:
        flawed = Flaws(pages, template.piece_names, plan).apply()
        bad_dir.mkdir(parents=True, exist_ok=True)
        write_pdf([page_svg(p, mountains, flawed.solid_folds, flawed.faint_labels) for p in flawed.pages],
                  bad_dir / f"{name}-flawed.pdf")
        write_yaml(bad_dir / f"{name}-flawed.yaml", f"{name}-flawed", pages,
                   f"{note}, with deliberate template faults; ground truth in flaws.csv.")
        with (bad_dir / "flaws.csv").open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(flawed.rows[0]))
            w.writeheader()
            w.writerows(flawed.rows)
        faults = f"; {len(flawed.rows)} faults in {bad_dir}/flaws.csv"
    print(f"{len(pages)} pages, {len(template.pieces)} pieces, {len(s.faces)} faces{faults}")
    cards = {}
    for p in pages:
        cards[p.style["material"]] = cards.get(p.style["material"], 0) + 1
    print("pages per card:", ", ".join(f"{m} {n}" for m, n in cards.items()))
    if template.untabbed:
        print(f"warning: {len(template.untabbed)} cut edges without a glue tab:", " ".join(template.untabbed))


def _card_text(template: "ObjTemplate", page: Page) -> str:
    card = page.style["material"]
    kd = template.solid.colour.get(card)
    return card + (" (#" + "".join(f"{round(255 * c):02X}" for c in kd) + ")" if kd else "")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--obj", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=Path("data"))
    parser.add_argument("--name", help="model name for data/<name>/ (default: the OBJ's file name)")
    parser.add_argument("--size-mm", type=float, default=250.0, help="longest side of the OBJ's box")
    parser.add_argument("--max-faces", type=int, default=10, help="most faces per piece")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mirror", action="store_true", help="cut both sides of x = mid the same way (mirror twins)")
    parser.add_argument("--print", dest="printing", action="store_true",
                        help="a template to print and build: black lines, card header, SVG pages")
    parser.add_argument("--faults", default="", help="comma list for a flawed copy, from " + ", ".join(FAULTS)
                        + "; 'numbers' for " + ", ".join(NUMBER_FAULTS))
    args = parser.parse_args()
    name = args.name or args.obj.stem
    kinds = NUMBER_FAULTS if args.faults == "numbers" else [k for k in args.faults.split(",") if k]
    if args.printing and kinds:
        parser.error("--faults makes a copy for the reader, which does not read --print templates")
    template = ObjTemplate(args.obj, name, args.size_mm, args.max_faces, args.seed, args.mirror, args.printing)
    generate(args.out, template, name, template.flaw_plan(kinds) if kinds else [], f"Template from {args.obj.name}")


if __name__ == "__main__":
    main()
