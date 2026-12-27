"""Dispatching policies. A policy looks at the state and never changes it.

A policy may use the timetable and normal running times, but not the faults: a
dispatcher cannot foresee those.
"""

from railsim.data import DAY
from railsim.model import Policy, State, Train

LOOK_BACK = 60  # minutes: how far behind a train `least_total_delay` looks


def fcfs(state: State, train: str) -> str | None:
    """First come, first served: never hold a train for another."""
    return None


def timetable_order(trains: list[Train]) -> Policy:
    """Keep the planned order: wait for any train planned to be ahead by the next station.

    Meant for undisturbed runs. If a train runs very late, others would wait for it.
    """
    # For each station, trains in planned order of arrival there.
    order = {
        station: sorted(trains, key=lambda train: train.planned[station])
        for station in range(1, len(trains[0].planned))
    }

    def policy(state: State, name: str) -> str | None:
        segment = state.reached[name]
        for other in order[segment + 1]:
            if other.name == name:
                return None
            if state.entered[other.name] < segment:
                return other.name
        return None

    return policy


def rank(train: Train) -> int:
    """Higher goes first. Stopping passenger trains also give way to faster ones."""
    return {"Goods": 0, "Pass": 1}.get(train.type, 2)


def passenger_first(trains: list[Train], headway: int) -> Policy:
    """Hold a train if a higher-ranked one would catch it before the next station."""
    by_name = {train.name: train for train in trains}
    in_order = sorted(trains, key=lambda train: train.planned[0])
    above = {  # rank -> every train ranked higher, in order of planned entry
        level: [train for train in in_order if rank(train) > level] for level in range(3)
    }

    # Many goods trains in one queue ask the same question. Remember the answers
    # until the engine shows us a new state.
    latest: State | None = None
    answers: dict[tuple[int, int, int], str | None] = {}

    def policy(state: State, name: str) -> str | None:
        nonlocal latest
        if state is not latest:
            latest = state
            answers.clear()
        train, segment = by_name[name], state.reached[name]
        question = (segment, rank(train), train.run_times[segment])
        if question not in answers:
            answers[question] = decide(state, train, segment)
        return answers[question]

    def decide(state: State, train: Train, segment: int) -> str | None:
        my_arrival = state.now + train.run_times[segment]
        for other in above[rank(train)]:
            if other.planned[0] >= my_arrival + headway:
                break  # this one and all later ones enter too late to matter
            if state.entered[other.name] >= segment or not uses(other, segment):
                continue  # already ahead, or never comes here
            reaches = expected_arrival(state, other, segment + 1)
            if reaches is not None and reaches < my_arrival + headway:
                return other.name
        return None

    return policy


def goods_first(trains: list[Train], headway: int) -> Policy:
    """Hold a passenger train that would get in the way of a goods train."""
    by_name = {train.name: train for train in trains}
    goods = sorted((t for t in trains if t.type == "Goods"), key=lambda train: train.planned[0])

    def policy(state: State, name: str) -> str | None:
        train, segment = by_name[name], state.reached[name]
        if train.type == "Goods":
            return None
        my_arrival = state.now + train.run_times[segment]
        for other in goods:
            if other.planned[0] >= my_arrival + headway:
                break
            if state.entered[other.name] >= segment or not uses(other, segment):
                continue
            reaches = expected_arrival(state, other, segment + 1)
            if reaches is None:
                continue
            leaves = reaches - other.run_times[segment]
            # In the way: too close in front of it here, or caught before the next station.
            if leaves < state.now + headway or reaches < my_arrival + headway:
                return other.name
        return None

    return policy


def night_freight(trains: list[Train], headway: int, first: int, last: int) -> Policy:
    """Goods trains go first from hour `first` to hour `last`, passenger trains otherwise."""
    by_night, by_day = goods_first(trains, headway), passenger_first(trains, headway)
    opening = (last - first) % 24 * 60

    def policy(state: State, name: str) -> str | None:
        in_window = (state.now - first * 60) % DAY < opening
        return (by_night if in_window else by_day)(state, name)

    return policy


def is_fast(train: Train) -> bool:
    return rank(train) == 2


def speed_grouping(trains: list[Train], patience: int) -> Policy:
    """Keep trains of similar speed together.

    If the last train ahead belongs to the other speed group, and another train of
    that group is about to follow it, let that one go first. No train waits longer
    than `patience` minutes for this at one station.
    """
    by_name = {train.name: train for train in trains}
    in_order = sorted(trains, key=lambda train: train.planned[0])
    group = {fast: [t for t in in_order if is_fast(t) == fast] for fast in (True, False)}

    latest: State | None = None
    answers: dict[tuple[int, bool], str | None] = {}

    def policy(state: State, name: str) -> str | None:
        nonlocal latest
        if state is not latest:
            latest = state
            answers.clear()
        if state.now - state.since[name] >= patience:
            return None
        question = (state.reached[name], is_fast(by_name[name]))
        if question not in answers:
            answers[question] = decide(state, *question)
        return answers[question]

    def decide(state: State, segment: int, fast: bool) -> str | None:
        ahead = [name for name, entered in state.entered.items() if entered == segment]
        if not ahead:
            return None  # no group in front to keep together
        if is_fast(by_name[max(ahead, key=state.since.__getitem__)]) == fast:
            return None  # I belong to the group in front
        for other in group[not fast]:
            if other.planned[0] > state.now + patience:
                break
            if state.entered[other.name] >= segment:
                continue
            reaches = expected_arrival(state, other, segment + 1)
            if reaches is not None and reaches - other.run_times[segment] <= state.now + patience:
                return other.name
        return None

    return policy


