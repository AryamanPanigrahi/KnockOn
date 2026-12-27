"""The simulator core: jump from event to event and decide which trains move.

Still simplified: any number of trains can wait to enter the corridor, and any
number can queue on a segment outside a full station.

With a third track, trains can change track at every station, and an oncoming
train may enter a stretch of it as soon as the last one has left.
"""

import heapq
from collections import defaultdict
from dataclasses import dataclass, field, replace
from types import MappingProxyType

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

    def next_time(self) -> int:
        return self._heap[0][0]

    def __len__(self) -> int:
        return len(self._heap)


# Why a train cannot move: (reason, train to blame, minute to try again).
# GO means nothing stops it. With no minute given, another event will wake it.
_Why = tuple[str | None, str | None, int | None]
GO: _Why = (None, None, None)


@dataclass
class _Block:
    """Why a train is not moving at the moment, and since when."""

    since: int
    reason: str | None = None
    blocked_by: str | None = None
    retry_at: int | None = None


@dataclass
class _Standing:
    """A train standing at a station: in a loop, on the third track or on the main line."""

    not_before: int  # planned stops: earliest minute it may leave
    in_loop: bool
    block: _Block
    has_waited: bool = False
    on_third: bool = False


@dataclass
class _Stretch:
    """One track between two stations."""

    trains: list[str] = field(default_factory=list)  # first to enter first
    towards: str | None = None  # where its latest train was heading
    last_entry: tuple[str, int] | None = None  # (train, minute)
    last_exit: tuple[str, int] | None = None
    clear_by: int = 0  # when its latest train should reach the end


class _ThirdTrack:
    """The third track. Two simulations share one of these if both directions use it."""

    def __init__(self) -> None:
        self.stretches: dict[frozenset, _Stretch] = defaultdict(_Stretch)
        self.standing: dict[str, str] = {}  # station -> train standing on it


