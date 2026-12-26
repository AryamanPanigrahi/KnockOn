"""Random faults. The same seed always gives the same faults, whatever the policy.

Every rate here is an assumption, listed in ASSUMPTIONS.md. Chances are shares
of 1; sizes are minutes.
"""

import random
from dataclasses import replace

from railsim.data import DAY
from railsim.model import Block, Corridor, Train

LATE_CHANCE, LATE_MEAN, LATE_MAX = 0.4, 20, 120
LONGER_STOP_CHANCE, LONGER_STOP = 0.1, (2, 6)
SLOW_CHANCE, SLOW = 0.05, (5, 15)
BLOCKS_PER_DAY, BLOCK = 0.5, (20, 60)


def add_faults(train: Train, seed: int) -> Train:
    """Return a copy of the train with its faults for this seed.

    Each train has its own random generator, so adding goods trains does not
    change what happens to the passenger trains.
    """
    rng = random.Random(f"faults/{seed}/{train.name}")
    late = 0
    if rng.random() < LATE_CHANCE:
        late = min(LATE_MAX, round(rng.expovariate(1 / LATE_MEAN)))
    last = len(train.run_times)
    longer = {
        station: rng.randint(*LONGER_STOP)
        for station in train.stops
        if station < last and rng.random() < LONGER_STOP_CHANCE
    }
    slow = {}
    if rng.random() < SLOW_CHANCE:
        slow[rng.randrange(last)] = rng.randint(*SLOW)
    return replace(
        train, ready=train.ready + late, late_entry=late, longer_stops=longer, slow_runs=slow
    )


def add_blocks(corridor: Corridor, seed: int, days: int) -> Corridor:
    """Return a copy of the corridor with random closures of single segments."""
    blocks = []
    for day in range(days):
        rng = random.Random(f"blocks/{seed}/{corridor.stations[0]}/{day}")
        if rng.random() < BLOCKS_PER_DAY:
            start = day * DAY + rng.randrange(DAY)
            segment = rng.randrange(len(corridor.stations) - 1)
            blocks.append(Block(segment, start, start + rng.randint(*BLOCK)))
    return replace(corridor, blocks=tuple(blocks))
