# Repository Guidelines

## Project Structure & Workflow

This project converts paper craft PDFs into Cricut-ready SVGs. The public repository ships a synthetic example model in `data/example/` (from `bench/synth.py`); real templates live in their own folder or private repository and are passed in with `CONFIG=`. The pipeline converts PDF pages to SVG, associates each paper piece with a cardstock color, and exports labelled pieces for nesting (done downstream by papercraft-nester) on 12 × 12 inch or A4 sheets. Each movable item group keeps its operations together: solid cut paths, dashed fold paths for Cricut scoring, and number labels drawn with Cricut pen. The cardstock color is an attribute of the item group, allowing groups made from the same material to be packed together. Keep source PDFs separate from generated SVGs and document directories added as the project grows.

## Build, Test, and Development

`make` converts every page in `data/example/example.yaml` into one Inkscape review file, `data/example/example.svg` (`make CONFIG=<path>/<model>.yaml` for another model, absolute paths included); each model keeps its PDF, YAML, SVG, edge table and status `README.md` together in `data/<project>/`. `make page PAGE=4` converts a single page into `output/` for quick checks. The Python package `lowpoly_trace` (in `src/`, packaged by `pyproject.toml`) keeps each stage (manifest, render, detect, OCR, model, SVG writer, export) in its own module. `make install` runs `pip install -e .` and installs one command, `lowpoly-trace <stage>`; the Makefiles also work without installing (they put `src/` on `PYTHONPATH`). Poppler (`pdftoppm`) and Tesseract come from the OS. Preserve source PDFs and make SVGs reproducible. Start by checking a small input.

## Coding and Naming

Use descriptive lowercase kebab-case filenames, such as example-page-01.svg. Keep PDF conversion, operation classification, item grouping, color assignment, and sheet nesting as inspectable workflow stages. Make units explicit and record whether a sheet uses 12 × 12 inch or A4 dimensions.

## Quality Checks

Run `python -m pytest` (Python tests in `tests/`) and `make export-check` (export contract fixture); the Tests workflow runs all of these plus `make` on the synthetic example on every push and pull request. Beyond that, check that each SVG opens, has correct physical dimensions, and preserves the source artwork. Confirm each item remains a single movable group with distinct cut, dashed score, and pen-label operations; its number labels match the intended folds or piece; and its cardstock color is retained. Check that same-color groups fit the selected sheet without overlap or clipping, and compare the result with the PDF before cutting.

## Experiments

Run experiments on GitHub Actions, not on a local machine: the toad round trip (`roundtrip.yml`) and `make reproduce` (`reproduce.yml`). Both run on every pull request that touches `src/`, `bench/`, the Makefile or the environment, on every such push to `main`, and by hand (`gh workflow run roundtrip.yml --ref <branch>`, with `-f fold_ref=<commit>` to try a lowpoly-fold change).

Their environment is fixed: the runner image in the workflow, the Python packages in `.github/constraints.txt` and, for the round trip, the lowpoly-fold commit in `LOWPOLY_FOLD_REF`. Each round trip records what it ran in `environment/versions.txt` (job summary and artifact); the Ubuntu packages (Poppler, Tesseract, Cairo) are recorded, not pinned. Change the environment in a pull request of its own, never together with a code change.

Report before and after from the same environment: before is the latest run on `main`, after is the pull request's run. Never compare a runner's numbers with a local run, they differ by several mm. Local runs are for quick checks while developing, and for templates that cannot be redistributed (Bowser), which never go to a runner.

## Commits and Pull Requests

No pull request template is established. Use short imperative subjects, such as Add PDF to SVG conversion. Pull requests should describe the workflow stage changed, affected files, validation performed, and include an SVG or nesting preview when useful.

## Sister repositories

The 3D fold-up and viewer are in [lowpoly-fold](https://github.com/HI-IDN/lowpoly-fold); generated tabs, build order, head fit and re-cutting are in [lowpoly-unfold](https://github.com/HI-IDN/lowpoly-unfold), which plugs into the export through `ExportHooks`. Both depend on this package (`lowpoly_trace`) and the export contract `lowpoly-export/1`; keep that API stable.

## Licences

Code is MIT (`LICENSE`); docs, papers and example data are CC BY 4.0 (`LICENSE-docs`). Never commit a real template's PDF, page scans or traced pattern: they are the designer's, free for personal use only.

## Configuration and Safety

Keep original PDFs and reproducible conversion settings. Avoid committing temporary exports, caches, or private data embedded in source documents.