class _Simulation:
    """One direction of one run. Use `simulate` or `simulate_pair` below."""

    def __init__(
        self,
        corridor: Corridor,
        trains: list[Train],
        policy: Policy,
        third: _ThirdTrack | None = None,
    ) -> None:
        if corridor.rule not in ("absolute", "automatic"):
            raise ValueError(f"Unknown segment rule: {corridor.rule}")
        self.corridor = corridor
        self.policy = policy
        self.trains = {train.name: train for train in trains}
        if len(self.trains) != len(trains):
            raise ValueError("Train names must be unique")

        self.now = 0
        self.view: State | None = None
        self.last_station = len(corridor.stations) - 1
        self.reached = {name: -1 for name in self.trains}
        self.entered = {name: -1 for name in self.trains}
        self.since = {name: train.ready for name, train in self.trains.items()}

        self.standing: dict[str, _Standing] = {}  # longest there first
        self.own = [_Stretch() for _ in range(self.last_station)]  # this direction's track
        self.third = third or (_ThirdTrack() if corridor.third_track else None)
        self.fourth = {segment: _Stretch() for segment in corridor.fourth_on}
        self.fourth_standing: dict[str, str] = {}  # like _ThirdTrack.standing
        self.running_on: dict[str, _Stretch] = {}  # train -> the track it is on
        self.last_arrival: tuple[str, int] | None = None  # at the last station
        self.at_signal: dict[str, _Block] = {}  # at the end of a segment, not yet let in
        self.free_loops = list(corridor.loops)
        self.main_line: dict[int, str] = {}  # station -> train standing on its main line
        self.on_platform: list[str] = []  # at the last station, longest there first

        self.result = Result(
            arrivals={name: {} for name in self.trains},
            departures={name: {} for name in self.trains},
        )
        self.queue = EventQueue()
        for train in trains:
            self.queue.add(Event(train.ready, "ready", train.name))

    def note_events(self, minute: int) -> None:
        """Part 1 of a minute: note everything that happens."""
        self.now = minute
        self.view = None
        if not self.queue or self.queue.next_time() != minute:
            return
        for event in self.queue.pop_next_minute():
            if event.kind == "ready":
                self._enter_corridor(event.train)
            elif event.kind == "arrive":
                self.at_signal[event.train] = _Block(self.now)
            elif event.kind == "platform_free":
                self._release_platform(event.train)

    def any_move(self) -> bool:
        """Part 2: let trains move. Leaving comes first: it makes room."""
        return self._any_leave() or self._any_arrive()

    def finish(self) -> Result:
        stuck = [*self.standing, *self.at_signal]
        if stuck:
            raise RuntimeError(f"Trains stuck with nothing left to happen: {stuck}")
        return self.result

    # ---------- Leaving a station ----------

    def _any_leave(self) -> bool:
        return any([self._try_to_leave(name) for name in list(self.standing)])

    def _try_to_leave(self, name: str) -> bool:
        """Send the train on if nothing stops it. Return True if it left."""
        stand = self.standing[name]
        place = self.corridor.stations[self.reached[name]]
        why, by_third = self._why_not_leave(name)
        if self._update_block(stand.block, name, place, why):
            stand.has_waited = True
        if why != GO:
            return False
        self._leave(name, by_third)
        return True

    def _why_not_leave(self, name: str) -> tuple[_Why, bool]:
        """What stops the train, and whether it leaves by the third track."""
        stand = self.standing[name]
        station = self.reached[name]  # also the number of the segment ahead

        # 1. The policy decides who goes first on this direction's own track.
        #    A train it holds back may still leave by the third track.
        hold_for = self.policy(self._view(), name)
        third: _Why | None = None
        if self._second_track(station) and stand.not_before <= self.now:
            third = self._why_not_enter(name, by_third=True)
            if third == GO and (hold_for or self._third_is_better(name)):
                return GO, True

        #    Being held needs a track others can pass; if there is no loop for
        #    this train, the policy is ignored.
        if hold_for and self._move_clear_of_main(name):
            return ("held_for_overtake", hold_for, third[2] if third else None), False

        # 2. A planned stop.
        if stand.not_before > self.now:
            return ("planned_stop", None, stand.not_before), False

        # 3. This direction's own track. If it is not free, also look again when
        #    the third track may be.
        reason, blocked_by, retry_at = self._why_not_enter(name, by_third=False)
        if reason and third and third[2] is not None:
            retry_at = min(third[2], retry_at or third[2])
        return (reason, blocked_by, retry_at), False

    def _second_track(self, segment: int) -> bool:
        return self.third is not None or segment in self.fourth

    def _stretch(self, segment: int, by_third: bool) -> _Stretch:
        """This direction's own track, or the second one it can use here."""
        if not by_third:
            return self.own[segment]
        if segment in self.fourth:  # nothing to share: the other direction has its own too
            return self.fourth[segment]
        return self.third.stretches[frozenset(self.corridor.stations[segment : segment + 2])]

    def _second_places(self, station: int) -> dict[str, str] | None:
        """Who stands on the second track at each station, or None if there is none here.

        Where the fourth track runs through a station, each direction has its own.
        """
        if station in self.fourth and station - 1 in self.fourth:
            return self.fourth_standing
        return self.third.standing if self.third else None

    def _why_not_enter(self, name: str, by_third: bool) -> _Why:
        """What stops the train from entering this track of the segment ahead."""
        station = self.reached[name]
        track = self._stretch(station, by_third)

        # 1. A train standing in the way that got here first. It may only be
        #    overtaken if it is in a loop, or on the other track.
        if by_third:
            standing = self._second_places(station)
            ahead = standing.get(self.corridor.stations[station]) if standing else None
            if ahead not in self.trains:
                ahead = None  # nobody, or a train of the other direction, which is past
        else:
            ahead = self.main_line.get(station)
        if ahead and ahead != name and self.since[ahead] < self.since[name]:
            return "train_ahead", ahead, None

        # 2. The track itself.
        if not by_third:
            for block in self.corridor.blocks:
                if block.segment == station and block.start <= self.now < block.end:
                    return "track_blocked", None, block.end
        same_way = track.towards in (None, self.corridor.stations[station + 1])
        if track.trains and not same_way:
            return "oncoming", track.trains[0], None
        if self.corridor.rule == "absolute" and track.trains:
            return "segment_busy", track.trains[0], None
        if self.corridor.rule == "automatic" and track.last_entry and same_way:
            last, minute = track.last_entry
            allowed = minute + self.corridor.headway_on(station)
            if allowed > self.now:
                return "headway", last, allowed
        return GO

    def _third_is_better(self, name: str) -> bool:
        """Would the train reach the next station sooner by the third track?

        If it makes no difference, goods trains take the third track and passenger
        trains their own. Like a dispatcher, this knows normal running times only.
        """
        station = self.reached[name]
        run = self.trains[name].run_times[station]
        gap = self.corridor.headway_on(station)

        def expected(by_third: bool) -> int:
            track = self._stretch(station, by_third)
            arrives = self.now + run
            return max(arrives, track.clear_by + gap) if track.trains else arrives

        by_own, by_third = expected(False), expected(True)
        reason, _, retry_at = self._why_not_enter(name, by_third=False)
        if reason:
            if retry_at is None:
                return True  # nobody knows when its own track will be free
            by_own = max(by_own, retry_at + run)
        if by_own == by_third:
            return self.trains[name].type == "Goods"
        return by_third < by_own

    def _view(self) -> State:
        """What the policy sees. The same object is reused until something changes."""
        if self.view is None:
            self.view = State(
                self.now,
                MappingProxyType(self.reached),
                MappingProxyType(self.entered),
                MappingProxyType(self.since),
            )
        return self.view

    def _move_clear_of_main(self, name: str) -> bool:
        """Put the train in a loop if it is not in one. False if it cannot be."""
        station = self.reached[name]
        if self._outside(name, station) or self.standing[name].in_loop:
            return True
        if not self._loop_free(name, station):
            return False
        self._leave_place(name, station)
        self.standing[name].in_loop, self.standing[name].on_third = True, False
        self._take_loop(name, station)
        return True

    def _outside(self, name: str, station: int) -> bool:
        """True where the train joins the corridor: it waits beside it, not on it."""
        return station == self.trains[name].start

    def _loop_free(self, name: str, station: int) -> bool:
        fits = self.trains[name].length <= self.corridor.loop_length
        return fits and self.free_loops[station] > 0 and self._loop_suits_stop(name, station)

    def _loop_suits_stop(self, name: str, station: int) -> bool:
        """A train that stops here for passengers needs a platform."""
        with_platform = self.corridor.loop_platforms
        return (
            with_platform is None
            or station not in self.trains[name].stops
            or self.corridor.stations[station] in with_platform
        )

    def _take_loop(self, name: str, station: int) -> None:
        self.free_loops[station] -= 1
        self.result.loop_stays.add((name, self.corridor.stations[station]))

    def _leave_place(self, name: str, station: int) -> None:
        """Free the loop or track on which the train stands."""
        if self.standing[name].in_loop:
            self.free_loops[station] += 1
        elif self.standing[name].on_third:
            place = self.corridor.stations[station]
            del self._second_places(station)[place]
            self.result.third_stays[name, place] = self.now
        elif not self._outside(name, station):
            del self.main_line[station]

    def _leave(self, name: str, by_third: bool) -> None:
        train = self.trains[name]
        segment = self.reached[name]
        self._leave_place(name, segment)
        stand = self.standing.pop(name)

        arrives = self.now + train.run_times[segment]
        if stand.has_waited and segment > train.start and segment not in train.stops:
            loss = self.corridor.stop_loss if train.stop_loss is None else train.stop_loss
            arrives += loss
        expected = arrives
        slow = train.slow_runs.get(segment, 0)
        if slow:
            self._log(name, self._segment_name(segment), arrives, arrives + slow, "own_fault", None)
            arrives += slow

        self.view = None
        self.entered[name] = segment
        self.since[name] = self.now
        track = self.running_on[name] = self._stretch(segment, by_third)
        gap = self.corridor.headway_on(segment)
        track.clear_by = max(expected, track.clear_by + gap) if track.trains else expected
        track.trains.append(name)
        track.last_entry = (name, self.now)
        towards = self.corridor.stations[segment + 1]
        if track.towards not in (None, towards):
            track.last_exit = None  # that train went the other way
        track.towards = towards
        if by_third:
            self.result.third_runs.add((name, self.corridor.stations[segment]))
        self.result.departures[name][self.corridor.stations[segment]] = self.now
        self.queue.add(Event(arrives, "arrive", name))

    # ---------- Reaching a station ----------

    def _enter_corridor(self, name: str) -> None:
        late = self.trains[name].late_entry
        start = self.trains[name].start
        place = self.corridor.stations[start]
        self._log(name, place, self.now - late, self.now, "own_fault", None)
        self._stand(name, station=start, in_loop=False)

    def _any_arrive(self) -> bool:
        return any([self._try_to_arrive(name) for name in list(self.at_signal)])

    def _try_to_arrive(self, name: str) -> bool:
        """Let the train into the next station if there is room. True if it got in."""
        segment = self.entered[name]
        why = self._why_not_arrive(name)
        self._update_block(self.at_signal[name], name, self._segment_name(segment), why)
        if why != GO:
            return False
        self._arrive(name)
        return True

    def _why_not_arrive(self, name: str) -> _Why:
        segment = self.entered[name]
        station = segment + 1

        # 1. Nobody passes between stations.
        track = self.running_on[name]
        position = track.trains.index(name)
        if position > 0:
            return "headway", track.trains[position - 1], None

        # 2. A safe gap behind the last train to arrive.
        gap = self.corridor.headway_on(segment) if self.corridor.rule == "automatic" else 0
        before = track.last_exit
        if station == self.last_station:
            gap = max(gap, self.corridor.arrival_gap)
            if self._second_track(segment) and self.corridor.tracks_meet_at_end:
                before = self.last_arrival
        if before:
            last, minute = before
            if minute + gap > self.now:
                return "headway", last, minute + gap

        # 3. Room at the station. A train that leaves the corridor here needs none.
        if station == self.trains[name].end:
            return GO
        if station == self.last_station:
            limit = self.corridor.platforms
            if self._needs_platform(name) and limit is not None:
                if len(self.on_platform) >= limit:
                    return "platform_full", self.on_platform[0], None
        elif self._find_place(name, station) is None:
            if self.free_loops[station] > 0 and not self._loop_suits_stop(name, station):
                return "platform_full", self.main_line[station], None
            return "loop_full", self.main_line[station], None
        return GO

    def _find_place(self, name: str, station: int) -> str | None:
        """Where the train can stand: straight ahead, else a loop, else the other track."""
        free = {"main": station not in self.main_line, "loop": self._loop_free(name, station)}
        order = ["main", "loop"]
        second = self._second_places(station)
        if second is not None:
            free["third"] = self.corridor.stations[station] not in second
            by_third = self.running_on[name] is not self.own[station - 1]
            order = ["third", "loop", "main"] if by_third else ["main", "loop", "third"]
        return next((place for place in order if free[place]), None)

    def _arrive(self, name: str) -> None:
        segment = self.entered[name]
        station = segment + 1
        self.view = None
        del self.at_signal[name]
        place = self._find_place(name, station) if station < self.last_station else None
        track = self.running_on.pop(name)
        track.trains.remove(name)
        track.last_exit = (name, self.now)
        self.result.arrivals[name][self.corridor.stations[station]] = self.now

        if station == self.trains[name].end:
            # Policies must see it as past everybody, not as standing here
            self.entered[name] = self.reached[name] = self.last_station
            self.since[name] = self.now
            return
        if station < self.last_station:
            if place == "loop":
                self._take_loop(name, station)
            elif place == "third":
                self._second_places(station)[self.corridor.stations[station]] = name
            else:
                self.main_line[station] = name
            self._stand(name, station, in_loop=place == "loop")
            self.standing[name].on_third = place == "third"
            return

        self.last_arrival = (name, self.now)
        self.reached[name], self.since[name] = station, self.now
        if self._needs_platform(name):
            stop = self.trains[name].stops[station]
            self.on_platform.append(name)
            leaves = max(stop.not_before, self.now + stop.minutes)
            self.queue.add(Event(leaves, "platform_free", name))

    def _stand(self, name: str, station: int, in_loop: bool) -> None:
        self.reached[name], self.since[name] = station, self.now
        leave_at = self.now
        stop = self.trains[name].stops.get(station)
        if stop:
            normal = max(stop.not_before, self.now + stop.minutes)
            longer = stop.minutes + self.trains[name].longer_stops.get(station, 0)
            leave_at = max(stop.not_before, self.now + longer)
            place = self.corridor.stations[station]
            self._log(name, place, normal, leave_at, "own_fault", None)
        self.standing[name] = _Standing(leave_at, in_loop, _Block(self.now))

    def _needs_platform(self, name: str) -> bool:
        return self.last_station in self.trains[name].stops

    def _release_platform(self, name: str) -> None:
        self.on_platform.remove(name)
        self.result.departures[name][self.corridor.stations[-1]] = self.now

    # ---------- The log ----------

    def _segment_name(self, segment: int) -> str:
        return "-".join(self.corridor.stations[segment : segment + 2])

    def _log(
        self, name: str, place: str, start: int, end: int, reason: str, by: str | None
    ) -> None:
        if end > start:
            self.result.waits.append(Wait(name, place, start, end, reason, by))

    def _update_block(self, block: _Block, name: str, place: str, why: _Why) -> bool:
        """Note why the train is not moving. If that changed, log the wait that ended.

        Return True if a wait was logged. Planned stops are not waits.
        """
        reason, blocked_by, retry_at = why
        if retry_at is not None and retry_at != block.retry_at:
            block.retry_at = retry_at
            self.queue.add(Event(retry_at, "wake", name))
        if (reason, blocked_by) == (block.reason, block.blocked_by):
            return False
        waited = block.reason not in (None, "planned_stop") and self.now > block.since
        if waited:
            self._log(name, place, block.since, self.now, block.reason, block.blocked_by)
        block.since, block.reason, block.blocked_by = self.now, reason, blocked_by
        return waited


