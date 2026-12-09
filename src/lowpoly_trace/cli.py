"""One command for every stage: `lowpoly-pdf2svg <stage> [options]`.

Each stage keeps its own argparse in its module, so `lowpoly-pdf2svg export --help` shows
the same options as `python -m lowpoly_pdf_to_svg.export --help`.
"""

from __future__ import annotations

import importlib
import sys

from . import __version__

# stage name -> (module, one-line description)
STAGES = {
    "trace": ("__main__", "trace the PDF pages of a project YAML into one review SVG"),
    "piece": ("piece", "show one piece (or every piece with a number) over its scan"),
    "fix": ("fixer", "write the check page data for app/number-check.html"),
    "export": ("export", "Cricut export: short edge labels, cardstock fill, label key"),
    "fold3d": ("fold3d", "fold the traced pieces into a 3D model (needs the [fold3d] extra)"),
    "assembly": ("assembly", "build order from the folded model"),
    "retab": ("retab", "redraw glue tabs (width, mirrored, never across a fold)"),
    "segment": ("segment", "re-cut pieces from the 3D mesh (needs the [fold3d] extra)"),
    "partition": ("partition", "exact re-cut by set partitioning (HiGHS, or Gurobi if installed)"),
    "glueplan": ("glueplan", "glue plan per cardstock unit"),
    "evolve": ("evolve", "evolutionary search over re-cuts"),
    "headfit": ("headfit", "fit the mask to a head mesh"),
}


def usage() -> str:
    width = max(map(len, STAGES))
    lines = [f"usage: lowpoly-pdf2svg <stage> [options]   (version {__version__})", "", "stages:"]
    lines += [f"  {name:<{width}}  {text}" for name, (_, text) in STAGES.items()]
    lines += ["", "lowpoly-pdf2svg <stage> --help shows the options of one stage."]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return 0
    if argv[0] == "--version":
        print(__version__)
        return 0
    stage, rest = argv[0], argv[1:]
    if stage not in STAGES:
        print(f"unknown stage: {stage}\n\n{usage()}", file=sys.stderr)
        return 2
    module = importlib.import_module(f".{STAGES[stage][0]}", __package__)
    sys.argv = [f"lowpoly-pdf2svg {stage}", *rest]
    return module.main() or 0


if __name__ == "__main__":
    raise SystemExit(main())
