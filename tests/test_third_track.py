"""The third track: small cases solved by hand, then whole days.

Line A - B - C. Trains keep 4 minutes apart on the same track.
"""

from dataclasses import replace

import pytest

from railsim.data import RAW_DIR, load_schedule
from railsim.engine import simulate, simulate_pair
from railsim.metrics import find_head_on, find_violations
from railsim.model import Block, Corridor, Result, Train
from railsim.policies import fcfs
from railsim.run import THIRD_TRACK, run_both
from railsim.scenario import Scenario, Timetable


def line(stations="ABC", third=True, **settings):
    settings = {"rule": "automatic", "headway": 4, "third_track": third, **settings}
    return Corridor(tuple(stations), (0,) * len(stations), **settings)


def train(name, ready, minutes, type="Goods"):
    return Train(name, ready, (minutes, minutes), type, planned=(ready, ready + minutes, ready + 2 * minutes))


GOODS = train("Goods", 0, 20)
EXPRESS = train("Express", 5, 10, "Express")


def test_a_fast_train_passes_without_anyone_waiting():
    """Goods takes the third track, so the express passes it between A and B."""
    corridor = line()
    result = simulate(corridor, [GOODS, EXPRESS], fcfs)
    assert result.arrivals == {"Goods": {"B": 20, "C": 40}, "Express": {"B": 15, "C": 25}}
    assert result.waits == []
    assert result.third_runs == {("Goods", "A"), ("Goods", "B")}
    assert find_violations(corridor, result) == []


def test_without_it_the_express_is_stuck():
    result = simulate(line(third=False), [GOODS, EXPRESS], fcfs)
    assert result.arrivals["Express"]["B"] == 24  # 4 minutes behind the goods train
    assert result.third_runs == set()


def test_two_goods_trains_leave_together_on_two_tracks():
    result = simulate(line(), [train("G1", 0, 20), train("G2", 0, 20)], fcfs)
    assert {result.arrivals[name]["C"] for name in ("G1", "G2")} == {40}


def test_a_closed_track_leaves_the_third_open():
    corridor = line(blocks=(Block(0, 0, 60),))
    result = simulate(corridor, [EXPRESS], fcfs)
    assert result.arrivals["Express"] == {"B": 15, "C": 25}
    assert result.third_runs == {("Express", "A")}  # back to its own track after B


def test_tracks_that_meet_at_the_end_need_a_gap_there():
    pair = [train("G1", 0, 20), train("G2", 0, 20)]
    corridor = line(arrival_gap=5, tracks_meet_at_end=True)
    result = simulate(corridor, pair, fcfs)
    assert sorted(result.arrivals[name]["C"] for name in ("G1", "G2")) == [40, 45]
    assert find_violations(corridor, result) == []


def test_oncoming_trains_never_share_a_stretch():
    """West goes A-B-C, East goes C-B-A, both at minute 0 on the shared third track.

    They meet at B at minute 20. Both then find the next stretch just cleared.
    """
    west, east = line(), line("CBA")
    one, two = simulate_pair((west, [train("West", 0, 20)], fcfs), (east, [train("East", 0, 20)], fcfs))
    assert one.arrivals["West"] == {"B": 20, "C": 40}
    assert two.arrivals["East"] == {"B": 20, "A": 40}
    assert one.third_runs and two.third_runs
    assert find_head_on((west, one), (east, two)) == []


def test_an_oncoming_train_sends_you_to_your_own_track():
    """West is on A-B until 20. East reaches B at 10 and cannot use the third track."""
    west, east = line(), line("CBA")
    one, two = simulate_pair((west, [train("West", 0, 20)], fcfs), (east, [train("East", 0, 10)], fcfs))
    assert two.arrivals["East"] == {"B": 10, "A": 20}
    assert two.third_runs == {("East", "C")}


def test_an_oncoming_train_is_blamed_when_the_own_track_is_closed_later():
    """With its own track closed too, East waits for West to clear A-B."""
    west, east = line(), line("CBA", blocks=(Block(1, 0, 60),))
    _, two = simulate_pair((west, [train("West", 0, 20)], fcfs), (east, [train("East", 0, 10)], fcfs))
    assert two.arrivals["East"]["A"] == 30  # leaves at 20, when West arrives at B


