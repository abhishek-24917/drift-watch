"""River adapter — implemented in Phase 4 (streaming) and Phase 5 (challenger).

Wraps ADWIN / DDM-family detectors and online models so an upstream API change
touches this file only. Do not import river here until the pinned version's
API has been inspected (see CLAUDE.md version rule).
"""

from typing import Any


def make_adwin(*args: Any, **kwargs: Any) -> Any:
    """Construct a configured ``river.drift.ADWIN`` detector."""
    raise NotImplementedError("River adapter is implemented in Phase 4 (see CLAUDE.md).")
