"""The build options: small cases solved by hand, then one busy day."""

from dataclasses import replace

import pytest

from railsim.builds import apply, delay, length, uses_bypass
from railsim.corridor import make_corridor
from railsim.data import RAW_DIR, load_schedule
from railsim.engine import simulate, simulate_pair
from railsim.metrics import find_head_on, find_violations
from railsim.model import Corridor, Train
from railsim.policies import fcfs, passenger_first
from railsim.scenario import Scenario, Timetable, build


def line(stations="ABC", **settings):
    return Corridor(tuple(stations), (0,) * len(stations), rule="automatic", headway=4, **settings)


def goods(name, ready=0, **settings):
    planned = (ready, ready + 20, ready + 40)
    return Train(name, ready, (20, 20), "Goods", planned=planned, **settings)


def test_a_train_that_leaves_at_b_frees_the_rest_of_the_line():
    corridor = line(arrival_gap=10)
    first, second = goods("First"), goods("Second", 4)
    before = simulate(corridor, [first, second], fcfs)
    assert before.arrivals["Second"]["C"] == 50  # 10 minutes behind First
    after = simulate(corridor, [replace(first, end=1), second], fcfs)
    assert after.arrivals == {"First": {"B": 20}, "Second": {"B": 24, "C": 44}}
    assert find_violations(corridor, after) == []


def test_a_train_that_joins_at_b_waits_beside_the_line():
    """Through reaches B at 20 and leaves at once. Joining is ready at 18 and goes first."""
    joining = goods("Joining", start=1)
    joining = replace(joining, ready=18)
    result = simulate(line(), [goods("Through"), joining], fcfs)
    assert result.departures["Joining"] == {"B": 18}
    assert result.departures["Through"]["B"] == 22  # 4 minutes behind it
    assert find_violations(line(), result) == []
    late = simulate(line(), [goods("Through"), replace(joining, ready=21)], fcfs)
    assert late.departures["Through"]["B"] == 20  # nobody in its way
    assert late.departures["Joining"]["B"] == 24


def test_a_fourth_track_lets_both_directions_pass_on_one_stretch():
    """Each direction sends a fast train 5 minutes behind a slow one, on the shared track line."""
    west, east = line(third_track=True), line("CBA", third_track=True)
    a, b = goods("W1"), goods("E1")
    one, two = simulate_pair((west, [a], fcfs), (east, [replace(b, run_times=(10, 20))], fcfs))
    assert ("E1", "B") not in two.third_runs  # W1 is coming the other way
    west4, east4 = replace(west, fourth_on=frozenset({0})), replace(east, fourth_on=frozenset({1}))
    one, two = simulate_pair((west4, [a], fcfs), (east4, [replace(b, run_times=(10, 20))], fcfs))
    assert ("W1", "A") in one.third_runs and ("E1", "B") in two.third_runs
    assert find_head_on((west4, one), (east4, two)) == []
    assert find_head_on((west, one), (east, two)) == ["head-on, A-B: W1 and E1"]


def test_a_fourth_track_works_without_a_third():
    corridor = line(fourth_on=frozenset({0}))
    fast = Train("Fast", 5, (10, 10), "Express", planned=(5, 15, 25))
    result = simulate(corridor, [goods("Slow"), fast], fcfs)
    assert result.arrivals["Fast"] == {"B": 15, "C": 25}
    assert result.third_runs == {("Slow", "A")}
    assert find_violations(corridor, result) == []
    assert "not there" in find_violations(line(), result)[0]


def test_builds_change_only_what_they_should():
    west = replace(make_corridor("W"), tracks_meet_at_end=True)
    east = replace(make_corridor("E"), tracks_meet_at_end=True)
    assert not apply("separate", "W", west, [], 0, 0)[0].tracks_meet_at_end
    assert apply("separate", "E", east, [], 0, 0)[0] == east
    # The same real stretch, Ganj Khawaja to DDU, is last towards DDU and first from it.
    assert apply("fourth:13", "W", west, [], 0, 0)[0].fourth_on == {13}
    assert apply("fourth:13", "E", east, [], 0, 0)[0].fourth_on == {0}
    for corridor in (west, east):
        changed = apply("loops:KTQ", "W", corridor, [], 0, 0)[0]
        assert changed.loops[corridor.stations.index("KTQ")] == 2
        assert sum(changed.loops) == sum(corridor.loops) + 1
    with pytest.raises(ValueError, match="Unknown build"):
        apply("tunnel", "W", west, [], 0, 0)


def test_lengths():
    assert length("fourth:13") == (8.9, 8.9, 8.9)
    assert length("bypass")[0] == 2.7


def test_a_larger_share_keeps_the_same_trains():
    trains = [goods(f"G{i}") for i in range(400)]
    small, large = ({t.name for t in trains if uses_bypass(t, share, 1)} for share in (0.1, 0.5))
    assert small < large
    assert 20 < len(small) < 60 and 160 < len(large) < 240
    assert not uses_bypass(replace(trains[0], type="Express"), 1.0, 1)


@pytest.mark.skipif(not (RAW_DIR / "schedules.json").exists(), reason="needs the timetable")
def test_a_busy_day_with_every_build_breaks_no_rule():
    timetable = Timetable(load_schedule())
    scenario = Scenario(goods_per_day=140, faults=True, seed=5, days=2)
    base = {d: build(timetable, d, scenario) for d in "WE"}
    for option in ("none", "separate", "bypass", "fourth:13", "loops:KTQ"):
        parts = []
        for d in "WE":
            corridor, trains = base[d]
            corridor = replace(corridor, third_track=True, tracks_meet_at_end=True)
            corridor, trains = apply(option, d, corridor, trains, 0.25, 5)
            parts.append((corridor, trains, passenger_first(trains, corridor.headway)))
        results = simulate_pair(*parts)
        for (corridor, _, _), result in zip(parts, results):
            assert find_violations(corridor, result) == []
        assert find_head_on(*((p[0], r) for p, r in zip(parts, results))) == []
        if option == "bypass":
            west, east = results
            leave = {t.name for t in parts[0][1] if uses_bypass(t, 0.25, 5)}
            join = {t.name for t in parts[1][1] if uses_bypass(t, 0.25, 5)}
            assert leave == {name for name, seen in west.arrivals.items() if "MGS" not in seen}
            assert join == {name for name, seen in east.departures.items() if "MGS" not in seen}
            for name in leave:  # measured at Ganj Khawaja, the last station it reaches
                train = next(t for t in parts[0][1] if t.name == name)
                late = west.arrivals[name]["GAQ"] - train.planned[13]
                assert delay(train, parts[0][0], "W", west, 0.25, 5) == late
