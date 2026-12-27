"""The plain data the engine works with. No simulation logic here.

All times are whole minutes.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Block:
    """A fault that closes a segment: nothing may enter it from start until end."""

    segment: int
    start: int
    end: int


@dataclass(frozen=True)
class Corridor:
    """One direction of track. Segment i runs from stations[i] to stations[i + 1].

    Between the ends, a station holds one train on the main line plus one per
    loop. When it is full, trains queue outside, on the segment before it.
    """

    stations: tuple[str, ...]
    loops: tuple[int, ...]  # number of loops at each station
    rule: str = "absolute"  # "absolute": one train per segment
    #                         "automatic": several trains, `headway` minutes apart
    headway: int = 0
    headway_at: dict[int, int] = field(default_factory=dict)  # segment -> its own headway
    stop_loss: int = 0  # extra minutes on the next segment after an unplanned stop
    loop_length: int = 10_000  # metres; longer trains cannot use a loop
    # Stations whose loop has a platform; None = all. The main line always has one.
    # A train with a planned stop can only use a track with a platform.
    loop_platforms: frozenset[str] | None = None
    platforms: int | None = None  # at the last station; None = no limit
    arrival_gap: int = 0  # minutes between arrivals at the last station
    blocks: tuple[Block, ...] = ()  # these close this direction's own track only
    # A third track beside the whole corridor, open to this direction. To share it
    # with the other direction, run both with `simulate_pair`.
    third_track: bool = False
    # Segments where a fourth track gives this direction a second track of its own.
    fourth_on: frozenset[int] = frozenset()
    # Does the gap between arrivals at the last station count for both tracks
    # together (they meet before the platforms), or for each track by itself?
    tracks_meet_at_end: bool = False

    def headway_on(self, segment: int) -> int:
        return self.headway_at.get(segment, self.headway)


@dataclass(frozen=True)
class Stop:
    """A planned stop. At the last station: how long the train keeps its platform."""

    minutes: int  # shortest time the train must stand
    not_before: int  # planned departure; the train never leaves earlier


@dataclass(frozen=True)
class Train:
    name: str
    ready: int  # minute it is really ready to leave its first station
    run_times: tuple[int, ...]  # fastest minutes on each segment
    type: str = ""
    stops: dict[int, Stop] = field(default_factory=dict)  # station index -> Stop
    planned: tuple[int, ...] = ()  # planned arrival at each station
    length: int = 0  # metres
    stop_loss: int | None = None  # replaces the corridor's value if given
    # Station numbers where it joins and leaves the corridor, for trains that use a
    # bypass. Only for goods trains under `fcfs` or `passenger_first`: other rules
    # expect every train to run from end to end.
    start: int = 0
    end: int | None = None  # None = the last station
    # Faults. Policies must not look at these: a dispatcher cannot foresee them.
    late_entry: int = 0  # minutes, already included in `ready`
    longer_stops: dict[int, int] = field(default_factory=dict)  # station index -> minutes
    slow_runs: dict[int, int] = field(default_factory=dict)  # segment -> minutes


@dataclass(frozen=True)
class Event:
    time: int
    kind: str  # "ready" (at its first station), "arrive", "platform_free" or "wake"
    train: str


@dataclass(frozen=True)
class Wait:
    train: str
    place: str  # a station, or "A-B" when held up between stations
    start: int
    end: int
    # Caused by another train: segment_busy, headway, held_for_overtake,
    # train_ahead, loop_full, platform_full, oncoming (third track only).
    # Caused by a fault: own_fault, track_blocked.
    reason: str
    blocked_by: str | None  # None for faults


@dataclass
class Result:
    # arrivals["Goods"]["C"] is the minute Goods reached C. First station excluded.
    arrivals: dict[str, dict[str, int]] = field(default_factory=dict)
    # departures["Goods"]["A"] is the minute Goods left A. At the last station, it
    # is the minute the train gave up its platform, if it used one.
    departures: dict[str, dict[str, int]] = field(default_factory=dict)
    waits: list[Wait] = field(default_factory=list)
    loop_stays: set[tuple[str, str]] = field(default_factory=set)  # (train, station)
    # Third track: (train, station at the start of the stretch) for every stretch run
    # on it. For stations: (train, station) -> minute it cleared the third track there.
    third_runs: set[tuple[str, str]] = field(default_factory=set)
    third_stays: dict[tuple[str, str], int] = field(default_factory=dict)


@dataclass(frozen=True)
class State:
    """What a policy may look at. The three tables are read-only."""

    now: int
    # Index of the last station each train reached, and of the last segment it
    # entered. Both are -1 for a train that is not ready yet.
    reached: Mapping[str, int]
    entered: Mapping[str, int]
    since: Mapping[str, int]  # minute of its latest arrival or departure


# Asked whether `train`, standing at a station, should wait for another train.
# Returns the name of the train to wait for, or None to go.
Policy = Callable[[State, str], str | None]
