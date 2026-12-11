"""Clear errors for optional extras ([streaming], [reports], [challengers]).

Core drift/performance/recommendation must work on a base install. Features
backed by river/evidently/lightgbm raise :class:`OptionalDependencyError`
with the exact install command instead of a raw ImportError traceback.
"""


class OptionalDependencyError(RuntimeError):
    """An optional-extra library is needed but not installed."""


def missing_extra_error(library: str, extra: str) -> OptionalDependencyError:
    return OptionalDependencyError(
        f"The '{library}' library is not installed, and it is required for this "
        f'feature. Install it with: pip install "modeldriftwatch[{extra}]" '
        f'(or pip install "modeldriftwatch[all]"). Core monitoring works '
        f"without it."
    )
