"""M2: two trains, three stations, one loop. Expected values solved by hand."""

import pytest

from railsim.engine import EventQueue, Passage, earliest_entry, simulate
from railsim.model import Corridor, Event, Stop, Train, Wait

# --- Step 1: the event queue ---


def test_queue_returns_earliest_first():
    queue = EventQueue()
    for time in (20, 0, 5):
        queue.add(Event(time, "ready", f"T{time}"))
    assert [queue.pop().time for _ in range(3)] == [0, 5, 20]


def test_queue_accepts_events_while_running():
    queue = EventQueue()
    queue.add(Event(0, "ready", "Goods"))
    queue.add(Event(30, "arrive", "Express"))
    assert queue.pop().time == 0
    queue.add(Event(20, "arrive", "Goods"))
    assert queue.pop().time == 20


def test_queue_keeps_order_for_ties():
    queue = EventQueue()
    for name in ("Z", "A", "M"):
        queue.add(Event(20, "arrive", name))
    assert [queue.pop().train for _ in range(3)] == ["Z", "A", "M"]


def test_queue_length():
    queue = EventQueue()
    assert len(queue) == 0
    queue.add(Event(0, "ready", "Goods"))
    assert len(queue) == 1
    queue.pop()
    assert len(queue) == 0


# --- Step 2: the segment rule ---


def test_empty_segment_is_open():
    assert earliest_entry(Corridor(("A", "B"), (0, 0)), None) == 0


def test_absolute_waits_for_the_train_to_arrive():
    corridor = Corridor(("A", "B"), (0, 0), rule="absolute")
    assert earliest_entry(corridor, Passage("Goods", entered=0, arrives=20)) == 20


def test_automatic_waits_for_the_headway():
    corridor = Corridor(("A", "B"), (0, 0), rule="automatic", headway=4)
    assert earliest_entry(corridor, Passage("Goods", entered=0, arrives=20)) == 4


# --- Step 3: the whole simulation ---

GOODS = Train("Goods", ready=0, run_times=(20, 20))
EXPRESS = Train("Express", ready=5, run_times=(10, 10))
ONE_LOOP = Corridor(("A", "B", "C"), loops=(0, 1, 0))
NO_LOOP = Corridor(("A", "B", "C"), loops=(0, 0, 0))


def never_hold(state, train):
    return None


def hold_goods_at_b(state, train):
    """Goods waits at B until Express has reached C."""
    if train == "Goods" and state.reached["Goods"] == 1 and state.reached["Express"] < 2:
        return "Express"
    return None


def by_start(result):
    return sorted(result.waits, key=lambda wait: (wait.start, wait.train))


GOODS_FIRST_WAITS = [
    Wait("Express", "A", 5, 20, "segment_busy", "Goods"),
    Wait("Express", "B", 30, 40, "segment_busy", "Goods"),
]


def test_train_alone_never_waits():
    result = simulate(ONE_LOOP, [EXPRESS], never_hold)
    assert result.arrivals == {"Express": {"B": 15, "C": 25}}
    assert result.waits == []


def test_option_1_goods_keeps_going():
    result = simulate(ONE_LOOP, [GOODS, EXPRESS], never_hold)
    assert result.arrivals == {"Goods": {"B": 20, "C": 40}, "Express": {"B": 30, "C": 50}}
    assert by_start(result) == GOODS_FIRST_WAITS


def test_option_2_express_overtakes_at_b():
    result = simulate(ONE_LOOP, [GOODS, EXPRESS], hold_goods_at_b)
    assert result.arrivals == {"Goods": {"B": 20, "C": 60}, "Express": {"B": 30, "C": 40}}
    assert by_start(result) == [
        Wait("Express", "A", 5, 20, "segment_busy", "Goods"),
        Wait("Goods", "B", 20, 40, "held_for_overtake", "Express"),
    ]


def test_no_overtake_without_a_loop():
    result = simulate(NO_LOOP, [GOODS, EXPRESS], hold_goods_at_b)
    assert result.arrivals == {"Goods": {"B": 20, "C": 40}, "Express": {"B": 30, "C": 50}}
    assert by_start(result) == GOODS_FIRST_WAITS


def test_input_order_does_not_matter():
    first = simulate(ONE_LOOP, [GOODS, EXPRESS], hold_goods_at_b)
    second = simulate(ONE_LOOP, [EXPRESS, GOODS], hold_goods_at_b)
    assert first.arrivals == second.arrivals
    assert by_start(first) == by_start(second)


def test_new_blocker_starts_a_new_wait():
    """The third train is blocked by the first, then by the second."""
    trains = [Train(name, ready, (10, 10)) for name, ready in (("T1", 0), ("T2", 1), ("T3", 2))]
    result = simulate(ONE_LOOP, trains, never_hold)
    assert [wait for wait in by_start(result) if wait.train == "T3"] == [
        Wait("T3", "A", 2, 10, "segment_busy", "T1"),
        Wait("T3", "A", 10, 20, "segment_busy", "T2"),
    ]


def test_policy_that_never_releases_a_train_is_an_error():
    def hold_forever(state, train):
        return "Express" if state.reached[train] == 1 else None

    with pytest.raises(RuntimeError, match="stuck"):
        simulate(ONE_LOOP, [GOODS], hold_forever)


# --- Added for the full corridor (M3) ---


def test_automatic_fast_train_follows_slow_one():
    """Express may enter 4 minutes behind Goods, but cannot pass it."""
    corridor = Corridor(("A", "B"), (0, 0), rule="automatic", headway=4)
    goods, express = Train("Goods", 0, (20,)), Train("Express", 1, (10,))
    result = simulate(corridor, [goods, express], never_hold)
    assert result.arrivals == {"Goods": {"B": 20}, "Express": {"B": 24}}
    assert result.waits == [
        Wait("Express", "A", 1, 4, "headway", "Goods"),
        Wait("Express", "A-B", 14, 24, "headway", "Goods"),
    ]


def test_planned_stop_is_not_a_wait():
    train = Train("T", 0, (10, 10), stops={1: Stop(minutes=2, not_before=15)})
    result = simulate(ONE_LOOP, [train], never_hold)
    assert result.arrivals["T"] == {"B": 10, "C": 25}
    assert result.waits == []


def test_late_train_still_makes_its_full_stop():
    train = Train("T", 30, (10, 10), stops={1: Stop(minutes=2, not_before=15)})
    assert simulate(ONE_LOOP, [train], never_hold).arrivals["T"]["C"] == 52


def test_no_passing_a_train_stopped_on_the_main_line():
    """T1 stops at B for 10 minutes. T2 has nowhere to pass it."""
    corridor = Corridor(("A", "B", "C"), (0, 1, 0), rule="automatic", headway=2)
    t1 = Train("T1", 0, (10, 10), stops={1: Stop(minutes=10, not_before=20)})
    t2 = Train("T2", 2, (10, 10))
    result = simulate(corridor, [t1, t2], never_hold)
    assert result.departures["T1"]["B"] == 20
    assert result.departures["T2"]["B"] == 22
    assert Wait("T2", "B", 12, 20, "train_ahead", "T1") in result.waits


def test_unplanned_stop_costs_extra_time():
    corridor = Corridor(("A", "B", "C"), (0, 1, 0), stop_loss=3)
    result = simulate(corridor, [GOODS, EXPRESS], hold_goods_at_b)
    assert result.arrivals["Goods"]["C"] == 63
