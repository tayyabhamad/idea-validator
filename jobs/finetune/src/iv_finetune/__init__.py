"""Fine-tuning pipeline for the scoring model (M10t).

Offline job: it runs on the laptop GPU, outside the cluster. Heavy libraries (torch, transformers,
peft, trl) are imported only inside the functions that need them.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _bootstrap() -> None:
    """Make `ivcommon` and `iv_scorer` importable when only this package is on the path."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "libs" / "common" / "ivcommon").is_dir():
            for extra in (parent / "libs" / "common", parent / "services" / "scorer" / "src"):
                if extra.is_dir() and str(extra) not in sys.path:
                    sys.path.append(str(extra))
            return


_bootstrap()
