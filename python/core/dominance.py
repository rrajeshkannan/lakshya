"""[lakshya] Generic multidimensional dominance and frontier primitives."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Callable, Iterable, Mapping, Sequence


@dataclass(frozen=True)
class Dimension:
    """A named comparison dimension with an explicit direction."""

    name: str
    direction: str

    def __post_init__(self) -> None:
        if self.direction not in {"up", "down"}:
            raise ValueError("Dimension direction must be 'up' or 'down'.")


def dominates(
    a: Mapping[str, float],
    b: Mapping[str, float],
    dimensions: Sequence[Dimension],
) -> bool:
    """Return whether A strictly dominates B across all dimensions.

    [lakshya] Dominance is deliberately conservative. Every declared
    dimension must be available for both objects. An unavailable value is
    not interpreted as weak, zero, or comparable. If any dimension is
    unavailable, this pair cannot establish dominance. Otherwise A must be
    no worse than B on every dimension and strictly better on at least one.
    """
    if not dimensions:
        return False

    better = False

    for dimension in dimensions:
        av = a.get(dimension.name)
        bv = b.get(dimension.name)

        if av is None or bv is None or not isfinite(av) or not isfinite(bv):
            return False

        if dimension.direction == "up":
            if av < bv:
                return False
            if av > bv:
                better = True
        else:
            if av > bv:
                return False
            if av < bv:
                better = True

    return better


def non_dominated_frontier(
    objects: Iterable[Mapping[str, float]],
    dimensions: Sequence[Dimension],
    *,
    on_dominated: Callable[[int, int], None] | None = None,
) -> list[Mapping[str, float]]:
    """Return every globally non-dominated object, preserving input order.

    [lakshya] The frontier is evaluated against the complete candidate set,
    not a mutable basket. This prevents candidate arrival order from changing
    the mathematical frontier. The optional callback records the first
    proven dominance witness (candidate index, dominator index) in this
    very comparison pass, without another search.
    """
    candidates = list(objects)
    frontier = []
    for i, candidate in enumerate(candidates):
        for j, other in enumerate(candidates):
            if j != i and dominates(other, candidate, dimensions):
                if on_dominated is not None:
                    on_dominated(i, j)
                break
        else:
            frontier.append(candidate)
    return frontier
