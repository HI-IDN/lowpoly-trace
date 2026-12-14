# lowpoly-trace

Turns low poly papercraft PDF templates into one Inkscape SVG, ready for review and Cricut Design Space: every piece is a group with its cut outline, score lines for folds and pen-drawn edge numbers, tagged with its cardstock colour.

```sh
make install   # pip install -e .; also needs Poppler (pdftoppm) and Tesseract
make           # data/example/example.pdf -> data/example/example.svg (a synthetic template)
make CONFIG=/path/to/data/<model>/<model>.yaml   # your own template
lowpoly-trace               # one command, one subcommand per stage
```

Your own source PDFs stay local and are not committed; only the synthetic example is.

Install, the pipeline stages, reviewing in Inkscape and the results are documented on the project site: <https://hi-idn.github.io/lowpoly-trace/> (built from `docs/`).

## Reproduce

`make reproduce` rebuilds everything that can be shared, from a clean clone or a tagged release
(about 7 minutes): the synthetic example, the methods benchmark in `bench/`, and a template plus a
deliberately flawed copy (mislabelled, missing and unclear numbers) made from the fan-made toad
mask in `bench/toad/`, scored into LaTeX macros in `bench/summary/numbers.tex`. `make obj OBJ=model.obj`
does the same for any OBJ of your own. Details: [bench/README.md](bench/README.md).

The paper's numbers come from the Bowser mask template, which is free for personal use and is not
redistributed here, so they cannot be reproduced from this repository.

## Sister repositories

- [lowpoly-fold](https://github.com/HI-IDN/lowpoly-fold): fold the traced pieces back into the 3D model, check every glue, 3D viewer.
- [lowpoly-unfold](https://github.com/HI-IDN/lowpoly-unfold): rework the folded model into a new template: generated glue tabs, build order, head fit, re-cut pieces. With it installed, `make export` draws its generated tabs and numbers pieces in build order; without it the export keeps the PDF's tabs in page order.

This repository was split out of `lowpoly-pdf2svg` (December 2026), with its git history.

## How to cite

A paper describing the PDF-to-SVG method is under review. Until then, please cite this repository
(see [CITATION.cff](CITATION.cff); GitHub's "Cite this repository" button reads it).

## Licence

Code: [MIT](LICENSE). Docs, papers and example data: [CC BY 4.0](LICENSE-docs). Third-party fonts and the paper kit keep their own licences; source PDF templates are not included.

## Credit

The Bowser papercraft mask is by Remy Del Toro (© 2017), free for personal use; this repository does not redistribute the PDF. It is the template the method was developed and tested on. 3D model on [Sketchfab](https://sketchfab.com/3d-models/papercraft-bowser-mask-92627b8a93c941b89dad9f6ab62a8fe9).
