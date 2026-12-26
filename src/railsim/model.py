"""The plain data the engine works with. No simulation logic here."""

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Corridor:
    """One direction of track. Segment i runs from stations[i] to stations[i + 1]."""

    stations: tuple[str, ...]
    loops: tuple[int, ...]  # number of loops at each station


@dataclass(frozen=True)
class Train:
    name: str
    ready: int  # minute it is ready to leave the first station
    run_times: tuple[int, ...]  # minutes on each segment


@dataclass(frozen=True)
class Event:
    time: int
    kind: str  # "ready" (at the first station) or "arrive" (at the next one)
    train: str


@dataclass(frozen=True)
class Wait:
    train: str
    place: str
    start: int
    end: int
    reason: str  # "segment_busy" or "held_for_overtake" for now
    blocked_by: str


@dataclass
class Result:
    # arrivals["Goods"]["C"] is the minute Goods reached C. First station excluded.
    arrivals: dict[str, dict[str, int]] = field(default_factory=dict)
    waits: list[Wait] = field(default_factory=list)


@dataclass(frozen=True)
class State:
    """What a policy may look at. A policy must not change it."""

    now: int
    # Index of the last station each train reached. Not ready yet: -1.
    reached: dict[str, int]


# Asked whether `train`, standing at a station, should wait for another train.
# Returns the name of the train to wait for, or None to go.
Policy = Callable[[State, str], str | None]
