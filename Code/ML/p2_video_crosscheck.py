#!/usr/bin/env python3
"""Video cross-check entry point.

This module is intentionally a clear integration placeholder: the existing
Code/main.py video pipeline must first be adapted to consume camera.pts and
emit the common ride_id,label,start_s,end_s schema. It does not yet claim to
produce video labels or agreement metrics.
"""
from __future__ import annotations
import argparse
from pathlib import Path

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--run", help="Optional run directory name")
    parser.parse_args()
    parser.error("Video cross-check adapter is not implemented yet; existing Code/main.py still uses frame-index/FPS timestamps.")
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
