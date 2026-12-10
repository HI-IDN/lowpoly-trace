"""False positives for `vulture src vulture-whitelist.py` (used, but vulture cannot see it)."""
from lowpoly_pdf_to_svg import config, headfit

config.Project.page_size  # YAML manifest field (source: page_size), part of the config contract
headfit.FitResult.tip_deg  # written to head-fit.json via dataclasses.asdict

# partition.py: Gurobi solver parameters, read by gurobipy
_.OutputFlag
_.TimeLimit
