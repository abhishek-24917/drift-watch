"""Compatibility shim (repo checkout only, not shipped in the wheel).

The real package is ``modeldriftwatch.client``.
"""

from pathlib import Path

import modeldriftwatch.client as _real

__path__.append(str(Path(_real.__file__).resolve().parent))
