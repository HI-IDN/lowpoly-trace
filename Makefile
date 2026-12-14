# Papercraft PDF -> Inkscape review SVG.
# Each model keeps everything in data/<project>/: PDF, YAML, SVG, edge table and README.
#   make            convert every page in the manifest into data/<project>/<project>.svg
#   make page PAGE=4  convert one page into output/<project>/page-4/ (quick check while tuning)
#   make piece PIECE=piece-05-08  one piece over its scan, numbers coloured by pair check,
#                   in data/<project>/pieces/ (needs a full `make` first)
#   make redo PAGES="5 11"  trace only those pages again, reuse the saved trace of the rest;
#                    make redo with no PAGES only redraws the SVG and redoes the edge check (seconds)
#   make number NUMBER=20  every piece carrying that number, PDF beside trace, in data/<project>/review.png
#   make fix        data/<project>/check-page.json for app/number-check.html: check each unpaired number
#                   against the scan, accept or type the right one; Save writes number-corrections.csv
#   make export     last step: data/<project>/<project>-export.svg with short edge labels (2A instead
#                   of 558, one per glue pair) and pieces filled in their cardstock colour; the key
#                   from label to PDF number goes to <project>-labels.csv
#   make export-check  rebuild the synthetic fixture in fixtures/export/ and check it against the
#                   export contract (docs/export-contract.qmd)
#   make deadcode   vulture dead-code scan of src/ (pip install -e ".[dev]"); vulture-whitelist.py
#                   lists code that is used but looks unused to vulture
#   make check      everything CI runs: Python tests, export-check and the example
#   make install    install Python dependencies (Poppler's pdftoppm comes from the OS)
#   make example    regenerate data/example/example.pdf from bench/synth.py (needs scipy, shapely, cairosvg)
#   make obj OBJ=path/model.obj  template PDF from any OBJ, with a flawed copy (FAULTS=numbers) to score
#   make toad       the same for the shipped toad mask (bench/toad/toad.obj), with mirror twins
#   make roundtrip  fold both toad traces back to 3D and compare them with the original mesh
#   make reproduce  everything that can be shared, from a clean clone: example and bench
#   make clean      remove generated files (keeps the PDF and YAML)

