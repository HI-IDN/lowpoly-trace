"""False positives for `vulture src vulture-whitelist.py` (used, but vulture cannot see it)."""
from lowpoly_trace import config

config.Project.page_size  # YAML manifest field (source: page_size), part of the config contract
