"""M5: goods trains, faults, the priority rule and the new safety checks."""

from dataclasses import replace

import pytest

from railsim import data
from railsim.engine import simulate
from railsim.faults import add_blocks, add_faults
from railsim.freight import make_goods
from railsim.metrics import exit_delays, find_broken_stops, find_violations
from railsim.model import Block, Corridor, Result, State, Stop, Train
from railsim.policies import expected_arrival, passenger_first
from railsim.scenario import Scenario, Timetable, build, make_policy

GOODS = dict(km=[0.0, 10.0], per_day=8, speed=60, length=650, hours=(22, 6), days=1)


def test_goods_trains_are_repeatable_and_stay_in_their_hours():
    trains = make_goods("W", seed=1, **GOODS)
    assert trains == make_goods("W", seed=1, **GOODS)
    assert trains != make_goods("W", seed=2, **GOODS)
    assert len(trains) == 8
    assert all(22 * 60 <= train.ready < 30 * 60 for train in trains)  # 22:00 to 06:00
    assert trains[0].run_times == (10,)


def test_faults_are_repeatable():
    train = Train("T", 100, (10, 10), stops={1: Stop(2, 112)}, planned=(100, 110, 122))
    many = [add_faults(replace(train, name=f"T{i}"), seed=1) for i in range(500)]
    assert many == [add_faults(replace(train, name=f"T{i}"), seed=1) for i in range(500)]
    assert 0.3 < sum(t.late_entry > 0 for t in many) / 500 < 0.5
    assert all(t.ready == 100 + t.late_entry and t.planned == train.planned for t in many)


def test_blocks_are_repeatable():
    corridor = Corridor(("A", "B", "C"), (0, 1, 0))
    assert add_blocks(corridor, 3, days=20) == add_blocks(corridor, 3, days=20)
    assert 3 <= len(add_blocks(corridor, 3, days=20).blocks) <= 17


# --- The priority rule ---

LINE = Corridor(("A", "B", "C"), (0, 1, 0), rule="automatic", headway=2)
SLOW = Train("G", 0, (20, 20), type="Goods", planned=(0, 20, 40))


def test_passenger_first_holds_goods_only_when_it_would_be_caught():
    near = Train("P", 12, (10, 10), type="Exp", planned=(12, 22, 32))
    result = simulate(LINE, [SLOW, near], passenger_first([SLOW, near], 2))
    assert result.arrivals["P"]["C"] == 32
    assert result.loop_stays == {("G", "B")}

    far = Train("P", 60, (10, 10), type="Exp", planned=(60, 70, 80))
    result = simulate(LINE, [SLOW, far], passenger_first([SLOW, far], 2))
    assert result.arrivals["G"]["C"] == 40
    assert result.waits == []


def test_passenger_never_waits_in_a_loop_for_goods():
    passenger = Train("P", 0, (20, 20), type="Pass", planned=(0, 20, 40))
    goods = Train("G", 2, (10, 10), type="Goods", planned=(2, 12, 22))
    result = simulate(LINE, [passenger, goods], passenger_first([passenger, goods], 2))
    assert result.arrivals["P"]["C"] == 40


def test_expected_arrival_does_not_know_about_faults():
    train = Train("P", 5, (10, 10), stops={1: Stop(2, 14)}, planned=(0, 10, 24))
    faulty = replace(train, late_entry=5, slow_runs={0: 9}, longer_stops={1: 9})
    running = State(now=8, reached={"P": 0}, entered={"P": 0}, since={"P": 5})
    assert expected_arrival(running, train, 2) == 5 + 10 + 2 + 10
    assert expected_arrival(running, faulty, 2) == 27
    overdue = State(now=3, reached={"P": -1}, entered={"P": -1}, since={"P": 5})
    assert expected_arrival(overdue, faulty, 2) is None


# --- The checker must catch each new kind of broken log ---


def test_checker_catches_overfull_station_and_closed_track():
    result = Result(
        arrivals={"X": {"B": 10, "C": 40}, "Y": {"B": 14, "C": 46}},
        departures={"X": {"A": 0, "B": 30}, "Y": {"A": 4, "B": 36}},
    )
    corridor = Corridor(("A", "B", "C"), (0, 0, 0), "automatic", headway=4)
    assert find_violations(corridor, result) == ["more trains than tracks, B at minute 14"]
    roomy = replace(corridor, loops=(0, 1, 0))
    assert find_violations(roomy, result) == []
    closed = replace(roomy, blocks=(Block(0, 3, 9),))
    assert find_violations(closed, result) == ["entered closed track, A-B: Y"]
    gap = replace(roomy, arrival_gap=7)
    assert find_violations(gap, result) == ["arrived too close together, C: X then Y"]


def test_checker_catches_too_few_platforms():
    result = Result(
        arrivals={"X": {"B": 10}, "Y": {"B": 14}},
        departures={"X": {"A": 0, "B": 30}, "Y": {"A": 4, "B": 34}},
    )
    corridor = Corridor(("A", "B"), (0, 0), "automatic", headway=4, platforms=1)
    assert find_violations(corridor, result) == ["more trains than tracks, B at minute 14"]


def test_checker_catches_broken_stops():
    train = Train("X", 0, (10, 10), stops={1: Stop(5, 20)})
    corridor = Corridor(("A", "B", "C"), (0, 1, 0), loop_platforms=frozenset())
    result = Result(
        arrivals={"X": {"B": 12, "C": 25}},
        departures={"X": {"A": 0, "B": 15}},
        loop_stays={("X", "B")},
    )
    assert find_broken_stops(corridor, [train], result) == [
        "left before its planned time, B: X",
        "stop cut short, B: X",
        "stopped without a platform, B: X",
    ]


# --- The real corridor ---

needs_data = pytest.mark.skipif(
    not (data.RAW_DIR / "schedules.json").exists(), reason="run: python -m railsim.download"
)


@pytest.fixture(scope="module")
def timetable():
    return Timetable(data.load_schedule())


@needs_data
def test_adding_goods_does_not_change_passenger_faults(timetable):
    _, without = build(timetable, "W", Scenario(faults=True))
    _, with_goods = build(timetable, "W", Scenario(faults=True, goods_per_day=30))
    assert [t for t in with_goods if t.type != "Goods"] == without


@needs_data
@pytest.mark.parametrize("policy", ["passenger_first", "fcfs"])
@pytest.mark.parametrize("goods", [30, 90])
@pytest.mark.parametrize("direction", ["W", "E"])
@pytest.mark.parametrize("seed", range(2))
def test_disturbed_days_break_no_rules(timetable, seed, direction, goods, policy):
    corridor, trains = build(
        timetable, direction, Scenario(goods_per_day=goods, faults=True, seed=seed)
    )
    result = simulate(corridor, trains, make_policy(policy, corridor, trains))
    assert find_violations(corridor, result) == []
    assert find_broken_stops(corridor, trains, result) == []
    delays = exit_delays(corridor, trains, result)
    # No train can beat its fastest run, and every wait is accounted for.
    fastest = {t.name: t.ready + sum(t.run_times) for t in trains}
    assert all(row.actual >= fastest[row.train] for row in delays.itertuples())
