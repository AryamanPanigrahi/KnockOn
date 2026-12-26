"""Follow a wait back to what started it.

A queue at one place is often caused somewhere else: C waits for B, B waits for
A, and A is standing at a closed track. The first cause is A's wait.
"""

from collections import defaultdict

from railsim.model import Corridor, Result, Wait


def first_causes(result: Result) -> list[tuple[Wait, Wait]]:
    """Pair every wait with the wait that started the chain (possibly itself).

    From each wait we go to the train to blame. If that train was held up at the
    same time, we carry on from there. We stop at a train that was moving freely,
    or at a fault.
    """
    by_train = defaultdict(list)
    for wait in result.waits:
        by_train[wait.train].append(wait)

    pairs = []
    for wait in result.waits:
        cause, seen = wait, {wait}
        while cause.blocked_by is not None:
            earlier = _held_up_during(cause, by_train[cause.blocked_by])
            if earlier is None or earlier in seen:
                break
            cause = earlier
            seen.add(cause)
        pairs.append((wait, cause))
    return pairs


def _held_up_during(wait: Wait, others: list[Wait]) -> Wait | None:
    """The one of `others` that overlaps the wait most, or None."""

    def overlap(other: Wait) -> int:
        return min(wait.end, other.end) - max(wait.start, other.start)

    best = max(others, key=overlap, default=None)
    return best if best and overlap(best) > 0 else None


def stretch(corridor: Corridor, wait: Wait) -> int:
    """The segment a wait belongs to: the one it is on, or is waiting to enter."""
    return corridor.stations.index(wait.place.split("-")[0])
