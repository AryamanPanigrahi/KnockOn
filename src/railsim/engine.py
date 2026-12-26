"""The simulator core: jump from event to event and decide which trains move.

Simplified for now: any number of trains can stand at a station, and stopping,
starting and entering a loop cost no time.
"""

import heapq
from dataclasses import dataclass

from railsim.model import Corridor, Event, Policy, Result, State, Train, Wait


class EventQueue:
    """Holds future events and hands them back earliest first.

    Events at the same minute come back in the order they were added.
    """

    def __init__(self) -> None:
        self._heap = []
        self._added = 0  # counts every event ever added; used to break ties

    def add(self, event: Event) -> None:
        # heapq compares tuples left to right: time first, then the counter.
        # The counter is never equal, so it never has to compare two Events.
        heapq.heappush(self._heap, (event.time, self._added, event))
        self._added += 1

    def pop(self) -> Event:
        """Remove and return the earliest event."""
        _time, _order, event = heapq.heappop(self._heap)
        return event

    def pop_next_minute(self) -> list[Event]:
        """Remove and return every event that shares the earliest time."""
        events = [self.pop()]
        while self._heap and self._heap[0][0] == events[0].time:
            events.append(self.pop())
        return events

    def __len__(self) -> int:
        return len(self._heap)


def segment_blocker(segment: int, occupied: dict[int, str]) -> str | None:
    """The `absolute` rule: one train per segment.

    `occupied` maps a segment to the train on it; empty segments are absent.
    Return the name of the train in the way, or None if the segment is free.
    """
    return occupied.get(segment)


@dataclass
class _Standing:
    """A train standing at a station, and why it has not left yet."""

    since: int  # when the current reason began
    reason: str | None = None
    blocked_by: str | None = None
    in_loop: bool = False


def simulate(corridor: Corridor, trains: list[Train], policy: Policy) -> Result:
    """Run every train to the last station and record arrivals and waits."""
    by_name = {train.name: train for train in trains}
    last_station = len(corridor.stations) - 1

    reached = {name: -1 for name in by_name}  # last station index per train
    occupied: dict[int, str] = {}  # segment -> train on it
    standing: dict[str, _Standing] = {}  # trains at a station, longest there first
    free_loops = list(corridor.loops)
    result = Result(arrivals={name: {} for name in by_name})

    queue = EventQueue()
    for train in trains:
        queue.add(Event(train.ready, "ready", train.name))

    while queue:
        # Part 1: update the world with everything that happens at this minute.
        events = queue.pop_next_minute()
        now = events[0].time
        for event in events:
            reached[event.train] += 1
            station = reached[event.train]
            if event.kind == "arrive":
                del occupied[station - 1]
                result.arrivals[event.train][corridor.stations[station]] = now
            if station < last_station:
                standing[event.train] = _Standing(since=now)

        # Part 2: decide, for each standing train, whether it leaves or waits.
        for name, stand in list(standing.items()):  # a copy, as we remove trains
            station = reached[name]  # also the number of the segment ahead

            # Holding needs a loop. With none free, the policy is ignored.
            hold_for = policy(State(now, dict(reached)), name)
            if hold_for and (stand.in_loop or free_loops[station] > 0):
                if not stand.in_loop:
                    stand.in_loop = True
                    free_loops[station] -= 1
                reason, blocked_by = "held_for_overtake", hold_for
            else:
                blocked_by = segment_blocker(station, occupied)
                reason = "segment_busy" if blocked_by else None

            # If the reason or blocker changed, close the old wait and log it.
            if (reason, blocked_by) != (stand.reason, stand.blocked_by):
                if stand.reason and now > stand.since:
                    place = corridor.stations[station]
                    result.waits.append(
                        Wait(name, place, stand.since, now, stand.reason, stand.blocked_by)
                    )
                stand.since, stand.reason, stand.blocked_by = now, reason, blocked_by

            if reason is None:  # nothing in the way: leave now
                del standing[name]
                if stand.in_loop:
                    free_loops[station] += 1
                occupied[station] = name
                arrival = now + by_name[name].run_times[station]
                queue.add(Event(arrival, "arrive", name))

    if standing:
        raise RuntimeError(f"Trains stuck with nothing left to happen: {list(standing)}")
    return result
