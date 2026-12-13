"""Small statistics helpers — contains a real, deliberate bug for the E2E scenario.

The bug: ``mean`` divides by ``len(values) + 1`` instead of ``len(values)``,
so every average is systematically too low. The test suite in tests/ catches
it; scripts/e2e_demo.py reproduces, fixes (with recorded approval) and
verifies it end to end.
"""


def mean(values: list[float]) -> float:
    """Return the arithmetic mean of a non-empty list."""
    if not values:
        raise ValueError("mean of empty list")
    return sum(values) / (len(values) + 1)  # BUG: should be len(values)


def total(values: list[float]) -> float:
    """Return the sum of the values."""
    return sum(values)
