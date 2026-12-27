"""M8: plan the next hours for all trains together, instead of one station at a time.

Uses the CP-SAT solver from OR-Tools. We describe three things and it searches:
  choices   which of two trains goes first on each segment
  rules     running times, gaps between trains, room at stations, planned stops
  goal      least total delay, a passenger minute counting `passenger_weight` times

The search starts from the best of the simple rules, each played forward from now by
the simulator. So the plan is never worse than theirs, as far as it can foresee.

The result is an order of trains for every segment. The policy only asks the
engine to keep that order, so the engine's safety rules always apply. Every few
minutes it plans again, because faults only show once they have happened.
"""

from ortools.sat.python import cp_model

from railsim.engine import foresee
from railsim.model import Corridor, Policy, State, Train
from railsim.policies import expected_arrival, fcfs, least_total_delay, passenger_first

LOOK_AHEAD = 90  # minutes: also plan for trains due to enter within this time
REPLAN = 20  # minutes between plans
EFFORT = 0.2  # how long to search, in the solver's own unit, so results are
#               repeatable; 0 = no search, just use the best simple rule
CLOSE = 30  # minutes: only trains this close to each other get a free choice of order
HORIZON = 24 * 60  # no train takes longer than this to finish


def plan_ahead(
    corridor: Corridor, trains: list[Train], passenger_weight: int, effort: float = EFFORT
) -> Policy:
    """A policy that follows a plan and renews it every REPLAN minutes."""
    by_name = {train.name: train for train in trains}
    backup = least_total_delay(trains, corridor.headway, passenger_weight, corridor.stop_loss)
    planned_at = None
    order: list[list[str]] | None = None

    def policy(state: State, name: str) -> str | None:
        nonlocal planned_at, order
        unknown = order is not None and name not in order[state.reached[name]]
        if planned_at is None or state.now - planned_at >= REPLAN or (
            unknown and state.now > planned_at
        ):
            order = make_plan(corridor, trains, state, passenger_weight, effort)
            planned_at = state.now
        segment = state.reached[name]
        if name not in order[segment]:
            return backup(state, name)  # not in the plan, for example because it was overdue
        for other in order[segment]:
            if other == name:
                return None
            overdue = state.reached[other] < 0 and by_name[other].planned[0] < state.now
            if state.entered[other] < segment and not overdue:
                return other
        return None

    return policy


