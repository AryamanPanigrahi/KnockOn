"""Measure a finished run, and check that it broke no rules."""

import pandas as pd

from railsim.model import Corridor, Result, Train


def exit_delays(corridor: Corridor, trains: list[Train], result: Result) -> pd.DataFrame:
    """One row per train: planned and actual exit, delay, and minutes blocked by others.

    A negative delay means the train was early.
    """
    blocked = {train.name: 0 for train in trains}
    for wait in result.waits:
        blocked[wait.train] += wait.end - wait.start
    last = corridor.stations[-1]
    rows = [
        {
            "train": train.name,
            "type": train.type,
            "planned": train.planned[-1],
            "actual": result.arrivals[train.name][last],
            "blocked": blocked[train.name],
        }
        for train in trains
    ]
    table = pd.DataFrame(rows)
    table["delay"] = table["actual"] - table["planned"]
    return table


def find_violations(corridor: Corridor, result: Result) -> list[str]:
    """Check the log itself, without trusting the engine. An empty list means valid."""
    problems = []
    orders = []  # trains in order of entry, per segment
    for a, b in zip(corridor.stations, corridor.stations[1:]):
        runs = sorted(
            (result.departures[name][a], result.arrivals[name][b], name)
            for name in result.departures
        )
        orders.append([name for _, _, name in runs])
        for (out1, in1, first), (out2, in2, second) in zip(runs, runs[1:]):
            where = f"{a}-{b}: {first} then {second}"
            if in2 < in1:
                problems.append(f"passed between stations, {where}")
            if corridor.rule == "absolute" and out2 < in1:
                problems.append(f"two trains on one segment, {where}")
            if corridor.rule == "automatic":
                if min(out2 - out1, in2 - in1) < corridor.headway:
                    problems.append(f"too close together, {where}")

    # At a station, a train may only be overtaken while standing in a loop.
    for station, before, after in zip(corridor.stations[1:], orders, orders[1:]):
        position = {name: i for i, name in enumerate(after)}
        for i, first in enumerate(before):
            for second in before[i + 1 :]:
                passed = position[second] < position[first]
                if passed and (first, station) not in result.loop_stays:
                    problems.append(f"overtaken outside a loop, {station}: {second} passed {first}")
    return problems
