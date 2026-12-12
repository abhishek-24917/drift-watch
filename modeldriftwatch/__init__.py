"""ModelDriftWatch — ML monitoring (single top-level package).

Subpackages: ``modeldriftwatch.app`` (FastAPI server, needs the ``[server]``
extra) and ``modeldriftwatch.client`` (httpx SDK/CLI, base install).
The version here is the single source of truth (pyproject reads it dynamically).
"""

__all__ = ["__version__"]

__version__ = "0.2.0"
