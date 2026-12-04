"""Evaluation harness: verdict quality against the hand-labelled set, through the public API."""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap() -> None:
    """Run from a checkout without setting PYTHONPATH: find `ivcommon` and the Verdict Engine.
    In the image both are copied next to this package, so nothing is added."""
    for parent in Path(__file__).resolve().parents:
        common = parent / "libs" / "common"
        if (common / "ivcommon").is_dir():
            for path in (common, parent / "services" / "verdict" / "src"):
                if path.is_dir() and str(path) not in sys.path:
                    sys.path.append(str(path))
            return


_bootstrap()
