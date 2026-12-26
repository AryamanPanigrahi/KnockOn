"""M3: the full corridor, its policies and the rule checker."""

import pytest

from railsim import data
from railsim.corridor import (
    KM,
    fast_run_times,
    make_corridor,
    make_trains,
    pick_day,
    same_slot,
)
from railsim.engine import simulate
from railsim.metrics import exit_delays, find_violations
from railsim.model import Corridor, Result, Train
from railsim.policies import fcfs, timetable_order


def test_same_slot():
    assert same_slot([0, 10, 20], [0, 15, 25])  # enter together
    assert same_slot([5, 10, 20], [2, 10, 21])  # together most of the way
    assert same_slot([0, 10, 20], [1440, 1455, 1465])  # same clock time
    assert not same_slot([0, 10, 20], [8, 10, 30])  # only cross once


def test_timetable_order_overtakes():
    corridor = Corridor(("A", "B", "C"), (0, 1, 0), rule="automatic", headway=2)
    slow = Train("Slow", 0, (10, 20), planned=(0, 10, 45))
    fast = Train("Fast", 5, (10, 10), planned=(5, 15, 25))
    result = simulate(corridor, [slow, fast], timetable_order([slow, fast]))
    assert result.arrivals["Fast"]["C"] == 25
    assert result.departures["Slow"]["B"] == 17  # 2 minutes behind Fast
    assert result.loop_stays == {("Slow", "B")}
    assert find_violations(corridor, result) == []


# --- The checker must catch broken logs, or passing it means nothing ---


def log(**trains):
    """Each train is (leaves A, reaches B, leaves B, reaches C)."""
    return Result(
        arrivals={n: {"B": t[1], "C": t[3]} for n, t in trains.items()},
        departures={n: {"A": t[0], "B": t[2]} for n, t in trains.items()},
    )


@pytest.mark.parametrize(
    ("rule", "second", "message"),
    [
        ("absolute", (5, 25, 40, 50), "two trains on one segment"),
        ("automatic", (2, 30, 40, 50), "too close together"),
        ("automatic", (5, 15, 40, 50), "passed between stations"),
        ("automatic", (5, 26, 27, 36), "overtaken outside a loop"),
    ],
)
def test_checker_catches(rule, second, message):
    corridor = Corridor(("A", "B", "C"), (0, 1, 0), rule=rule, headway=4)
    problems = find_violations(corridor, log(X=(0, 20, 32, 42), Y=second))
    assert any(message in problem for problem in problems)


# --- The real timetable ---

needs_data = pytest.mark.skipif(
    not (data.RAW_DIR / "schedules.json").exists(),
    reason="run: python -m railsim.download",
)


@pytest.fixture(scope="module")
def schedule():
    return data.load_schedule()


@needs_data
def test_run_times_respect_the_speed_limit(schedule):
    for (_, segment), minutes in fast_run_times(schedule).items():
        a, b = segment
        assert abs(KM[a] - KM[b]) / minutes * 60 <= 130


@needs_data
@pytest.mark.parametrize("policy", ["fcfs", "timetable_order"])
@pytest.mark.parametrize("rule", ["absolute", "automatic"])
@pytest.mark.parametrize("direction", ["W", "E"])
@pytest.mark.parametrize("seed", range(3))
def test_full_corridor_breaks_no_rules(schedule, seed, direction, rule, policy):
    corridor = make_corridor(direction, rule)
    trains = make_trains(pick_day(schedule, seed), direction, fast_run_times(schedule), days=3)
    chosen = fcfs if policy == "fcfs" else timetable_order(trains)
    result = simulate(corridor, trains, chosen)
    assert find_violations(corridor, result) == []
    assert exit_delays(corridor, trains, result)["actual"].notna().all()


@needs_data
@pytest.mark.parametrize("direction", ["W", "E"])
def test_checkpoint_close_to_schedule(schedule, direction):
    """In planned order, the typical train is not late, and at most 1 in 10 is over 5 late.

    Averaged over 10 random days: one day has about 40 trains, so 4 or 5 awkward
    ones would decide the result.
    """
    corridor = make_corridor(direction)
    run_times = fast_run_times(schedule)
    medians, late_shares = [], []
    for seed in range(10):
        trains = make_trains(pick_day(schedule, seed), direction, run_times, days=3)
        result = simulate(corridor, trains, timetable_order(trains))
        delays = exit_delays(corridor, trains, result)
        middle_day = delays[delays["train"].str.endswith("/1")]["delay"]
        medians.append(middle_day.median())
        late_shares.append((middle_day > 5).mean())
    assert sum(medians) / 10 <= 0
    assert sum(late_shares) / 10 <= 0.10
