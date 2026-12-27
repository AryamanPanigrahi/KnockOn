"""One place to describe a day and build everything the engine needs for it."""

from dataclasses import dataclass

import pandas as pd

from railsim.corridor import KM, fast_run_times, make_corridor, make_trains, pick_day
from railsim.faults import add_blocks, add_faults
from railsim.freight import make_goods
from railsim.model import Corridor, Policy, Train
from railsim.policies import (
    fcfs,
    least_total_delay,
    night_freight,
    passenger_first,
    speed_grouping,
    timetable_order,
)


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


# Some rules have settings after a colon: hours, minutes of patience, or how many
# goods minutes one passenger minute is worth.
POLICIES = (
    "passenger_first",
    "fcfs",
    "speed_grouping:5",
    "night_freight:22-6",
    "night_freight:10-18",
    "least_total_delay:1",
    "least_total_delay:3",
    "least_total_delay:10",
    "timetable_order",
)


def make_policy(name: str, corridor: Corridor, trains: list[Train]) -> Policy:
    kind, _, setting = name.partition(":")
    if kind == "passenger_first":
        return passenger_first(trains, corridor.headway)
    if kind == "timetable_order":
        return timetable_order(trains)
    if kind == "fcfs":
        return fcfs
    if kind == "speed_grouping":
        return speed_grouping(trains, int(setting))
    if kind == "night_freight":
        first, last = setting.split("-")
        return night_freight(trains, corridor.headway, int(first), int(last))
    if kind == "least_total_delay":
        return least_total_delay(trains, corridor.headway, int(setting), corridor.stop_loss)
    if kind in ("plan_ahead", "try_rules"):  # needs OR-Tools, so only load it when asked for
        from railsim.planner import EFFORT, plan_ahead

        # try_rules is the same planner without the solver's search.
        effort = EFFORT if kind == "plan_ahead" else 0
        return plan_ahead(corridor, trains, int(setting), effort)
    raise ValueError(f"Unknown policy: {name}")
