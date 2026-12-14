# Fabrication-aware vectorization benchmark (paper 1)

Does a vectorization that looks right also cut and fold right? This folder scores existing
raster-to-vector methods two ways on papercraft templates with exact ground truth:
conventional visual metrics against the raster, and fabrication metrics against the vector
truth. Research plan and paper skeleton: `research/` in the project files; issues #7, #10
and #11 (label `paper-1`).

```sh
make bench          # synthetic templates, every method, bench/results.csv
make bench-report   # R summary: bench/summary/{methods,correlations}.csv, summary.md
```

## Stages

| module | what |
|---|---|
| `model.py` | ground truth (`Page` > `Piece` > outline, folds, edges with `matches`, labels; mm) and predictions (untyped or typed polylines) |
| `synth.py` | random low-poly solids unfolded into nets, glue tabs, numbered edge pairs, A4 pages; drawn at 600 dpi in a per-template line style, then degraded to the conditions `clean-300`, `scan-150` (blur, JPEG 75, noise), `poor-100` |
| `baselines.py` | A `A-contours` (Otsu, OpenCV contours, Douglas–Peucker), B `B-potrace` (Potrace via potracer), C `C-centerline` (Zhang–Suen thinning, chains, Douglas–Peucker) |
| `classify.py` | shared cut/fold classifier: solid ink under a segment is a cut, broken ink a fold; applied to every untyped method alike |
| `perturb.py` | ground truth as a method (`T-oracle`) and damaged copies: 2 % scale, 0.4 mm vertex jitter, outlines left open by 0.6 mm, folds typed as cuts |
| `metrics.py` | visual: raster IoU, chamfer and Hausdorff (mm), complexity; fabrication F1–F5 (below) |
| `analysis.R` | tidyverse summary and Spearman correlations, visual vs fabrication |

## Fabrication metrics

| id | metric | meaning |
|---|---|---|
| F1 | `F1_closed` | share of pieces with a closed cut contour matching the piece (IoU ≥ 0.8) |
| F2 | `F2_dim_mm`, `F2_dim_rel` | error of matched pieces' box sides |
| F3 | `F3_cut_*`, `F3_fold_*`, `F3_macro_f1` | per-class precision, recall, F1 at 0.5 mm |
| F4 | `F4_duplicate_contours`, `F4_extra_contours`, `F4_cut_paths_per_piece`, `F4_fragments_per_fold`, `F4_folds_missing` | cutting a piece twice, stray contours (numbers traced as cuts), broken outlines and folds |
| F5 | `F5_match_diff_mm`, `F5_match_over_0.5mm`, `F5_edge_length_err_mm`, `F5_pairs_unmeasurable` | length difference between the two copies of each glued edge, measured between predicted vertices near the true edge ends |
| F6 | `paths`, `nodes`, `controls`, `svg_bytes` | complexity (also the conventional complexity measure) |

Visual metrics use each method's raw output; fabrication metrics use it after the shared
classifier. Typed methods (the `T-` variants, later our own pipeline) skip the classifier.

## Template PDFs from any OBJ, with deliberate faults

`make obj OBJ=path/model.obj` (`bench/objtemplate.py`) turns a model of your own into a
template the reader can be tested on: faces are grouped by `usemtl` (one cardstock each),
unfolded into pieces of at most 10 faces that fit A4 (`--max-faces`), scaled so the longest side
is `SIZE_MM` (default 250), numbered and tabbed, packed at any 10 degree rotation, and printed
as `data/<name>/<name>.pdf` with the truth in `truth/`. Pages look like the templates the reader
expects: grey solid cuts, grey dashed valley and dash-dot mountain folds (seen from the printed
inside; faces should wind counter-clockwise from outside), black edge numbers next to their line.
The folds use Bowser's dash lengths (`FOLD_STYLE`: dashes 1.0 mm with 1.3 mm gaps; dash-dot
2.1 mm dashes and 0.4 mm dots, 1.3 mm apart), and the YAML describes them under `folds: style`.

