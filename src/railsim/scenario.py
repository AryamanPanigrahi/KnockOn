"""One place to describe a day and build everything the engine needs for it."""

from dataclasses import dataclass

import pandas as pd

from railsim.corridor import KM, fast_run_times, make_corridor, make_trains, pick_day
from railsim.faults import add_blocks, add_faults
from railsim.freight import make_goods
from railsim.model import Corridor, Policy, Train
from railsim.policies import fcfs, passenger_first, timetable_order


@dataclass(frozen=True)
class Scenario:
    """The knobs we turn. The defaults are assumptions, see ASSUMPTIONS.md."""

    goods_per_day: int = 0  # in each direction
    goods_speed: int = 55  # km/h on a clear line
    goods_length: int = 650  # metres
    goods_hours: tuple[int, int] = (0, 24)
    faults: bool = False
    seed: int = 0  # picks the day, the goods trains and the faults
    days: int = 3  # the same timetable repeated; measure the middle


class Timetable:
    """The cleaned schedule with its running times, worked out once and reused."""

    def __init__(self, schedule: pd.DataFrame) -> None:
        self.schedule = schedule
        self.run_times = fast_run_times(schedule)


def build(
    timetable: Timetable, direction: str, scenario: Scenario
) -> tuple[Corridor, list[Train]]:
    """Return the corridor and all trains of one direction."""
    corridor = make_corridor(direction)
    day = pick_day(timetable.schedule, scenario.seed)
    trains = make_trains(day, direction, timetable.run_times, scenario.days)
    trains += make_goods(
        direction,
        [KM[station] for station in corridor.stations],
        per_day=scenario.goods_per_day,
        speed=scenario.goods_speed,
        length=scenario.goods_length,
        hours=scenario.goods_hours,
        seed=scenario.seed,
        days=scenario.days,
    )
    if scenario.faults:
        trains = [add_faults(train, scenario.seed) for train in trains]
        corridor = add_blocks(corridor, scenario.seed, scenario.days)
    return corridor, trains


POLICIES = ("passenger_first", "fcfs", "timetable_order")


def make_policy(name: str, corridor: Corridor, trains: list[Train]) -> Policy:
    if name == "passenger_first":
        return passenger_first(trains, corridor.headway)
    if name == "timetable_order":
        return timetable_order(trains)
    if name == "fcfs":
        return fcfs
    raise ValueError(f"Unknown policy: {name}")