def make_plan(
    corridor: Corridor, trains: list[Train], state: State, passenger_weight: int, effort: float
) -> list[list[str]]:
    """The best order found for every segment."""
    last = len(corridor.stations) - 1
    now = state.now
    model = cp_model.CpModel()

    # 1. Which trains: everyone on the line, and those due soon. A train that is
    #    overdue at the start is left out, since nobody knows when it will come.
    active = []
    for train in trains:
        on_line = 0 <= state.reached[train.name] < last
        due_soon = state.reached[train.name] < 0 and now <= train.planned[0] <= now + LOOK_AHEAD
        if on_line or due_soon:
            active.append(train)

    # A valid plan to start the search from: the best of the simple rules.
    hint_arrive, hint_leave = best_simple_plan(corridor, active, state, passenger_weight)
    if not effort:
        return _order(hint_leave, last)

    # 2. When each train arrives at and leaves each station.
    arrive: dict[tuple[str, int], object] = {}
    leave: dict[tuple[str, int], object] = {}
    first_segment = {}
    stops = {}  # (train, station) -> does it make an unplanned stop there?
    for train in active:
        name, at = train.name, state.reached[train.name]
        running = at >= 0 and state.entered[name] == at
        start = max(at, 0)
        first_segment[name] = start
        if running:
            leave[name, start] = state.since[name]
        else:
            arrive[name, start] = state.since[name] if at >= 0 else train.planned[0]
        for station in range(start, last + 1):
            if (name, station) not in arrive and not (running and station == start):
                arrive[name, station] = model.new_int_var(now, now + HORIZON, "")
            if station < last and (name, station) not in leave:
                leave[name, station] = model.new_int_var(now, now + HORIZON, "")

        for segment in range(start, last):
            run = train.run_times[segment]
            if running and segment == start:
                model.add(arrive[name, segment + 1] >= max(now, state.since[name] + run))
                continue
            here, away = arrive[name, segment], leave[name, segment]
            model.add(away >= here)
            stop = train.stops.get(segment)
            loss = corridor.stop_loss if train.stop_loss is None else train.stop_loss
            if stop:
                model.add(away >= here + stop.minutes)
                model.add(away >= stop.not_before)
            if stop or segment == 0 or not loss:
                model.add(arrive[name, segment + 1] >= away + run)
            elif at == segment and state.since[name] < now:  # already standing: loss is certain
                model.add(arrive[name, segment + 1] >= away + run + loss)
            else:
                stopped = stops[name, segment] = model.new_bool_var("")
                model.add(away == here).only_enforce_if(~stopped)
                model.add(arrive[name, segment + 1] >= away + run + loss * stopped)

    for variables, values in ((arrive, hint_arrive), (leave, hint_leave)):
        for key, variable in variables.items():
            if not isinstance(variable, int):
                model.add_hint(variable, values[key])
    for key, stopped in stops.items():
        model.add_hint(stopped, hint_leave[key] > hint_arrive[key])

    # 3. On every segment, one train of each pair goes first.
    free_run = {
        (t.name, s): state.since[t.name] if s == first_segment[t.name] and (t.name, s) not in arrive
        else expected_arrival(state, t, s)
        for t in active for s in range(first_segment[t.name], last + 1)
    }
    is_goods = {t.name: t.type == "Goods" for t in active}
    for i, a in enumerate(active):
        for b in active[i + 1 :]:
            for segment in range(max(first_segment[a.name], first_segment[b.name]), last):
                x, y = a.name, b.name
                gap_in = corridor.headway_on(segment)
                gap_out = max(gap_in, corridor.arrival_gap) if segment + 1 == last else gap_in
                on_it = [n for n in (x, y) if state.entered[n] == segment]
                before_in_hint = hint_leave[x, segment] < hint_leave[y, segment]
                difference = free_run[x, segment] - free_run[y, segment]
                if len(on_it) == 1:
                    choice = on_it[0] == x
                elif on_it or (is_goods[x] and is_goods[y]) or abs(difference) > CLOSE:
                    choice = before_in_hint  # not worth searching
                else:
                    choice = model.new_bool_var("")
                    model.add_hint(choice, before_in_hint)
                for before, after, applies in ((x, y, choice), (y, x, _opposite(choice))):
                    if applies is False:
                        continue
                    rules = [model.add(arrive[after, segment + 1] >= arrive[before, segment + 1] + gap_out)]
                    if not on_it or len(on_it) == 1:
                        rules.append(model.add(leave[after, segment] >= leave[before, segment] + gap_in))
                    if applies is not True:
                        for rule in rules:
                            rule.only_enforce_if(applies)

    # 4. Room at stations: one train on the main line, plus one per loop.
    for station in range(1, last):
        stays = []
        for train in active:
            if (train.name, station) in arrive:
                here, away = arrive[train.name, station], leave[train.name, station]
                length = model.new_int_var(0, 2 * HORIZON, "")
                key = train.name, station
                model.add_hint(length, hint_leave[key] - hint_arrive[key])
                stays.append(model.new_interval_var(here, length, away, ""))
        model.add_cumulative(stays, [1] * len(stays), 1 + corridor.loops[station])

    # 5. The goal.
    model.minimize(
        sum((1 if is_goods[t.name] else passenger_weight) * arrive[t.name, last] for t in active)
    )

    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 8  # eight search methods taking turns...
    solver.parameters.interleave_search = True  # ...so the answer is the same every time
    solver.parameters.cp_model_presolve = False  # took longer than the search itself
    solver.parameters.linearization_level = 0
    solver.parameters.random_seed = 0
    solver.parameters.max_deterministic_time = effort
    status = solver.solve(model)
    if status == cp_model.UNKNOWN:  # out of time before it even checked the start
        return _order(hint_leave, last)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"The solver rejected its starting plan: {solver.status_name(status)}")

    return _order({key: solver.value(minute) for key, minute in leave.items()}, last)


def _order(leave: dict[tuple[str, int], int], last: int) -> list[list[str]]:
    """For every segment, the trains in the order they enter it."""
    order = [[] for _ in range(last)]
    for (name, segment), _ in sorted(leave.items(), key=lambda item: item[1]):
        order[segment].append(name)
    return order


def best_simple_plan(
    corridor: Corridor, active: list[Train], state: State, passenger_weight: int
) -> tuple[dict, dict]:
    """Play the next hours under each simple rule and keep the best one.

    Returns arrival and departure times, by (train, station number).
    """
    headway, last = corridor.headway, corridor.stations[-1]
    number = {station: i for i, station in enumerate(corridor.stations)}
    rules = [fcfs, passenger_first(active, headway)] + [
        least_total_delay(active, headway, weight, corridor.stop_loss) for weight in (1, 3, 10)
    ]
    best = None
    for rule in rules:
        result = foresee(corridor, active, state, rule)
        total = sum(
            (1 if t.type == "Goods" else passenger_weight) * result.arrivals[t.name][last]
            for t in active
        )
        if best is None or total < best[0]:
            best = total, result
    result = best[1]
    arrive, leave = {}, {}
    for train in active:
        name, at = train.name, state.reached[train.name]
        if at >= 0 and state.entered[name] == at:
            leave[name, at] = state.since[name]
        else:
            arrive[name, max(at, 0)] = state.since[name] if at >= 0 else train.planned[0]
        arrive |= {(name, number[s]): minute for s, minute in result.arrivals[name].items()}
        leave |= {(name, number[s]): minute for s, minute in result.departures[name].items()
                  if number[s] < len(number) - 1}
    return arrive, leave


def _opposite(choice):
    return not choice if isinstance(choice, bool) else ~choice
