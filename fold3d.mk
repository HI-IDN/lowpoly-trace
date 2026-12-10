# Fold the traced pattern back into the 3D model (src/lowpoly_fold/fold3d.py).
# Reads a project traced by lowpoly-trace (https://github.com/HI-IDN/lowpoly-trace).
#   make                       data/<project>/fold3d.obj (+ .mtl), fold3d.png preview,
#                              fold3d-glue.csv: every glued edge, its gap in the folded model and status,
#                              fold3d-baseline.csv: triangles and corners against the YAML `reference:`,
#                              fold3d-moves.csv: corners 0.2-1 mm off as `move` rows (piece-edits.csv columns)
#                              and fold3d-inspect.csv: pieces to look at by eye (corner >1 mm off, glue open)
#                              and fold3d.json for the viewer,
#                              fold3d-units.csv / fold3d-joins.csv: the modular glue plan (see `plan`)
#   make plan     fold3d-units.csv and fold3d-joins.csv only, in seconds, no fold:
#                              pieces split by cardstock into glue units, and the glues between units
#   make view     serve app/fold3d-viewer.html on localhost: the glued model beside the
#                              pattern, click a face in either to find it in the other (local only)
#   make headfit  fit the folded mask to a head (YAML `fit:`, HEAD=child|female|male
#                              overrides it): head-fit.json with the scale, head-fit-views.svg and
#                              head-fit-eyes.svg (A4, sight holes at 1:1); COMPARE=1 prints every preset
#   make assembly  build order from the folded model: data/<project>/assembly.json (the viewer's
#                  Assemble player) and assembly.csv; lowpoly-trace's export numbers pieces in this order
#   make example   trace lowpoly-trace's synthetic example into example/ (TRACE=path to its clone)
#   make check     everything CI runs: Python and viewer tests, and a fold of the example
#   make install   pip install -e . (pulls lowpoly-trace from GitHub)
# Needs data/<project>/<project>.svg from lowpoly-trace's `make` first.
# Checkpoints after piece placement and reuses the pose on retries or geometry edits;
# pass COLD=1 for a full rebuild. The join between colour units moves only units changed since
# the saved pose; REJOIN=1 lets it move every unit.

PYTHON  ?= python3
# src/ on the import path, so this runs from a clone without installing.
PATHSEP := $(if $(filter Windows_NT,$(OS)),;,:)
# lowpoly-trace: installed, or a clone next to this one (TRACE=path) put on the path too.
TRACE   ?= ../lowpoly-trace
export PYTHONPATH := $(CURDIR)/src$(if $(wildcard $(TRACE)/src),$(PATHSEP)$(abspath $(TRACE))/src)$(if $(PYTHONPATH),$(PATHSEP)$(PYTHONPATH))
CONFIG  ?= example/example.yaml
PROJECT ?= $(basename $(notdir $(CONFIG)))
OUT     ?= $(patsubst %/,%,$(dir $(CONFIG)))

PORT    ?= 8000
VIEW_ROOT ?= $(abspath $(OUT)/../..)
VIEWER_PATH ?= $(if $(wildcard $(VIEW_ROOT)/app/fold3d-viewer.html),app/fold3d-viewer.html,tools/lowpoly-fold/app/fold3d-viewer.html)

.PHONY: fold3d install plan view headfit assembly example check
fold3d: $(OUT)/fold3d.obj

$(OUT)/fold3d.obj: $(OUT)/$(PROJECT).svg src/lowpoly_fold/fold3d.py src/lowpoly_fold/glueplan.py
	$(PYTHON) -m lowpoly_fold.fold3d --config $(CONFIG) $(if $(filter 1,$(COLD)),--cold,) $(if $(filter 1,$(REJOIN)),--rejoin,)

plan: $(OUT)/$(PROJECT).svg
	$(PYTHON) -m lowpoly_fold.glueplan --config $(CONFIG)

headfit:   # no rebuild: uses the fold3d.json there is
	$(PYTHON) -m lowpoly_fold.headfit --config $(CONFIG) $(if $(HEAD),--head $(HEAD),) $(if $(filter 1,$(COMPARE)),--compare,)

install:   # lowpoly-trace from a clone at TRACE if there is one, else from GitHub (not on PyPI yet)
	$(PYTHON) -m pip install $(if $(wildcard $(TRACE)/pyproject.toml),-e $(TRACE),"lowpoly-trace @ git+https://github.com/HI-IDN/lowpoly-trace") -e .

assembly:   # no rebuild: uses the fold3d.json there is
	@test -f $(OUT)/fold3d.json || { echo "run make first"; exit 2; }
	$(PYTHON) -m lowpoly_fold.assembly --fold3d $(OUT)/fold3d.json

# The synthetic example from lowpoly-trace, traced into example/ (needs Poppler and Tesseract).
example:
	@test -f $(TRACE)/data/example/example.yaml || { echo "clone lowpoly-trace to $(TRACE) or pass TRACE=path"; exit 2; }
	mkdir -p example && cp $(TRACE)/data/example/example.yaml $(TRACE)/data/example/example.pdf example/
	$(PYTHON) -m lowpoly_trace --config example/example.yaml --output example

check:
	$(PYTHON) -m pytest -q
	for f in tests/*.cjs; do node "$$f" || exit 1; done
	test -f example/example.svg || $(MAKE) example
	$(MAKE) CONFIG=example/example.yaml COLD=1
	$(MAKE) assembly CONFIG=example/example.yaml
	test -s example/fold3d.json

view:   # no rebuild: run `make -f fold3d.mk` first
	@echo "Open http://127.0.0.1:$(PORT)/$(VIEWER_PATH)?json=/data/$(PROJECT)/fold3d.json&svg=/data/$(PROJECT)/$(PROJECT).svg"
	$(PYTHON) -m http.server $(PORT) --bind 127.0.0.1 --directory "$(VIEW_ROOT)"