def least_total_delay(
    trains: list[Train], headway: int, passenger_weight: int, stop_loss: int
) -> Policy:
    """Hold a train only if that costs less delay in total than going first.

    One minute of a passenger train counts as `passenger_weight` goods minutes.
    The estimate counts this train and everyone up to an hour behind it, and assumes
    the order after this station stays the same until the end. So passing a goods
    train gains little if there is another one just ahead.
    """
    by_name = {train.name: train for train in trains}
    in_order = sorted(trains, key=lambda train: train.planned[0])
    weight = {t.name: 1 if t.type == "Goods" else passenger_weight for t in trains}
    # A strict order, so that two trains can never wait for each other: only wait
    # for a train that matters more, or matters the same and is faster.
    order = {t.name: (weight[t.name], -sum(t.run_times)) for t in trains}
    above = {  # the trains I may wait for, in order of planned entry
        mine: [t for t in in_order if order[t.name] > mine] for mine in set(order.values())
    }
    last = len(trains[0].run_times)

    latest: State | None = None
    answers: dict[tuple, str | None] = {}

    def policy(state: State, name: str) -> str | None:
        nonlocal latest
        if state is not latest:
            latest = state
            answers.clear()
        train, segment = by_name[name], state.reached[name]
        # A train that already stands here has already paid for stopping.
        loss = stop_loss if train.stop_loss is None else train.stop_loss
        if state.since[name] < state.now or segment == 0 or segment in train.stops:
            loss = 0
        same_for = train.run_times if train.type == "Goods" else name
        question = (segment, same_for, loss)
        if question not in answers:
            answers[question] = decide(state, train, segment, loss)
        return answers[question]

    def decide(state: State, train: Train, segment: int, loss: int) -> str | None:
        my_arrival = state.now + train.run_times[segment]

        def coming(candidates: list[Train], before: int) -> list[tuple[int, str]]:
            """(arrival at the next station, name) of trains due there after I leave."""
            found = []
            for other in candidates:
                if other.planned[0] >= before:
                    break
                if other.name == train.name or state.entered[other.name] >= segment:
                    continue
                reaches = expected_arrival(state, other, segment + 1)
                if reaches is not None and reaches < before:
                    found.append((reaches, other.name))
            return sorted(found)

        # Those that would catch me, and that I may wait for.
        passing = coming(above[order[train.name]], my_arrival + headway)
        if not passing:
            return None
        behind = coming(in_order, my_arrival + LOOK_BACK)

        ends = {name: expected_arrival(state, by_name[name], last) for _, name in behind}
        my_end = expected_arrival(state, train, last)
        # Nobody can finish before the trains already ahead.
        clear = headway + max(
            (
                expected_arrival(state, by_name[name], last)
                for name, entered in state.entered.items()
                if entered >= segment and state.reached[name] < last
            ),
            default=state.now - headway,
        )

        def cost(count: int) -> int:
            """Weighted delay of everyone if the first `count` trains pass me."""
            lost = 0
            if count:
                reaches, name = passing[count - 1]
                leaves = reaches - by_name[name].run_times[segment] + headway
                lost = max(0, leaves - state.now) + loss
            first = [name for _, name in passing[:count]]
            rest = [name for _, name in behind if name not in first]
            total, free_from = 0, clear
            for name in [*first, train.name, *rest]:
                end = my_end if name == train.name else ends[name]
                arrives = max(end + (lost if name == train.name else 0), free_from)
                total += weight[name] * (arrives - end)
                free_from = arrives + headway
            return total

        best = min(range(len(passing) + 1), key=cost)  # a tie means go
        return passing[0][1] if best else None

    return policy


def uses(train: Train, segment: int) -> bool:
    """Some trains join or leave partway, so they never run on every segment."""
    return train.start <= segment and (train.end is None or segment < train.end)


def expected_arrival(state: State, train: Train, station: int) -> int | None:
    """When the train should reach the station if nothing else holds it up.

    None if it is overdue at the first station: nobody knows when it will come.
    """
    at, entered = state.reached[train.name], state.entered[train.name]
    if at < 0:  # not here yet
        if train.planned[0] < state.now:
            return None
        at, time = 0, train.planned[0]
    elif entered == at:  # running on segment `at`
        time = max(state.now, state.since[train.name] + train.run_times[at])
        at += 1
    else:  # standing at a station
        time = state.now
    for segment in range(at, station):
        stop = train.stops.get(segment)
        if stop:
            time = max(time + stop.minutes, stop.not_before)
        time += train.run_times[segment]
    return time
