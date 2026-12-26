"""M7: the three new rules, on small cases and on the real corridor."""

import sys
from pathlib import Path

import pandas as pd
import pytest

from railsim import data
from railsim.engine import simulate
from railsim.metrics import find_violations
from railsim.model import Corridor, State, Train
from railsim.policies import goods_first, least_total_delay, night_freight, speed_grouping
from railsim.run import run_checked
from railsim.scenario import POLICIES, Scenario, Timetable

LINE = Corridor(("A", "B", "C"), (0, 1, 0), rule="automatic", headway=2)


def goods(name, ready, minutes=20):
    return Train(name, ready, (minutes, minutes), type="Goods",
                 planned=(ready, ready + minutes, ready + 2 * minutes), stop_loss=5)


def express(name, ready):
    return Train(name, ready, (10, 10), type="Exp", planned=(ready, ready + 10, ready + 20))


def standing_at_a(now, *trains):
    """Everyone whose time has come stands at A; the others are not here yet."""
    here = {t.name: 0 if t.ready <= now else -1 for t in trains}
    return State(now, here, {t.name: -1 for t in trains}, {t.name: t.ready for t in trains})


def test_goods_first_holds_an_express_in_the_way():
    g, p = goods("G", 0), express("P", 0)
    policy = goods_first([g, p], 2)
    assert policy(standing_at_a(0, g, p), "P") == "G"
    assert policy(standing_at_a(0, g, p), "G") is None


def test_night_window_crosses_midnight():
    for hour, who_waits in ((21, "G"), (23, "P"), (29, "P"), (30, "G")):  # 29 is 05:00
        minute = hour * 60
        g, p = goods("G", minute), express("P", minute)
        policy = night_freight([g, p], 2, 22, 6)
        held = [name for name in "GP" if policy(standing_at_a(minute, g, p), name)]
        assert held == [who_waits]


def test_speed_grouping_lets_the_group_in_front_continue():
    first, second, slow = express("P1", 0), express("P2", 3), goods("G", 1)
    policy = speed_grouping([first, second, slow], patience=5)
    result = simulate(LINE, [first, second, slow], policy)
    assert result.departures["P2"]["A"] == 3
    assert result.departures["G"]["A"] == 5
    impatient = speed_grouping([first, second, slow], patience=1)
    assert simulate(LINE, [first, second, slow], impatient).departures["G"]["A"] == 2


def test_least_total_delay_follows_the_weights():
    # If G goes, P must stay behind it and ends at 42 instead of 31: a loss of 11.
    # If G waits, it leaves at 13, 2 minutes after P: a loss of 13.
    g, p = goods("G", 0), express("P", 11)
    state = standing_at_a(0, g, p)
    assert least_total_delay([g, p], 2, 1, 0)(state, "G") is None  # 11 against 13
    assert least_total_delay([g, p], 2, 3, 0)(state, "G") == "P"  # 33 against 13


def test_least_total_delay_counts_the_trains_behind():
    # Alone, G loses 10 by waiting and P loses 14 if it does not, so G waits.
    g, p = goods("G", 0), express("P", 8)
    assert least_total_delay([g, p], 2, 1, 0)(standing_at_a(0, g, p), "G") == "P"
    # Two more goods trains close behind would be pushed back too, so G goes.
    row = [g, p, goods("G1", 2), goods("G2", 4)]
    assert least_total_delay(row, 2, 1, 0)(standing_at_a(0, *row), "G") is None


def test_passing_is_worth_little_behind_another_slow_train():
    ahead, g, p = goods("G0", 0), goods("G1", 2), express("P", 2)
    state = State(2, {"G0": 0, "G1": 0, "P": 0}, {"G0": 0, "G1": -1, "P": -1}, {"G0": 0, "G1": 2, "P": 2})
    # With a clear line P would gain 20 minutes; behind G0 both orders cost the same.
    assert least_total_delay([ahead, g, p], 2, 1, 0)(state, "G1") is None


# --- The scores ---


def test_score_and_winner():
    sys.path.insert(0, str(Path(__file__).parent.parent / "experiments"))
    import compare_rules

    rows = [
        {"seed": s, "rule": rule, "passengers": 10, "goods": 30, "passenger": p + s, "goods_delay": g}
        for s in range(8)
        for rule, p, g in (("fcfs", 40, 10), ("passenger_first", 0, 40))
    ]
    results = pd.DataFrame(rows)
    assert compare_rules.score(results, 1)["fcfs"][0] == pytest.approx((400 + 300) / 40)
    assert compare_rules.score(results, 3)["fcfs"][0] == pytest.approx((1200 + 300) / 60)
    assert compare_rules.winner(compare_rules.score(results, 1)) == ("First come, first served", "")
    assert compare_rules.winner(compare_rules.score(results, 10)) == ("Passenger first", "")


# --- The real corridor ---


@pytest.fixture(scope="module")
def timetable():
    return Timetable(data.load_schedule())


@pytest.mark.skipif(not (data.RAW_DIR / "schedules.json").exists(), reason="run: python -m railsim.download")
@pytest.mark.parametrize("rule", [rule for rule in POLICIES if ":" in rule])
@pytest.mark.parametrize("direction", ["W", "E"])
def test_new_rules_break_no_safety_rules(timetable, direction, rule):
    # run_checked raises if anything is wrong, and the engine if trains get stuck.
    corridor, trains, result = run_checked(
        timetable, direction, Scenario(goods_per_day=90, faults=True, seed=1), rule
    )
    assert find_violations(corridor, result) == []
    assert all(len(result.arrivals[train.name]) == 14 for train in trains)