PYTHON  ?= python3
# Run from a clone without installing: put src/ on the import path (an install with
# `make install` works the same way).
PATHSEP := $(if $(filter Windows_NT,$(OS)),;,:)
export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),$(PATHSEP)$(PYTHONPATH))
# The public repository ships a synthetic example; a real model lives in its own folder (or
# repository) and is passed in, e.g. make CONFIG=/path/to/data/<model>/<model>.yaml
CONFIG  ?= data/example/example.yaml
PROJECT ?= $(basename $(notdir $(CONFIG)))
OUT     ?= $(patsubst %/,%,$(dir $(CONFIG)))
DPI     ?= 180
SOURCES := $(filter-out %/export.py,$(wildcard src/lowpoly_trace/*.py))
CONVERT  = $(PYTHON) -m lowpoly_trace --config $(CONFIG) --output $(OUT) --dpi $(DPI)

.PHONY: all page redo piece number fix export export-check check example obj reproduce install clean stages variants

all: $(OUT)/$(PROJECT).svg

$(OUT)/$(PROJECT).svg: $(CONFIG) $(SOURCES) $(wildcard $(OUT)/number-corrections.csv $(OUT)/number-lines.csv $(OUT)/piece-edits.csv $(OUT)/fold3d-moves.csv)
	$(CONVERT)

page:
	@test -n "$(PAGE)" || { echo "usage: make page PAGE=4"; exit 2; }
	$(CONVERT) --page $(PAGE) --output output/$(PROJECT)/page-$(PAGE)

redo:
	@test -d $(OUT)/cache || { echo "run make first"; exit 2; }
	$(CONVERT) --redo $(PAGES)

piece:
	@test -n "$(PIECE)" || { echo "usage: make piece PIECE=piece-05-08"; exit 2; }
	@test -f $(OUT)/$(PROJECT).svg || { echo "run make first"; exit 2; }
	$(PYTHON) -m lowpoly_trace.piece --config $(CONFIG) $(PIECE)

number:
	@test -n "$(NUMBER)" || { echo "usage: make number NUMBER=20"; exit 2; }
	@test -f $(OUT)/$(PROJECT).svg || { echo "run make first"; exit 2; }
	$(PYTHON) -m lowpoly_trace.piece --config $(CONFIG) --number $(NUMBER)

fix:
	@test -f $(OUT)/number-misreads.csv || { echo "run make first"; exit 2; }
	$(PYTHON) -m lowpoly_trace.fixer --config $(CONFIG) --dpi $(DPI)

export: $(OUT)/$(PROJECT)-export.svg

$(OUT)/$(PROJECT)-export.svg: $(OUT)/$(PROJECT).svg $(CONFIG) src/lowpoly_trace/export.py
	$(PYTHON) -m lowpoly_trace.export --config $(CONFIG) --output $(OUT)

export-check:
	$(PYTHON) -m lowpoly_trace.export --config fixtures/export/sample.yaml --svg fixtures/export/sample-review.svg
	$(PYTHON) -m lowpoly_trace.export --check fixtures/export/sample-export.svg
	git diff --exit-code -- fixtures/export

deadcode:
	vulture src vulture-whitelist.py

# A synthetic template with exact ground truth: one A4 page, cut lines grey like the real
# templates (the reader tells numbers from lines by darkness), numbers black.
EXAMPLE_SEED ?= 7
example:
	$(PYTHON) -m bench.synth --out output/example --templates 1 --seed $(EXAMPLE_SEED)
	$(PYTHON) -c "import cairosvg, pathlib; s = pathlib.Path('output/example/synth-$(shell printf %02d $(EXAMPLE_SEED))-01/page-01.svg'); \
	  cairosvg.svg2pdf(bytestring=s.read_text().replace('stroke=\"black\"', 'stroke=\"#7f7f7f\"', 1).encode(), write_to='data/example/example.pdf')"

# A template PDF from any OBJ you have (faces wound counter-clockwise from outside, `usemtl` per
# cardstock): make obj OBJ=path/model.obj [NAME=model] [FAULTS=numbers] [SIZE_MM=250]
# writes data/<name>/ and, with FAULTS, a flawed copy in data/<name>-flawed/ (mislabelled,
# missing and unclear numbers by default), runs the pipeline on both and scores what it recovers
# into data/<name>-flawed/numbers.tex. Keep models you may not share out of the repository.
NAME    ?= $(basename $(notdir $(OBJ)))
FAULTS  ?= numbers
SIZE_MM ?= 250
.PHONY: obj
obj:
	@test -n "$(OBJ)" || { echo "usage: make obj OBJ=path/model.obj [NAME=model] [FAULTS=numbers] [SIZE_MM=250]"; exit 2; }
	$(PYTHON) -m bench.objtemplate --obj $(OBJ) --name $(NAME) --size-mm $(SIZE_MM) --faults "$(FAULTS)"
	$(MAKE) CONFIG=data/$(NAME)/$(NAME).yaml
	@if [ -d data/$(NAME)-flawed ]; then $(MAKE) CONFIG=data/$(NAME)-flawed/$(NAME)-flawed.yaml && \
	  $(PYTHON) -m bench.numbers --data data --model $(NAME) --bench /dev/null --out data/$(NAME)-flawed/numbers.tex; fi

# The shipped toad mask (bench/toad/toad.obj + toad.mtl, 256 faces, mirror-symmetric, five materials of
# four colours, two eye openings): its template with mirror twins and a flawed copy, traced and
# scored like `make obj`, in bench/toad/ and bench/toad-flawed/. 363 mm tall, the size of a worn mask.
.PHONY: toad
toad:
	$(PYTHON) -m bench.objtemplate --obj bench/toad/toad.obj --name toad --size-mm 363 --mirror --faults "$(FAULTS)" --out bench
	$(MAKE) CONFIG=bench/toad/toad.yaml
	@if [ -d bench/toad-flawed ]; then $(MAKE) CONFIG=bench/toad-flawed/toad-flawed.yaml && \
	  $(PYTHON) -m bench.numbers --data bench --model toad --bench /dev/null --out bench/toad-flawed/numbers.tex; fi

# Round trip of the toad (after make toad): fold both traces back into 3D with lowpoly-fold
# (pip install "lowpoly-fold @ git+https://github.com/HI-IDN/lowpoly-fold") and compare each with
# the original mesh: bench/toad-roundtrip/results.md and front/side renders (CI: roundtrip.yml).
.PHONY: roundtrip
roundtrip:
	-$(PYTHON) -m lowpoly_fold.fold3d --config bench/toad/toad.yaml --cold
	-$(PYTHON) -m lowpoly_fold.fold3d --config bench/toad-flawed/toad-flawed.yaml --cold
	$(PYTHON) -m bench.roundtrip --original bench/toad/truth/toad.obj --colours bench/toad/toad.mtl \
	  --model clean=bench/toad/fold3d.obj --model mislabelled=bench/toad-flawed/fold3d.obj --out bench/toad-roundtrip

# Everything that can be shared, in order (the paper's Bowser numbers come from a template that is
# free for personal use and not redistributed here). Run from a clean clone or tagged release after
# `pip install -e .[bench]`; needs Poppler, Tesseract, and R with the tidyverse for the bench
# summary (skipped with a note when Rscript is missing). Steps: the synthetic example, the bench/
# methods comparison, a template plus deliberately flawed copy from the shipped toad mask
# (make toad), and its scores as LaTeX macros in bench/summary/numbers.tex.
reproduce:
	$(MAKE) example
	$(MAKE)
	$(MAKE) bench
	$(MAKE) toad
	$(PYTHON) -m bench.numbers --data bench --model toad --bench bench/results.csv --out bench/summary/numbers.tex
	@if command -v Rscript >/dev/null; then $(MAKE) bench-report; else echo "Rscript not found: skipping bench-report"; fi

install:
	$(PYTHON) -m pip install -e .

# The same steps as the Tests workflow (.github/workflows/test.yml), on the synthetic example.
# Where does the toad round trip go wrong? (after `make toad`)
# stages: the perfect trace of the template, how the real trace differs from it, and the
# perfect trace folded back (needs lowpoly-fold).
stages:
	@mkdir -p bench/toad-stages
	$(PYTHON) -m bench.truth_svg --out bench/toad-truth
	$(PYTHON) -m bench.svgdiff bench/toad-truth bench/toad > bench/toad-stages/trace-diff.txt
	$(PYTHON) -m lowpoly_fold.fold3d --config bench/toad-truth/toad.yaml --cold
	$(PYTHON) -m bench.roundtrip --original bench/toad/truth/toad.obj --colours bench/toad/toad.mtl \
	  --model perfect=bench/toad-truth/fold3d.obj --model clean=bench/toad/fold3d.obj --out bench/toad-stages

# variants: planted faults and an artificial scan, traced and folded (about an hour).
VARIANTS = toad-scan toad-faults toad-faults-scan
variants:
	$(PYTHON) -m bench.variants --out bench/toad-variants
	for v in $(VARIANTS); do \
	  $(MAKE) CONFIG=bench/toad-variants/$$v/$$v.yaml || exit 1; \
	  $(PYTHON) -m lowpoly_fold.fold3d --config bench/toad-variants/$$v/$$v.yaml --cold || exit 1; \
	done
	$(PYTHON) -m bench.roundtrip --original bench/toad/truth/toad.obj --colours bench/toad/toad.mtl \
	  $(foreach v,$(VARIANTS),--model $(v)=bench/toad-variants/$(v)/fold3d.obj) --out bench/toad-variants/roundtrip

check:
	$(PYTHON) -m pytest -q
	$(MAKE) export-check
	$(MAKE) CONFIG=data/example/example.yaml
	test -s data/example/example.svg

clean:
	rm -rf $(OUT)/previews $(OUT)/$(PROJECT).svg $(OUT)/$(PROJECT)-export.svg $(OUT)/$(PROJECT)-labels.csv $(OUT)/edge-numbers.csv $(OUT)/number-misreads.csv $(OUT)/README.md $(OUT)/pieces $(OUT)/cache $(OUT)/review.png $(OUT)/check-page.json output/$(PROJECT)

# Results site (Quarto website in docs/, R with tidyverse, xml2 and DT).
#   make report     render docs/_site/index.html from the current output
.PHONY: report
report: $(OUT)/$(PROJECT).svg
	LC_ALL=C.UTF-8 REPORT_OUT=$(abspath $(OUT)) REPORT_PROJECT=$(PROJECT) quarto render docs
#   make preview    serve it on localhost and re-render on save
.PHONY: preview
preview: $(OUT)/$(PROJECT).svg
	LC_ALL=C.UTF-8 REPORT_OUT=$(abspath $(OUT)) REPORT_PROJECT=$(PROJECT) quarto preview docs
#   make docs       render the public site (summary data only); make publish pushes it
#                   to the docs branch that GitHub Pages serves
.PHONY: docs publish
docs:
	quarto render docs
publish:
	sh docs/publish.sh
#   make report-data  summary statistics for the public site -> docs/data/$(PROJECT)/
#                     (counts and binned distributions only; review before committing)
.PHONY: report-data
report-data:
	Rscript docs/R/stats.R $(OUT) docs/data/$(PROJECT)

# Paper 1 benchmark (bench/): synthetic templates with exact ground truth, existing
# vectorizers, shared cut/fold classifier, conventional and fabrication-aware metrics.
#   make bench-data   synthetic templates and degraded rasters in bench/out/
#   make bench        every method on every page and condition -> bench/results.csv
#   make bench-report summary tables and correlations (R, tidyverse) -> bench/summary/
BENCH_TEMPLATES ?= 12
BENCH_SEED      ?= 1
.PHONY: bench-data bench bench-report
bench-data:
	$(PYTHON) -m bench.synth --out bench/out --templates $(BENCH_TEMPLATES) --seed $(BENCH_SEED)
bench: bench-data
	$(PYTHON) -m bench --data bench/out --out bench/results.csv
bench-report:
	Rscript bench/analysis.R bench/results.csv bench/summary

# Paper 1 (Quarto article in paper/, quarto-hi template). Not part of the public site.
#   make paper      render paper/_output/{index,recreation}.html and .pdf (quarto-hi article look)
.PHONY: paper
paper:
	cd paper && LC_ALL=C.UTF-8 quarto render   # from paper/ so font-paths: fonts resolves

# Eurographics 2027 short paper (issue #97): LaTeX in paper/eg2027/, double-blind by default.
#   make eg2027     build paper/eg2027/main.pdf (official EG 2027 short-paper class, kit in paper/eg2027/egkit/)
.PHONY: eg2027
eg2027:
	cd paper/eg2027 && latexmk -interaction=nonstopmode -halt-on-error main.tex
