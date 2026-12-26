"""The plain data the engine works with. No simulation logic here.

All times are whole minutes.
"""

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Corridor:
    """One direction of track. Segment i runs from stations[i] to stations[i + 1]."""

    stations: tuple[str, ...]
    loops: tuple[int, ...]  # number of loops at each station
    rule: str = "absolute"  # "absolute": one train per segment
    #                         "automatic": several trains, `headway` minutes apart
    headway: int = 0
    stop_loss: int = 0  # extra minutes on the next segment after an unplanned stop


@dataclass(frozen=True)
class Stop:
    """A planned stop."""

    minutes: int  # shortest time the train must stand
    not_before: int  # planned departure; the train never leaves earlier


@dataclass(frozen=True)
class Train:
    name: str
    ready: int  # minute it is ready to leave the first station
    run_times: tuple[int, ...]  # fastest minutes on each segment
    type: str = ""
    stops: dict[int, Stop] = field(default_factory=dict)  # station index -> Stop
    planned: tuple[int, ...] = ()  # planned arrival at each station


@dataclass(frozen=True)
class Event:
    time: int
    kind: str  # "ready" (at the first station), "arrive", or "wake" (try again)
    train: str


@dataclass(frozen=True)
class Wait:
    train: str
    place: str  # a station, or "A-B" when stuck behind a train between stations
    start: int
    end: int
    reason: str  # segment_busy, headway, held_for_overtake or train_ahead
    blocked_by: str


@dataclass
class Result:
    # arrivals["Goods"]["C"] is the minute Goods reached C. First station excluded.
    arrivals: dict[str, dict[str, int]] = field(default_factory=dict)
    # departures["Goods"]["A"] is the minute Goods left A. Last station excluded.
    departures: dict[str, dict[str, int]] = field(default_factory=dict)
    waits: list[Wait] = field(default_factory=list)
    loop_stays: set[tuple[str, str]] = field(default_factory=set)  # (train, station)


@dataclass(frozen=True)
class State:
    """What a policy may look at. A policy must not change it."""

    now: int
    # Index of the last station each train reached, and of the last segment it
    # entered. Both are -1 for a train that is not ready yet.
    reached: dict[str, int]
    entered: dict[str, int]


# Asked whether `train`, standing at a station, should wait for another train.
# Returns the name of the train to wait for, or None to go.
Policy = Callable[[State, str], str | None]