def _run(directions: list[_Simulation]) -> list[Result]:
    """Run one or two directions on the same clock until nothing is left to happen."""
    while any(direction.queue for direction in directions):
        minute = min(d.queue.next_time() for d in directions if d.queue)
        for direction in directions:
            direction.note_events(minute)
        # One train moving can release another, so go round until nobody moves.
        while any([direction.any_move() for direction in directions]):
            pass
    return [direction.finish() for direction in directions]


def simulate(corridor: Corridor, trains: list[Train], policy: Policy) -> Result:
    """Run every train to the last station and record arrivals and waits."""
    return _run([_Simulation(corridor, trains, policy)])[0]


# One direction: its corridor, its trains and its policy.
Direction = tuple[Corridor, list[Train], Policy]


def simulate_pair(one: Direction, other: Direction) -> list[Result]:
    """Run both directions together, sharing one third track."""
    if not {train.name for train in one[1]}.isdisjoint(train.name for train in other[1]):
        raise ValueError("Train names must be unique across both directions")
    third = _ThirdTrack()
    return _run([_Simulation(*one, third), _Simulation(*other, third)])


def foresee(corridor: Corridor, trains: list[Train], state: State, policy: Policy) -> Result:
    """What would happen from this moment on, if no new fault occurs?

    `trains` are those still to finish. Known faults are only visible through where
    the trains are now. The state does not say who is in a loop, so we assume that
    of several trains at a station, all but the last to arrive are. Nor does it say
    whether a moving train is still getting up to speed after a stop, so such a train
    may turn out a few minutes later than foreseen.
    """
    if corridor.third_track or corridor.fourth_on:
        raise NotImplementedError("Looking ahead does not know about extra tracks yet")
    clean = [
        replace(t, ready=max(state.now, t.planned[0]), late_entry=0, longer_stops={}, slow_runs={})
        for t in trains
    ]
    sim = _Simulation(replace(corridor, blocks=(), platforms=None), clean, policy)
    sim.now, sim.queue = state.now, EventQueue()

    for name in sorted(state.since, key=state.since.__getitem__):
        at, minute = state.reached[name], state.since[name]
        running = at >= 0 and state.entered[name] == at
        if running:
            sim.own[at].last_entry = (name, minute)
        elif at > 0:
            sim.own[at - 1].last_exit = (name, minute)
        if name not in sim.trains:
            continue

        train = sim.trains[name]
        if at < 0:
            sim.queue.add(Event(train.ready, "ready", name))
            continue
        sim.reached[name], sim.entered[name], sim.since[name] = at, state.entered[name], minute
        if running:
            sim.own[at].trains.append(name)
            sim.running_on[name] = sim.own[at]
            sim.queue.add(Event(max(state.now, minute + train.run_times[at]), "arrive", name))
            continue
        stop = train.stops.get(at)
        leave_at = max(stop.not_before, minute + stop.minutes) if stop else minute
        if at > 0:
            if at in sim.main_line:  # whoever was here before must be in a loop
                sim.standing[sim.main_line[at]].in_loop = True
                sim.free_loops[at] -= 1
            sim.main_line[at] = name
        has_waited = minute < state.now and not stop
        sim.standing[name] = _Standing(leave_at, False, _Block(state.now), has_waited)
        sim.queue.add(Event(state.now, "wake", name))
    return _run([sim])[0]
