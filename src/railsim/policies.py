"""Dispatching policies. A policy looks at the state and never changes it.

A policy may use the timetable and normal running times, but not the faults: a
dispatcher cannot foresee those.
"""

from railsim.model import Policy, State, Train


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
            if state.entered[other.name] >= segment:
                continue  # already ahead
            reaches = expected_arrival(state, other, segment + 1)
            if reaches is not None and reaches < my_arrival + headway:
                return other.name
        return None

    return policy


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
