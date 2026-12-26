"""The simulator core: jump from event to event and decide which trains move.

Still simplified: any number of trains can queue at a station on the main line,
and trains leave the model as soon as they reach the last station.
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


@dataclass(frozen=True)
class Passage:
    """The latest train to enter a segment."""

    train: str
    entered: int
    arrives: int


def earliest_entry(corridor: Corridor, last: Passage | None) -> int:
    """The segment rule: the first minute another train may enter."""
    if last is None:
        return 0
    if corridor.rule == "absolute":
        return last.arrives
    return last.entered + corridor.headway


@dataclass
class _Standing:
    """A train standing at a station, and why it has not left yet."""

    not_before: int  # planned stops: earliest minute it may leave
    since: int  # when the current reason began
    own_track: bool  # in a loop, or at the first station: others can pass it
    reason: str | None = None
    blocked_by: str | None = None
    has_waited: bool = False


class _Simulation:
    """The state of one run. Use `simulate` below."""

    def __init__(self, corridor: Corridor, trains: list[Train], policy: Policy) -> None:
        if corridor.rule not in ("absolute", "automatic"):
            raise ValueError(f"Unknown segment rule: {corridor.rule}")
        self.corridor = corridor
        self.policy = policy
        self.trains = {train.name: train for train in trains}
        if len(self.trains) != len(trains):
            raise ValueError("Train names must be unique")

        self.now = 0
        self.reached = {name: -1 for name in self.trains}
        self.entered = {name: -1 for name in self.trains}
        self.standing: dict[str, _Standing] = {}  # longest there first
        self.last_on: dict[int, Passage] = {}  # segment -> latest train
        self.free_loops = list(corridor.loops)
        self.result = Result(
            arrivals={name: {} for name in self.trains},
            departures={name: {} for name in self.trains},
        )
        self.queue = EventQueue()
        for train in trains:
            self.queue.add(Event(train.ready, "ready", train.name))

    def run(self) -> Result:
        while self.queue:
            # Part 1: update the world with everything that happens this minute.
            events = self.queue.pop_next_minute()
            self.now = events[0].time
            for event in events:
                if event.kind != "wake":
                    self._reach_next_station(event.train)

            # Part 2: let trains leave. One leaving can release another, so
            # go round again until nobody moves.
            while any([self._try_to_leave(name) for name in list(self.standing)]):
                pass

        if self.standing:
            raise RuntimeError(
                f"Trains stuck with nothing left to happen: {list(self.standing)}"
            )
        return self.result

    def _reach_next_station(self, name: str) -> None:
        self.reached[name] += 1
        station = self.reached[name]
        if station > 0:
            self.result.arrivals[name][self.corridor.stations[station]] = self.now
        if station == len(self.corridor.stations) - 1:
            return  # finished
        stop = self.trains[name].stops.get(station)
        self.standing[name] = _Standing(
            not_before=max(stop.not_before, self.now + stop.minutes) if stop else self.now,
            since=self.now,
            own_track=station == 0,
        )

    def _try_to_leave(self, name: str) -> bool:
        """Send the train on if nothing stops it. Return True if it left."""
        stand = self.standing[name]
        reason, blocked_by, retry_at = self._why_wait(name)

        # If the reason or blocker changed, close the old wait and log it.
        if (reason, blocked_by) != (stand.reason, stand.blocked_by):
            self._log_wait(name)
            stand.since, stand.reason, stand.blocked_by = self.now, reason, blocked_by
            if retry_at is not None:
                self.queue.add(Event(retry_at, "wake", name))

        if reason is not None:
            return False
        self._leave(name)
        return True

    def _why_wait(self, name: str) -> tuple[str | None, str | None, int | None]:
        """Return (reason, blocking train, minute to try again).

        All None means go. With no minute given, another event will wake it.
        """
        stand = self.standing[name]
        station = self.reached[name]  # also the number of the segment ahead

        # 1. The policy. Being held needs a track others can pass; with no loop
        #    free, the policy is ignored.
        state = State(self.now, dict(self.reached), dict(self.entered))
        hold_for = self.policy(state, name)
        if hold_for and self._move_clear_of_main(name):
            return "held_for_overtake", hold_for, None

        # 2. A planned stop.
        if stand.not_before > self.now:
            return "planned_stop", None, stand.not_before

        # 3. A train that got here first and is still on the main line.
        if not stand.own_track:
            for other, other_stand in self.standing.items():
                if other == name:
                    break  # everyone after this arrived later
                if self.reached[other] == station and not other_stand.own_track:
                    return "train_ahead", other, None

        # 4. The segment ahead.
        last = self.last_on.get(station)
        entry = earliest_entry(self.corridor, last)
        if entry > self.now:
            reason = "segment_busy" if self.corridor.rule == "absolute" else "headway"
            return reason, last.train, entry
        return None, None, None

    def _move_clear_of_main(self, name: str) -> bool:
        """Put the train in a loop if it is not in one. False if none is free."""
        stand = self.standing[name]
        station = self.reached[name]
        if not stand.own_track:
            if self.free_loops[station] == 0:
                return False
            self.free_loops[station] -= 1
            stand.own_track = True
            self.result.loop_stays.add((name, self.corridor.stations[station]))
        return True

    def _log_wait(self, name: str) -> None:
        stand = self.standing[name]
        if stand.blocked_by and self.now > stand.since:  # planned stops have no blocker
            stand.has_waited = True
            place = self.corridor.stations[self.reached[name]]
            self.result.waits.append(
                Wait(name, place, stand.since, self.now, stand.reason, stand.blocked_by)
            )

    def _leave(self, name: str) -> None:
        train = self.trains[name]
        stand = self.standing.pop(name)
        segment = self.reached[name]
        if stand.own_track and segment > 0:
            self.free_loops[segment] += 1

        arrives = self.now + train.run_times[segment]
        if stand.has_waited and segment > 0 and segment not in train.stops:
            arrives += self.corridor.stop_loss

        # Nobody passes between stations: a faster train follows the one ahead.
        last = self.last_on.get(segment)
        if self.corridor.rule == "automatic" and last:
            behind_last = last.arrives + self.corridor.headway
            if behind_last > arrives:
                place = "-".join(self.corridor.stations[segment : segment + 2])
                self.result.waits.append(
                    Wait(name, place, arrives, behind_last, "headway", last.train)
                )
                arrives = behind_last

        self.entered[name] = segment
        self.last_on[segment] = Passage(name, self.now, arrives)
        self.result.departures[name][self.corridor.stations[segment]] = self.now
        self.queue.add(Event(arrives, "arrive", name))


def simulate(corridor: Corridor, trains: list[Train], policy: Policy) -> Result:
    """Run every train to the last station and record arrivals and waits."""
    return _Simulation(corridor, trains, policy).run()
