"""Test configuration for Dishwasher Monitor."""

from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_REPO_ROOT))

# The Home Assistant test harness ships its own ``custom_components``
# package; make this repository's integration visible through it too.
try:
    import custom_components

    _ours = str(_REPO_ROOT / "custom_components")
    if _ours not in list(custom_components.__path__):
        custom_components.__path__.append(_ours)
except ImportError:  # plain unit-test runs without the harness
    pass

