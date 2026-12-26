"""Measure a finished run, and check that it broke no rules."""

import pandas as pd

from railsim.model import Corridor, Result, Train


def exit_delays(corridor: Corridor, trains: list[Train], result: Result) -> pd.DataFrame:
    """One row per train: planned and actual exit, delay, and why it lost time.

    A negative delay means the train was early. `waited` counts minutes held up by
    other trains, `faults` minutes lost to its own faults or closed track.
    """
    waited = {train.name: 0 for train in trains}
    faults = {train.name: 0 for train in trains}
    for wait in result.waits:
        column = faults if wait.blocked_by is None else waited
        column[wait.train] += wait.end - wait.start
    last = corridor.stations[-1]
    rows = [
        {
            "train": train.name,
            "type": train.type,
            "planned": train.planned[-1],
            "actual": result.arrivals[train.name][last],
            "waited": waited[train.name],
            "faults": faults[train.name],
        }
        for train in trains
    ]
    table = pd.DataFrame(rows)
    table["delay"] = table["actual"] - table["planned"]
    return table


def find_violations(corridor: Corridor, result: Result) -> list[str]:
    """Check the log itself, without trusting the engine. An empty list means valid."""
    problems = []
    ends = corridor.stations[-1]
    orders = []  # trains in order of entry, per segment
    for segment, (a, b) in enumerate(zip(corridor.stations, corridor.stations[1:])):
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
                if min(out2 - out1, in2 - in1) < corridor.headway_on(segment):
                    problems.append(f"too close together, {where}")

        for name, departures in result.departures.items():
            for block in corridor.blocks:
                if corridor.stations[block.segment] == a and block.start <= departures[a] < block.end:
                    problems.append(f"entered closed track, {a}-{b}: {name}")
        if b == ends:
            for (_, in1, first), (_, in2, second) in zip(runs, runs[1:]):
                if in2 - in1 < corridor.arrival_gap:
                    problems.append(f"arrived too close together, {b}: {first} then {second}")

    # No station may hold more trains than it has tracks.
    limits = dict(zip(corridor.stations[1:-1], (1 + n for n in corridor.loops[1:-1])))
    if corridor.platforms is not None:
        limits[ends] = corridor.platforms
    for station, limit in limits.items():
        changes = []
        for name, departures in result.departures.items():
            if station in departures:
                changes += [(result.arrivals[name][station], 1), (departures[station], -1)]
        standing = 0
        for minute, change in sorted(changes):  # -1 sorts first: leaving makes room
            standing += change
            if standing > limit:
                problems.append(f"more trains than tracks, {station} at minute {minute}")

    # At a station, a train may only be overtaken while standing in a loop.
    for station, before, after in zip(corridor.stations[1:], orders, orders[1:]):
        position = {name: i for i, name in enumerate(after)}
        # Go backwards, remembering whoever left earliest of the trains behind.
        earliest = None
        for name in reversed(before):
            if earliest and position[earliest] < position[name]:
                if (name, station) not in result.loop_stays:
                    problems.append(f"overtaken outside a loop, {station}: {earliest} passed {name}")
            else:
                earliest = name
    return problems


def find_broken_stops(corridor: Corridor, trains: list[Train], result: Result) -> list[str]:
    """Check every planned stop: not left early, not cut short, and at a platform."""
    problems = []
    for train in trains:
        for i, stop in train.stops.items():
            station = corridor.stations[i]
            arrived = result.arrivals[train.name][station]
            left = result.departures[train.name][station]
            if left < stop.not_before:
                problems.append(f"left before its planned time, {station}: {train.name}")
            if left - arrived < stop.minutes:
                problems.append(f"stop cut short, {station}: {train.name}")
            in_loop = (train.name, station) in result.loop_stays
            with_platform = corridor.loop_platforms
            if in_loop and with_platform is not None and station not in with_platform:
                problems.append(f"stopped without a platform, {station}: {train.name}")
    return problems
