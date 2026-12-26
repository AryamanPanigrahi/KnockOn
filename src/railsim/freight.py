"""Make synthetic goods trains. No public timings exist, so all of this is invented."""

import math
import random

from railsim.data import DAY
from railsim.model import Train

GOODS = "Goods"
STOP_LOSS = 5  # minutes, assumption: heavy trains brake and restart slowly


def make_goods(
    direction: str,
    km: list[float],
    per_day: int,
    speed: int,
    length: int,
    hours: tuple[int, int],
    seed: int,
    days: int,
) -> list[Train]:
    """Goods trains for one direction, spread over the given hours of each day.

    The hours are split into `per_day` equal slots, with one train at a random
    moment in each. `planned` is a run on an empty line, so a goods train's delay
    is the time it loses to everything else.
    """
    first, last = hours
    opening = ((last - first) % 24 or 24) * 60  # 22 to 6 is 8 hours; 0 to 24 is all day
    slot = opening / per_day if per_day else 0
    run_times = tuple(math.ceil(abs(b - a) / speed * 60) for a, b in zip(km, km[1:]))

    trains = []
    for day in range(days):
        for i in range(per_day):
            rng = random.Random(f"goods/{seed}/{direction}/{day}/{i}")
            ready = day * DAY + first * 60 + int((i + rng.random()) * slot)
            planned = [ready]
            for minutes in run_times:
                planned.append(planned[-1] + minutes)
            trains.append(
                Train(
                    name=f"G{direction}{i + 1:03d}/{day}",
                    ready=ready,
                    run_times=run_times,
                    type=GOODS,
                    planned=tuple(planned),
                    length=length,
                    stop_loss=STOP_LOSS,
                )
            )
    return trains
