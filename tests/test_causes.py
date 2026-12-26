"""M6: following waits back to their first cause, and easing a single segment."""

import sys
from pathlib import Path

from railsim.causes import first_causes, stretch
from railsim.engine import simulate
from railsim.metrics import find_violations
from railsim.model import Block, Corridor, Result, Train, Wait


def causes_of(*waits):
    return {wait.train: cause for wait, cause in first_causes(Result(waits=list(waits)))}


def test_chain_leads_to_the_closed_track():
    a = Wait("A", "Y", 0, 30, "track_blocked", None)
    b = Wait("B", "X-Y", 5, 34, "loop_full", "A")
    c = Wait("C", "X-Y", 10, 38, "headway", "B")
    assert causes_of(a, b, c) == {"A": a, "B": a, "C": a}


def test_stops_at_a_train_that_was_moving():
    earlier = Wait("A", "X", 0, 5, "own_fault", None)
    b = Wait("B", "Y", 20, 24, "headway", "A")  # A was moving freely by now
    assert causes_of(earlier, b)["B"] == b


def test_circle_does_not_loop_forever():
    a = Wait("A", "X", 0, 10, "headway", "B")
    b = Wait("B", "X", 0, 10, "headway", "A")
    assert causes_of(a, b) == {"A": b, "B": a}


def test_stretch():
    corridor = Corridor(("X", "Y", "Z"), (0, 1, 0))
    assert stretch(corridor, Wait("A", "Y", 0, 1, "headway", "B")) == 1
    assert stretch(corridor, Wait("A", "Y-Z", 0, 1, "headway", "B")) == 1
    assert stretch(corridor, Wait("A", "X-Y", 0, 1, "loop_full", "B")) == 0


def test_real_run_traces_to_the_closed_track():
    corridor = Corridor(("X", "Y", "Z"), (0, 0, 0), "automatic", headway=2, blocks=(Block(1, 0, 50),))
    trains = [Train(name, i * 3, (10, 10)) for i, name in enumerate("ABC")]
    result = simulate(corridor, trains, lambda state, train: None)
    assert find_violations(corridor, result) == []
    outside = [(w, c) for w, c in first_causes(result) if w.train == "C" and w.place == "X-Y"]
    assert outside[0][1].reason == "track_blocked"


def test_one_segment_can_have_its_own_headway():
    corridor = Corridor(("X", "Y", "Z"), (0, 1, 0), "automatic", headway=4, headway_at={0: 3})
    trains = [Train("A", 0, (10, 10)), Train("B", 0, (10, 10))]
    result = simulate(corridor, trains, lambda state, train: None)
    assert result.departures["B"] == {"X": 3, "Y": 14}
    assert find_violations(corridor, result) == []


def test_easing_changes_one_place_only():
    sys.path.insert(0, str(Path(__file__).parent.parent / "experiments"))
    import choke_points

    assert choke_points.ease("none", "W", 6) == {"arrival_gap": 6}
    assert choke_points.ease("stretch 3", "W", 6) == {"arrival_gap": 6, "headway_at": {3: 3}}
    assert choke_points.ease("stretch 13", "W", 6) == {"arrival_gap": 5, "headway_at": {13: 3}}
    assert choke_points.ease("platform", "E", 5)["platforms"] == 3
    assert sum(choke_points.ease("loop 4", "W", 5)["loops"]) == 16
