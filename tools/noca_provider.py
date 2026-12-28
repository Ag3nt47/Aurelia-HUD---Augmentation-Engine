#!/usr/bin/env python3
"""Source-tree entry point for :mod:`aurelia.providers.noca`."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurelia.providers.noca import main


if __name__ == "__main__":
    sys.exit(main())
