"""The junction with the Patna line: small cases solved by hand, then one busy day."""

from dataclasses import replace

import pytest

from railsim.corridor import make_corridor
from railsim.data import RAW_DIR, load_schedule
from railsim.engine import simulate, simulate_pair
from railsim.metrics import find_broken_stops, find_head_on, find_violations, time_lost
from railsim.model import Corridor, Stop, Train
from railsim.patna import add_junction, load_patna, patna_trains
from railsim.policies import fcfs, passenger_first
from railsim.scenario import Scenario, Timetable, build

LINE = Corridor(tuple("ABCD"), (1,) * 4, rule="automatic", headway=4)
GOODS = Train("Goods", 0, (20, 20, 20), "Goods", planned=(0, 20, 40, 60))


def express(name, ready, **settings):
    return Train(name, ready, (0, 0, 10), "Express", planned=(ready, ready, ready, ready + 10), **settings)


def test_goods_do_not_wait_for_a_train_that_joins_further_on():
    """Joining only runs from C. Goods must not be held for it at A or B, only at C."""
    trains = [GOODS, express("Joining", 41, start=2)]
    result = simulate(LINE, trains, passenger_first(trains, LINE.headway))
    assert result.departures["Goods"]["A"] == 0
    assert result.departures["Goods"]["B"] == 20
    assert result.departures["Goods"]["C"] == 45  # 4 minutes behind Joining


def test_goods_do_not_wait_for_a_train_that_has_left_the_line():
    leaving = Train("Leaving", 0, (10, 0, 0), "Express", planned=(0, 10, 10, 10), end=1)
    trains = [replace(GOODS, ready=4), leaving]
    result = simulate(LINE, trains, passenger_first(trains, LINE.headway))
    assert result.departures["Goods"] == {"A": 4, "B": 24, "C": 44}


def test_time_lost_ignores_the_trains_own_faults():
    train = Train("T", 10, (20, 20, 20), "Express", stops={1: Stop(2, 25)}, planned=(0, 20, 45, 65),
                  late_entry=10, longer_stops={1: 3}, slow_runs={2: 6})
    result = simulate(LINE, [train], fcfs)
    assert time_lost(LINE, train, result) == 0
    ahead = Train("Ahead", 8, (30, 20, 20), "Express", planned=(8, 38, 58, 78))
    result = simulate(LINE, [ahead, train], fcfs)
    assert result.arrivals["T"]["B"] == 42  # 4 minutes behind Ahead, instead of at 30
    assert time_lost(LINE, train, result) == 12


def test_the_junction_splits_the_stretch_and_changes_nothing_else():
    for direction, cut in (("W", 13), ("E", 0)):
        corridor = make_corridor(direction)
        times = tuple(range(6, 20))
        planned = (0, *(sum(times[: i + 1]) for i in range(14)))
        train = Train("T", 0, times, "Express", planned=planned, stops={5: Stop(2, planned[5] + 2)},
                      slow_runs={cut: 5})
        split_corridor, (split,) = add_junction(corridor, [train], direction)
        assert split_corridor.stations.index("JN") == cut + 1
        assert split_corridor.fourth_on == {cut + 1 if direction == "W" else cut}
        assert sum(split.run_times) == sum(times)
        assert split.planned[-1] == planned[-1]
        before, after = (simulate(c, [t], fcfs) for c, t in ((corridor, train), (split_corridor, split)))
        assert before.arrivals["T"] == {k: v for k, v in after.arrivals["T"].items() if k != "JN"}


def test_the_fourth_track_through_a_station_gives_each_direction_its_own_place():
    west = Corridor(tuple("ABC"), (0, 0, 0), "automatic", 4, third_track=True, fourth_on=frozenset({0, 1}))
    east = replace(west, stations=tuple("CBA"))
    def pair(name):
        slow = Train(name + "1", 0, (20, 20), "Goods", stops={1: Stop(30, 50)}, planned=(0, 20, 70))
        return [slow, replace(slow, name=name + "2")]
    one, two = simulate_pair((west, pair("W"), fcfs), (east, pair("E"), fcfs))
    for result, corridor in ((one, west), (two, east)):
        assert {times["B"] for times in result.arrivals.values()} == {20}  # both got in at once
        assert find_violations(corridor, result) == []
    assert find_head_on((west, one), (east, two)) == []


@pytest.mark.skipif(not (RAW_DIR / "schedules.json").exists(), reason="data not downloaded")
def test_a_busy_day_with_patna_trains_breaks_no_rules():
    timetable, table = Timetable(load_schedule()), load_patna()
    assert table.groupby("direction").size().to_dict() == {"W": 42, "E": 42}
    parts = []
    for d in "WE":
        corridor, trains = build(timetable, d, Scenario(goods_per_day=100, faults=True, days=2))
        corridor, trains = add_junction(corridor, trains, d)
        corridor = replace(corridor, third_track=True)
        trains += patna_trains(table, d, len(corridor.stations), 40, 55, 650, True, 0, 2)
        parts.append((corridor, trains, passenger_first(trains, corridor.headway)))
    results = simulate_pair(*parts)
    for (corridor, trains, _), result in zip(parts, results):
        assert find_violations(corridor, result) == []
        assert find_broken_stops(corridor, trains, result) == []
        assert min(time_lost(corridor, train, result) for train in trains) >= 0
        joined = [t for t in trains if 0 in t.run_times]
        assert len(joined) > 100 and all("GAQ" not in result.departures[t.name] for t in joined)
    assert find_head_on(*((p[0], r) for p, r in zip(parts, results))) == []
