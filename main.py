"""Run the command line from a source checkout: ``python main.py ...``.

Kept for scripts written for version 1. With the package installed, use
``campaign-forge`` or ``python -m campaign_forge``.
"""

from __future__ import annotations

import os
import sys

# Allow running from a source checkout without installing the package first.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from campaign_forge.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
