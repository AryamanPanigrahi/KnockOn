"""Turn the timetable into a Corridor and Trains the engine can run.

Every constant marked "assumption" is listed in ASSUMPTIONS.md.
"""

import math
import random

import pandas as pd

from railsim.data import DAY, STATIONS, segment_times
from railsim.model import Corridor, Stop, Train

# Km from Sasaram along the track, measured on OpenStreetMap
# (c) OpenStreetMap contributors, ODbL. Extract of 2026-12-26.
KM = dict(
    zip(
        STATIONS,
        [0.0, 7.9, 13.6, 18.8, 25.3, 34.2, 42.1, 47.5, 56.5, 62.0, 68.2, 76.3, 84.8, 93.4, 102.3],
    )
)

MAX_SPEED = 130  # km/h
FAST_PERCENTILE = 0.1  # assumption
HEADWAY = 4  # minutes, assumption
STOP_LOSS = 2  # minutes, assumption
LOOPS = 1  # per station and direction, assumption
# Stations whose loop has a platform, assumption: all of them. With fewer, the
# model cannot reproduce the timetable on an ordinary day.
LOOP_PLATFORMS = frozenset(STATIONS)
LOOP_LENGTH = 700  # metres, assumption
PLATFORMS = {"W": 4, "E": 2}  # at DDU and Sasaram for trains arriving here, assumption
ARRIVAL_GAP = 5  # minutes between arrivals at the last station, assumption
TERMINATING = 30  # minutes a train ending here keeps its platform, assumption


def make_corridor(direction: str, rule: str = "automatic", headway: int = HEADWAY) -> Corridor:
    stations = STATIONS if direction == "W" else STATIONS[::-1]
    return Corridor(
        stations=tuple(stations),
        loops=(LOOPS,) * len(stations),
        rule=rule,
        headway=headway,
        stop_loss=STOP_LOSS,
        loop_length=LOOP_LENGTH,
        loop_platforms=LOOP_PLATFORMS,
        platforms=PLATFORMS[direction],
        arrival_gap=ARRIVAL_GAP,
    )


def same_slot(a: list[int], b: list[int]) -> bool:
    """True if two timetables are too alike to run on the same day.

    Either they enter within a minute of each other, or they are within a minute
    of each other at half or more of the stations.
    """
    gaps = [abs(x - y) % DAY for x, y in zip(a, b)]
    close = [min(gap, DAY - gap) <= 1 for gap in gaps]
    return close[0] or sum(close) >= len(close) / 2


def pick_day(schedule: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Choose one plausible day: at random, keep one train from each shared slot.

    The source has no running days, so trains of different weekdays overlap.
    """
    departures = {
        key: group.sort_values("seq")["dep"].iloc[:-1].tolist()
        for key, group in schedule.groupby(["direction", "train"])
    }
    candidates = sorted(departures)
    random.Random(seed).shuffle(candidates)
    kept = []
    for direction, train in candidates:
        times = departures[direction, train]
        clash = any(
            direction == other_direction and same_slot(times, departures[other_direction, other])
            for other_direction, other in kept
        )
        if not clash:
            kept.append((direction, train))
    return schedule[schedule["train"].isin([train for _, train in kept])]


def fast_run_times(schedule: pd.DataFrame) -> dict[tuple[str, frozenset], int]:
    """Fastest realistic minutes per (train type, segment).

    A low percentile over BOTH directions, because the timetable towards DDU
    seems padded and the track is the same. Never faster than MAX_SPEED.
    """
    times = segment_times(schedule)
    times["segment"] = [frozenset(pair) for pair in zip(times["from"], times["to"])]
    fast = times.groupby(["type", "segment"])["minutes"].quantile(
        FAST_PERCENTILE, interpolation="lower"
    )
    result = {}
    for (train_type, segment), minutes in fast.items():
        a, b = segment
        limit = math.ceil(abs(KM[a] - KM[b]) / MAX_SPEED * 60)
        result[train_type, segment] = max(int(minutes), limit)
    return result


def make_trains(
    day: pd.DataFrame, direction: str, run_times: dict, days: int = 1
) -> list[Train]:
    """Build the trains of one direction, repeating the same day `days` times.

    Trains are named "number/day", for example "12301/0".
    """
    trains = []
    for number, group in day[day["direction"] == direction].groupby("train"):
        group = group.sort_values("seq")
        stations = group["station"].tolist()
        train_type = group["type"].iloc[0]
        arr, dep = group["arr"].tolist(), group["dep"].tolist()
        runs = tuple(
            run_times[train_type, frozenset(pair)] for pair in zip(stations, stations[1:])
        )
        for repeat in range(days):
            shift = repeat * DAY
            stops = {
                i: Stop(minutes=dep[i] - arr[i], not_before=dep[i] + shift)
                for i in range(1, len(stations) - 1)
                if dep[i] > arr[i]
            }
            # The last stop decides how long the train keeps its platform.
            end = len(stations) - 1
            if pd.isna(dep[end]):
                stops[end] = Stop(TERMINATING, arr[end] + TERMINATING + shift)
            elif dep[end] > arr[end]:
                stops[end] = Stop(dep[end] - arr[end], dep[end] + shift)
            trains.append(
                Train(
                    name=f"{number}/{repeat}",
                    ready=dep[0] + shift,
                    run_times=runs,
                    type=train_type,
                    stops=stops,
                    planned=tuple(t + shift for t in [dep[0], *arr[1:]]),
                )
            )
    return trains
