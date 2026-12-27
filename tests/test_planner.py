"""M8: the planner, on cases small enough to solve by hand."""

from dataclasses import replace

import pytest

pytest.importorskip("ortools", reason='run: pip install -e ".[dev,optimiser]"')

from railsim.engine import foresee, simulate
from railsim.metrics import find_violations
from railsim.model import Block, Corridor, State, Train
from railsim.planner import plan_ahead
from railsim.policies import passenger_first

LINE = Corridor(("A", "B", "C"), (0, 1, 0), rule="automatic", headway=2)


def goods(name, ready):
    return Train(name, ready, (20, 20), type="Goods", planned=(ready, ready + 20, ready + 40), stop_loss=5)


def express(name, ready):
    return Train(name, ready, (10, 10), type="Exp", planned=(ready, ready + 10, ready + 20))


def run(trains, weight, corridor=LINE):
    result = simulate(corridor, trains, plan_ahead(corridor, trains, weight))
    assert find_violations(corridor, result) == []
    return result.arrivals


def test_weight_decides_who_waits():
    # Three choices, with the minutes lost:
    #   never overtake:  G ends at 40, P at 42.  G 0 + P 11 = 11
    #   overtake at B:   P is there at 22 and ends at 32. G leaves at 24, loses 5
    #                    restarting, and ends at 49.  G 9 + P 1 = 10
    #   P first at A:    P ends at 31, G leaves at 13 and ends at 53.  G 13 + P 0 = 13
    trains = [goods("G", 0), express("P", 11)]
    equal = run(trains, 1)
    assert (equal["G"]["C"], equal["P"]["C"]) == (49, 32)  # 10 is the least
    passengers = run(trains, 10)
    assert (passengers["P"]["C"], passengers["G"]["C"]) == (31, 53)  # 13, against 9 + 10 x 1


def test_waits_for_a_train_that_is_not_here_yet():
    # The planner knows from the timetable that P is due, before it arrives.
    arrivals = run([goods("G", 0), express("P", 5)], 3)
    assert arrivals["P"]["C"] == 25
    assert arrivals["G"]["C"] == 47


def test_a_closed_track_does_not_break_the_plan():
    corridor = Corridor(("A", "B", "C"), (0, 1, 0), "automatic", headway=2, blocks=(Block(1, 0, 90),))
    arrivals = run([goods("G", 0), express("P", 5), goods("H", 9), express("Q", 14)], 3, corridor)
    assert len(arrivals) == 4 and all("C" in stations for stations in arrivals.values())


def test_does_not_wait_for_an_overdue_train():
    # P is due at 5 but really comes at 60. G waits for it only until 5 has passed.
    late = replace(express("P", 5), ready=60, late_entry=55)
    arrivals = run([goods("G", 0), goods("H", 8), late], 3)
    assert arrivals["G"]["C"] <= 50
    assert arrivals["P"]["C"] == 80


@pytest.mark.parametrize("moment", [0, 25, 47])
def test_foresee_matches_what_really_happens(moment):
    # Stop a run part-way, continue it from the state alone, and compare.
    trains = [goods("G", 0), express("P", 5), goods("H", 9), express("Q", 21), goods("I", 30)]
    seen = {}

    def spy(state, name):
        if state.now >= moment and not seen:
            seen["state"] = State(state.now, dict(state.reached), dict(state.entered), dict(state.since))
        return passenger_first(trains, 2)(state, name)

    real = simulate(LINE, trains, spy)
    state = seen["state"]
    left = [t for t in trains if state.reached[t.name] < 2]
    guess = foresee(LINE, left, state, passenger_first(left, 2))
    late = {t.name: real.arrivals[t.name]["C"] - guess.arrivals[t.name]["C"] for t in left}
    if moment == 47:  # G left B after a stop, and nobody can see it is still losing 5 minutes
        assert late.pop("G") == 5
    assert late and set(late.values()) == {0}
