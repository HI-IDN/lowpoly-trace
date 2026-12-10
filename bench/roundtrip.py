"""Round trip of a model through its printed template: does the traced template fold back to it?

`make toad` prints the toad mask as a template PDF and as a deliberately mislabelled copy, and
traces both; lowpoly-fold folds each trace back into 3D (`fold3d.obj`). This compares the two
folded models with the original mesh: each is moved onto the original (a rigid fit, mirror
images allowed since the template is printed on the inside: principal axes, every sign flip,
then ICP), and the surfaces are sampled to measure how far apart they are, in mm. It writes a
table and front/side renders of all three to --out (by default bench/toad-roundtrip/):

    results.csv, results.md    one row per model: faces, fit, mean / RMS / 95 % / max distance
    <model>-front.png, <model>-side.png, roundtrip.png (all views side by side)

    python -m bench.roundtrip --original bench/toad/truth/toad.obj --colours bench/toad/toad.mtl \\
        --model clean=bench/toad/fold3d.obj --model mislabelled=bench/toad-flawed/fold3d.obj
"""

from __future__ import annotations

import argparse
import csv
from itertools import product
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

SAMPLES = 20000
VIEWS = {"front": (0.0, 0.0), "side": (90.0, 0.0)}      # (turn about up, tilt) in degrees; front looks at +z


def load_obj(path: Path, colours: dict[str, tuple] | None = None):
    """Vertices, triangles (polygons fan-split) and an RGB colour per triangle (from usemtl and
    the OBJ's own mtllib, else from colours, else grey)."""
    v, faces, mats, mat = [], [], [], None
    own: dict[str, tuple] = {}
    for line in path.read_text().splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == "v":
            v.append([float(x) for x in p[1:4]])
        elif p[0] == "usemtl":
            mat = " ".join(p[1:]).lower()
        elif p[0] == "mtllib" and (path.parent / " ".join(p[1:])).exists():
            own = read_mtl(path.parent / " ".join(p[1:]))
        elif p[0] == "f":
            idx = [int(q.split("/")[0]) for q in p[1:]]
            idx = [i - 1 if i > 0 else len(v) + i for i in idx]
            for i in range(1, len(idx) - 1):
                faces.append((idx[0], idx[i], idx[i + 1]))
                mats.append(mat)
    table = {**own, **(colours or {})}           # the original's colours win (fold3d.mtl is plain grey)
    rgb = [table.get(m, (0.8, 0.8, 0.8)) if m else (0.8, 0.8, 0.8) for m in mats]
    return np.array(v, float), np.array(faces, int), np.array(rgb, float)


def read_mtl(path: Path) -> dict[str, tuple]:
    out, name = {}, None
    for line in path.read_text().splitlines():
        p = line.split()
        if p and p[0] == "newmtl":
            name = " ".join(p[1:]).lower()
        elif p and p[0] == "Kd" and name:
            out[name] = tuple(float(x) for x in p[1:4])
    return out


