"""Fine-tuning pipeline for the scoring model (M10t).

Offline job: it runs on the laptop GPU, outside the cluster. Heavy libraries (torch, transformers,
peft, trl) are imported only inside the functions that need them.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# transformers 5 swaps optional "Hub kernels" into a model while loading it. The set it picks on a
# CUDA machine (liger-kernels) imports `triton`, which does not exist for Windows, so every model
# load failed on the laptop (2026-12-05). The kernels only change speed, never the result, so they
# are off here unless the environment says otherwise (USE_HUB_KERNELS=YES). transformers reads the
# variable each time a model is loaded, so setting it at import is early enough.
os.environ.setdefault("USE_HUB_KERNELS", "NO")


def _bootstrap() -> None:
    """Make `ivcommon` and `iv_scorer` importable when only this package is on the path."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "libs" / "common" / "ivcommon").is_dir():
            for extra in (parent / "libs" / "common", parent / "services" / "scorer" / "src"):
                if extra.is_dir() and str(extra) not in sys.path:
                    sys.path.append(str(extra))
            return


_bootstrap()
