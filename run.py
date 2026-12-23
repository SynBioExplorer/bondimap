#!/usr/bin/env python3
"""Entry point.  Usage:  python run.py [config.json | strata.json]"""

import json
import sys

from bondimap import build, strata

if __name__ == "__main__":
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else "config.json"
    with open(cfg_path) as f:
        style = json.load(f).get("style")
    (strata if style == "strata" else build).run(cfg_path)