Materials of the same colour (`Kd` in the OBJ's `mtllib`) share one cardstock. With `--mirror`
a model that is symmetric about the middle of its x range is cut the same way on both sides: the
right half is unfolded and the left pieces are its mirror twins (`twin` in `truth/pieces.csv`),
tabs mirrored too, except that a seam on the centre line has its one tab on the right piece.
Where a seam inside one piece has no room for a tab, its two faces are kept in different pieces
and the model is unfolded again, so every cut edge can be glued.

`--print` makes a template to build rather than to test the reader on: the same dashed valley
and dash-dot mountain folds in black (on the printed side, which goes inside), a header with the
page, the card to print it on and a 50 mm scale bar, and one SVG per page in `svg/`. The reader
takes black ink for numbers, so `--print` writes no reader YAML and no flawed copy, e.g.
`python -m bench.objtemplate --obj toad.obj --size-mm 363 --mirror --print --max-faces 30`.

`FAULTS=numbers` (the default) also writes `data/<name>-flawed/` with an edge printed with
another pair's number, a number left out and a number printed 1 mm high in light grey;
`fold-as-cut` and `seam-gap` can be added, comma separated. The pipeline runs on both, and
`bench/numbers.py` writes which faults it reported to `data/<name>-flawed/flaws-caught.csv` and
LaTeX macros to `numbers.tex`. A fault counts as reported when one of its numbers does not pair
up cleanly, a misread is suggested or fixed for it, a trace fault or mirror mismatch lies within
15 mm, or its page has the wrong piece count.

Keep models you may not share out of the repository.

The benchmark model is the toad: `make toad` (also run by `make reproduce`) runs the above on the
shipped mask, `bench/toad/toad.obj` with `toad.mtl`: a
fan-made low poly mushroom-head mask inspired by Toad from Super Mario, 256 faces, mirror-symmetric, five materials of four colours (hat top and
underside both white) and two eye openings, 363 mm tall. It is cut with `--mirror`, so the reader's
mirror check has real twins to compare. Only the model is in git; the template, its flawed copy and the traced output are made by `make toad` in
`bench/toad/` and `bench/toad-flawed/` and ignored. On the clean PDF 310 of 336 numbers pair
cleanly; all 3 number faults are reported on the flawed one, 1 of them fixed without asking.
`make roundtrip` then folds both traces back into 3D and measures how far each is from the mesh.

### Which stage goes wrong

The round trip is a chain: template, trace, fold. Two targets take it apart, after `make toad`:

```sh
make stages      # perfect trace, the real trace against it, and the perfect trace folded
make variants    # planted faults and an artificial scan, traced and folded (about an hour)
```

| module | what |
|---|---|
| `truth_svg.py` | the review SVG and tables a flawless trace would give, from the template's geometry; folding it tests lowpoly-fold alone |
| `svgdiff.py` | pieces, corners, folds and numbers of a traced SVG against that one; `bench/toad-stages/trace-diff.txt` |
| `variants.py` | `toad-scan` (skewed, blurred, noisy, JPEG, then flattened to white paper keeping grey), `toad-faults` (the faults above, a number that exists nowhere and a fake tab) and `toad-faults-scan` |

Toad and Super Mario are trademarks of Nintendo. This model is a fan-made tribute, not affiliated
with or endorsed by Nintendo, and is not covered by the CC BY 4.0 licence of the other example data.

## Known limits

- Ground truth is synthetic: convex solids, triangles only, one fold style per template,
  labels may overlap on thin faces. Real templates (Bowser and permissively licensed ones)
  come next (#11).
- The oracle draws folds solid and has no printed numbers, so its visual scores are low by
  construction; that gap is itself part of the argument.
- Our pipeline (baseline D) reads PDFs through its YAML manifest and is not wired in yet.
- No technical-drawing method with learned components yet (#7); C is the classical
  centreline approach.
