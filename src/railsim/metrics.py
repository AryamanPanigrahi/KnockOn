"""Measure a finished run, and check that it broke no rules."""

from collections import defaultdict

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


def find_violations(
    corridor: Corridor, result: Result, oncoming: Result | None = None
) -> list[str]:
    """Check the log itself, without trusting the engine. An empty list means valid.

    `oncoming` is the other direction's result if both share a third track. After a
    train has come the other way the stretch was empty, so no gap is needed there.
    """

    def came_between(a: str, b: str, cleared: int, entered: int) -> bool:
        return oncoming is not None and any(
            (name, b) in oncoming.third_runs
            and cleared <= times[b]
            and oncoming.arrivals[name][a] <= entered
            for name, times in oncoming.departures.items()
            if b in times
        )

    problems = []
    ends = corridor.stations[-1]
    orders = []  # per segment: {True (third track) or False: trains in order of entry}
    for segment, (a, b) in enumerate(zip(corridor.stations, corridor.stations[1:])):
        runs = sorted(
            (result.departures[name][a], result.arrivals[name][b], name)
            for name in result.departures
            if a in result.departures[name]  # some trains join or leave partway
        )
        by_track = {
            third: [run for run in runs if ((run[2], a) in result.third_runs) == third]
            for third in (False, True)
        }
        if by_track[True] and not (corridor.third_track or segment in corridor.fourth_on):
            problems.append(f"used a third track that is not there, {a}-{b}")
        orders.append({third: [name for _, _, name in on] for third, on in by_track.items()})
        for third, on_track in by_track.items():
            shared = third and corridor.third_track and segment not in corridor.fourth_on
            for (out1, in1, first), (out2, in2, second) in zip(on_track, on_track[1:]):
                where = f"{a}-{b}: {first} then {second}"
                if in2 < in1:
                    problems.append(f"passed between stations, {where}")
                if corridor.rule == "absolute" and out2 < in1:
                    problems.append(f"two trains on one segment, {where}")
                if corridor.rule == "automatic":
                    too_close = min(out2 - out1, in2 - in1) < corridor.headway_on(segment)
                    if too_close and not (shared and came_between(a, b, in1, out2)):
                        problems.append(f"too close together, {where}")
                if b == ends and in2 - in1 < corridor.arrival_gap:
                    problems.append(f"arrived too close together, {b}: {first} then {second}")

        for departed, _, name in by_track[False]:  # faults close the own track only
            for block in corridor.blocks:
                if corridor.stations[block.segment] == a and block.start <= departed < block.end:
                    problems.append(f"entered closed track, {a}-{b}: {name}")
        if b == ends and corridor.tracks_meet_at_end:
            arrivals = sorted((arrived, name) for _, arrived, name in runs)
            for (in1, first), (in2, second) in zip(arrivals, arrivals[1:]):
                if in2 - in1 < corridor.arrival_gap:
                    problems.append(f"arrived too close together, {b}: {first} then {second}")

    # No station may hold more trains than it has tracks.
    limits = {
        corridor.stations[i]: 1 + corridor.loops[i] + (corridor.third_track or _fourth_at(corridor, i))
        for i in range(1, len(corridor.stations) - 1)
    }
    if corridor.platforms is not None:
        limits[ends] = corridor.platforms
    for station, limit in limits.items():
        changes = []
        for name, departures in result.departures.items():
            if station in departures and station in result.arrivals[name]:
                changes += [(result.arrivals[name][station], 1), (departures[station], -1)]
        standing = 0
        for minute, change in sorted(changes):  # -1 sorts first: leaving makes room
            standing += change
            if standing > limit:
                problems.append(f"more trains than tracks, {station} at minute {minute}")

    # At a station, a train may only be overtaken by one using the same track before
    # and after if it stands aside: in a loop, or on the other track.
    for station, before, after in zip(corridor.stations[1:], orders, orders[1:]):
        for on_third in (False, True):
            position = {name: i for i, name in enumerate(after[on_third])}
            # Go backwards, remembering whoever left earliest of the trains behind.
            earliest = None
            for name in reversed([n for n in before[on_third] if n in position]):
                if earliest and position[earliest] < position[name]:
                    stood_on_third = (name, station) in result.third_stays
                    aside = (name, station) in result.loop_stays or stood_on_third != on_third
                    if not aside:
                        problems.append(
                            f"overtaken outside a loop, {station}: {earliest} passed {name}"
                        )
                else:
                    earliest = name
    return problems


def _fourth_at(corridor: Corridor, station: int) -> bool:
    """Does the fourth track run through this station?"""
    return {station - 1, station} <= corridor.fourth_on


def find_head_on(one: tuple[Corridor, Result], other: tuple[Corridor, Result]) -> list[str]:
    """Check a third track shared by both directions: never two ways at once."""

    def times(corridor: Corridor, result: Result) -> dict:
        """place -> [(from, until, train)] on the third track. A station is a set of one."""
        found = defaultdict(list)
        for segment, (a, b) in enumerate(zip(corridor.stations, corridor.stations[1:])):
            if segment in corridor.fourth_on:
                continue  # each direction has its own second track here
            for name in result.departures:
                if (name, a) in result.third_runs:
                    found[frozenset((a, b))].append(
                        (result.departures[name][a], result.arrivals[name][b], name)
                    )
        for (name, station), cleared in result.third_stays.items():
            if _fourth_at(corridor, corridor.stations.index(station)):
                continue
            found[frozenset((station,))].append((result.arrivals[name][station], cleared, name))
        return found

    mine, theirs = times(*one), times(*other)
    problems = []
    for place in mine.keys() & theirs.keys():
        for start, end, name in mine[place]:
            for other_start, other_end, other_name in theirs[place]:
                if start < other_end and other_start < end:
                    problems.append(f"head-on, {'-'.join(sorted(place))}: {name} and {other_name}")
    return problems


def time_lost(corridor: Corridor, train: Train, result: Result) -> int:
    """Minutes lost to other trains and closed track, up to where the train leaves.

    Compares its real arrival with the same journey on an empty line, with the same
    late entry, longer stops and slow running. So it is never negative, and it is
    the part of a delay that more track could remove.
    """
    end = len(corridor.stations) - 1 if train.end is None else train.end
    time = train.ready
    for i in range(train.start, end):
        stop = train.stops.get(i)
        if stop:
            longer = stop.minutes + train.longer_stops.get(i, 0)
            time = max(stop.not_before, time + longer)
        time += train.run_times[i] + train.slow_runs.get(i, 0)
    return result.arrivals[train.name][corridor.stations[end]] - time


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
