"""Evidently adapter — implemented in Phase 1 (cross-check) and Phase 8 (reports).

Evidently is a cross-check/report renderer only; core statistics are owned in
``app/services/drift``. Do not import evidently here until the pinned version's
API has been inspected (see CLAUDE.md version rule).
"""

from typing import Any


def cross_check_drift(*args: Any, **kwargs: Any) -> Any:
    """Run Evidently's data-drift computation and return comparable metrics."""
    raise NotImplementedError("Evidently adapter is implemented in Phase 1 (see CLAUDE.md).")