def sample(v, f, n=SAMPLES, seed=0) -> np.ndarray:
    """Points spread evenly over the surface (area weighted)."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    rng = np.random.default_rng(seed)
    pick = rng.choice(len(f), size=n, p=area / area.sum())
    r1, r2 = rng.random(n), rng.random(n)
    s = np.sqrt(r1)
    return a[pick] * (1 - s)[:, None] + b[pick] * (s * (1 - r2))[:, None] + c[pick] * (s * r2)[:, None]


def fit(moving: np.ndarray, fixed: np.ndarray, iterations: int = 40):
    """Rotation (possibly a reflection) R and shift t with moving @ R.T + t close to fixed.
    Principal axes give the start; every sign flip is tried and refined by ICP."""
    def axes(p):
        c = p.mean(axis=0)
        _, _, vt = np.linalg.svd(p - c, full_matrices=False)
        return c, vt
    cm, am = axes(moving)
    cf, af = axes(fixed)
    tree = cKDTree(fixed)
    best = None
    for signs in product((1, -1), repeat=3):
        R = af.T @ np.diag(signs) @ am
        t = cf - cm @ R.T
        for _ in range(iterations):
            q = moving @ R.T + t
            _, j = tree.query(q)
            target = fixed[j]
            mc, tc = q.mean(axis=0), target.mean(axis=0)
            u, _, wt = np.linalg.svd((q - mc).T @ (target - tc))
            dR = (u @ wt).T
            if np.linalg.det(dR) < 0:                 # stay with the handedness of this start
                u[:, -1] *= -1
                dR = (u @ wt).T
            R, t = dR @ R, dR @ (t - mc) + tc
        d, _ = tree.query(moving @ R.T + t)
        rms = float(np.sqrt(np.mean(d ** 2)))
        if best is None or rms < best[0]:
            best = (rms, R, t)
    return best[1], best[2]


def distances(a_pts, b_pts) -> np.ndarray:
    """Symmetric: from each sample of a to b and from each of b to a."""
    da, _ = cKDTree(b_pts).query(a_pts)
    db, _ = cKDTree(a_pts).query(b_pts)
    return np.concatenate([da, db])


def render(v, f, rgb, view: str, path: Path, box) -> None:
    """Orthographic flat-shaded picture, painter's order, the same framing (box) for every model."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection
    turn, tilt = (np.radians(x) for x in VIEWS[view])
    ry = np.array([[np.cos(turn), 0, -np.sin(turn)], [0, 1, 0], [np.sin(turn), 0, np.cos(turn)]])
    rx = np.array([[1, 0, 0], [0, np.cos(tilt), -np.sin(tilt)], [0, np.sin(tilt), np.cos(tilt)]])
    p = (v - box[0]) @ (rx @ ry).T
    tri = p[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    light = np.array([-0.35, 0.5, 0.8]) / np.linalg.norm([-0.35, 0.5, 0.8])
    shade = 0.45 + 0.55 * np.abs(n @ light)
    order = np.argsort(tri[:, :, 2].mean(axis=1))
    fig = plt.figure(figsize=(3.2, 3.6), dpi=110)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.add_collection(PolyCollection(tri[order][:, :, :2], facecolors=np.clip(rgb[order] * shade[order, None], 0, 1),
                                     edgecolors=(0.1, 0.1, 0.1, 0.5), linewidths=0.3))
    r = box[1]
    ax.set_xlim(-r, r)
    ax.set_ylim(-r, r)
    ax.set_aspect("equal")
    ax.axis("off")
    fig.savefig(path, facecolor="white")
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--original", type=Path, required=True, help="the mesh the template was made from (mm)")
    ap.add_argument("--colours", type=Path, help="MTL with the original's material colours")
    ap.add_argument("--model", action="append", default=[], help="name=path/fold3d.obj, one per folded model")
    ap.add_argument("--out", type=Path, default=Path("bench/toad-roundtrip"))
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    colours = read_mtl(args.colours) if args.colours else {}
    v0, f0, c0 = load_obj(args.original, colours)
    p0 = sample(v0, f0)
    centre = (v0.min(axis=0) + v0.max(axis=0)) / 2
    box = (centre, 0.62 * float(np.ptp(v0, axis=0).max()))
    rows = [dict(model="original", faces=len(f0), fit="reference", mean_mm=0.0, rms_mm=0.0, p95_mm=0.0, max_mm=0.0,
                 size_mm=" x ".join(f"{x:.0f}" for x in np.ptp(v0, axis=0)))]
    shown = [("original", v0, f0, c0)]
    for spec in args.model:
        name, path = spec.split("=", 1)
        path = Path(path)
        if not path.exists():
            rows.append(dict(model=name, faces=0, fit="not folded", mean_mm="", rms_mm="", p95_mm="", max_mm="", size_mm=""))
            continue
        v, f, c = load_obj(path, colours)
        R, t = fit(sample(v, f, seed=1), p0)
        v = v @ R.T + t
        d = distances(sample(v, f, seed=2), p0)
        rows.append(dict(model=name, faces=len(f), fit="mirror image" if np.linalg.det(R) < 0 else "rigid",
                         mean_mm=round(float(d.mean()), 2), rms_mm=round(float(np.sqrt(np.mean(d ** 2))), 2),
                         p95_mm=round(float(np.percentile(d, 95)), 2), max_mm=round(float(d.max()), 2),
                         size_mm=" x ".join(f"{x:.0f}" for x in np.ptp(v, axis=0))))
        shown.append((name, v, f, c))
    with (args.out / "results.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    head = "| model | faces | fit | mean (mm) | RMS (mm) | 95 % (mm) | max (mm) | size (mm) |"
    lines = [head, "|" + "---|" * 8]
    lines += [f"| {r['model']} | {r['faces']} | {r['fit']} | {r['mean_mm']} | {r['rms_mm']} | {r['p95_mm']} | "
              f"{r['max_mm']} | {r['size_mm']} |" for r in rows]
    (args.out / "results.md").write_text("\n".join(lines) + "\n")
    for name, v, f, c in shown:
        for view in VIEWS:
            render(v, f, c, view, args.out / f"{name}-{view}.png", box)
    _grid(args.out, [s[0] for s in shown])
    print("\n".join(lines))


def _grid(out: Path, names: list[str]) -> None:
    """All renders in one picture: a column per model, a row per view."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(len(VIEWS), len(names), figsize=(3.2 * len(names), 3.6 * len(VIEWS)), dpi=110,
                             squeeze=False)
    for j, name in enumerate(names):
        for i, view in enumerate(VIEWS):
            ax = axes[i][j]
            ax.imshow(plt.imread(out / f"{name}-{view}.png"))
            ax.axis("off")
            if i == 0:
                ax.set_title(name)
    fig.tight_layout()
    fig.savefig(out / "roundtrip.png", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()