def test_the_checker_catches_a_head_on_meeting():
    west, east = line("AB"), line("BA")
    one = Result({"West": {"B": 20}}, {"West": {"A": 0}}, third_runs={("West", "A")})
    two = Result({"East": {"A": 25}}, {"East": {"B": 5}}, third_runs={("East", "B")})
    assert find_head_on((west, one), (east, two)) == ["head-on, A-B: West and East"]


def test_the_checker_catches_trains_too_close_on_the_third_track():
    result = Result(
        {"X": {"B": 10}, "Y": {"B": 12}}, {"X": {"A": 0}, "Y": {"A": 2}},
        third_runs={("X", "A"), ("Y", "A")},
    )
    assert "too close" in find_violations(line("AB"), result)[0]
    result.third_runs.remove(("Y", "A"))  # on two different tracks it is fine
    assert find_violations(line("AB"), result) == []


def test_the_checker_catches_two_ways_at_once_in_a_station():
    west, east = line(), line("CBA")
    one = Result({"West": {"B": 5}}, {"West": {}}, third_stays={("West", "B"): 9})
    two = Result({"East": {"B": 8}}, {"East": {}}, third_stays={("East", "B"): 12})
    assert find_head_on((west, one), (east, two)) == ["head-on, B: West and East"]
    one.third_stays["West", "B"] = 8  # moved into a loop just in time
    assert find_head_on((west, one), (east, two)) == []


def test_overtaking_at_a_station_needs_the_slow_train_to_stand_aside():
    """Both use the third track before and after B. Fast passes Slow at B."""
    result = Result(
        {"Slow": {"B": 10, "C": 40}, "Fast": {"B": 14, "C": 25}},
        {"Slow": {"A": 0, "B": 20}, "Fast": {"A": 4, "B": 15}},
        third_runs={(name, station) for name in ("Slow", "Fast") for station in "AB"},
        third_stays={("Fast", "B"): 15},
    )
    assert find_violations(line(), result) == []  # Slow stood on its own main line
    result.third_stays["Slow", "B"] = 20  # now it stood in the way
    assert find_violations(line(), result) == ["overtaken outside a loop, B: Fast passed Slow"]


def test_names_must_differ_between_directions():
    with pytest.raises(ValueError, match="unique"):
        simulate_pair((line(), [GOODS], fcfs), (line("CBA"), [GOODS], fcfs))


@pytest.mark.skipif(not (RAW_DIR / "schedules.json").exists(), reason="needs the timetable")
def test_whole_days_break_no_rule_and_waste_no_time():
    """run_both raises if any safety rule is broken."""
    timetable = Timetable(load_schedule())
    scenario = Scenario(goods_per_day=140, faults=True, seed=3, days=2)
    waited = {}
    for third in THIRD_TRACK:
        for rule in ("fcfs", "passenger_first"):
            runs = run_both(timetable, scenario, rule, third)
            waited[third, rule] = {
                d: sum(w.end - w.start for w in result.waits if w.blocked_by)
                for d, (_, _, result) in runs.items()
            }
            used = {d for d, (_, _, result) in runs.items() if result.third_runs}
            assert used == {"none": set(), "shared": {"W", "E"}}.get(third, {third})
    for rule in ("fcfs", "passenger_first"):
        assert waited["W", rule]["W"] < waited["none", rule]["W"]
        assert waited["W", rule]["E"] == waited["none", rule]["E"]
        for direction in "WE":
            assert waited["shared", rule][direction] < waited["none", rule][direction]


def test_no_gap_is_needed_after_a_train_the_other_way():
    """West1 clears the shared stretch at 5, East runs 5 to 8, West2 enters at 8.

    That is 8 minutes after West1 entered, with a 10-minute gap: allowed only because
    East came between.
    """
    west = Corridor(tuple("AB"), (0, 0), "automatic", 10, third_track=True)
    east = replace(west, stations=tuple("BA"))
    one = Result(
        arrivals={"West1": {"B": 5}, "West2": {"B": 13}},
        departures={"West1": {"A": 0}, "West2": {"A": 8}},
        third_runs={("West1", "A"), ("West2", "A")},
    )
    two = Result({"East": {"A": 8}}, {"East": {"B": 5}}, third_runs={("East", "B")})
    assert find_violations(west, one, two) == []
    assert "too close together" in find_violations(west, one)[0]
    late = Result({"East": {"A": 9}}, {"East": {"B": 5}}, third_runs={("East", "B")})
    assert "too close together" in find_violations(west, one, late)[0]
