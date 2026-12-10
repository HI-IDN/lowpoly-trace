"""One command for every stage: `lowpoly-trace <stage> [options]`.

Each stage keeps its own argparse in its module, so `lowpoly-trace export --help` shows
the same options as `python -m lowpoly_trace.export --help`.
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
    "fold3d": ("fold3d", "fold the traced pieces into a 3D model and check every glue (needs the [fold3d] extra)"),
    "glueplan": ("glueplan", "glue plan per cardstock unit, in seconds, no fold"),
}


def usage() -> str:
    width = max(map(len, STAGES))
    lines = [f"usage: lowpoly-trace <stage> [options]   (version {__version__})", "", "stages:"]
    lines += [f"  {name:<{width}}  {text}" for name, (_, text) in STAGES.items()]
    lines += ["", "lowpoly-trace <stage> --help shows the options of one stage."]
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
    sys.argv = [f"lowpoly-trace {stage}", *rest]
    return module.main() or 0


if __name__ == "__main__":
    raise SystemExit(main())
