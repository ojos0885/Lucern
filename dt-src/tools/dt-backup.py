#!/usr/bin/env python
"""Run the learning-data backup engine from a source checkout."""

from pathlib import Path
import sys

source_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(source_root))

from deeptutor.services.backup.engine import main


if __name__ == "__main__":
    raise SystemExit(main(default_home=source_root))
