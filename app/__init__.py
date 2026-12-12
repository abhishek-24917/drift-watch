"""Compatibility shim (repo checkout only, not shipped in the wheel).

The real package is ``modeldriftwatch.app``; this shim extends its search
path so legacy ``import app`` still resolves when running from a checkout.
"""

from pathlib import Path

import modeldriftwatch.app as _real

__path__.append(str(Path(_real.__file__).resolve().parent))
__version__ = _real.__version__
