"""Things that could be built, and what each one changes in the model.

A build is written as text, like the policies:
    none        nothing
    separate    the two tracks into DDU stay apart up to the platforms
    bypass      some goods trains join and leave at Ganj Khawaja, skipping DDU
    fourth:5    a fourth track on stretch 5 (0 = the first after Sasaram)
    loops:KTQ   one more loop for each direction at that station
"""

import random
from dataclasses import replace

from railsim.corridor import KM
from railsim.data import STATIONS
from railsim.model import Corridor, Result, Train

BYPASS_AT = "GAQ"
STRETCHES = range(len(STATIONS) - 1)

# Kilometres of new track: (my value, lowest, highest). Only the bypass length and the
# distances between stations come from a source, see ASSUMPTIONS.md.
BYPASS_KM = (2.7, 2.7, 2.7)
SEPARATE_KM = (3.0, 1.0, 8.9)
LOOPS_KM = (2.0, 1.5, 3.0)  # two loops


def length(build: str) -> tuple[float, float, float]:
    kind, _, where = build.partition(":")
    if kind == "fourth":
        a, b = STATIONS[int(where)], STATIONS[int(where) + 1]
        return (round(KM[b] - KM[a], 1),) * 3
    return {"bypass": BYPASS_KM, "separate": SEPARATE_KM, "loops": LOOPS_KM}[kind]


def uses_bypass(train: Train, share: float, seed: int) -> bool:
    """Is this one of the goods trains that do not need DDU?

    A larger share always contains the trains of a smaller one.
    """
    return train.type == "Goods" and random.Random(f"bypass/{seed}/{train.name}").random() < share


def apply(
    build: str, direction: str, corridor: Corridor, trains: list[Train], share: float, seed: int
) -> tuple[Corridor, list[Train]]:
    """Return the corridor and trains of one direction with this build in place."""
    kind, _, where = build.partition(":")
    if kind == "none":
        pass
    elif kind == "separate":
        if direction == "W":  # only trains arriving at DDU are affected
            corridor = replace(corridor, tracks_meet_at_end=False)
    elif kind == "fourth":
        segment = int(where) if direction == "W" else len(STRETCHES) - 1 - int(where)
        corridor = replace(corridor, fourth_on=frozenset({segment}))
    elif kind == "loops":
        i = corridor.stations.index(where)
        loops = (*corridor.loops[:i], corridor.loops[i] + 1, *corridor.loops[i + 1 :])
        corridor = replace(corridor, loops=loops)
    elif kind == "bypass":
        trains = [
            _over_bypass(t, corridor, direction) if uses_bypass(t, share, seed) else t
            for t in trains
        ]
    else:
        raise ValueError(f"Unknown build: {build}")
    return corridor, trains


def _over_bypass(train: Train, corridor: Corridor, direction: str) -> Train:
    at = corridor.stations.index(BYPASS_AT)
    if direction == "W":
        return replace(train, end=at)
    # It reaches Ganj Khawaja when it would have done with nobody in the way. Its own
    # slow running before that point is kept, so the bypass gets no credit for it.
    minutes = sum(train.run_times[i] + train.slow_runs.get(i, 0) for i in range(at))
    return replace(train, start=at, ready=train.ready + minutes)


def delay(
    train: Train, corridor: Corridor, direction: str, result: Result, share: float, seed: int
) -> int:
    """Minutes late at the last station this train reaches with or without the bypass.

    That is Ganj Khawaja for a train towards DDU that could use the bypass. So the
    same journey is compared, whether or not the bypass is built.
    """
    at = len(corridor.stations) - 1
    if direction == "W" and uses_bypass(train, share, seed):
        at = corridor.stations.index(BYPASS_AT)
    return result.arrivals[train.name][corridor.stations[at]] - train.planned[at]
