"""M2: two trains, three stations, one loop. Expected values solved by hand."""

import pytest

from railsim.engine import EventQueue, segment_blocker, simulate
from railsim.model import Corridor, Event, Train, Wait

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


def test_segment_free():
    assert segment_blocker(0, {}) is None
    assert segment_blocker(0, {1: "Goods"}) is None


def test_segment_busy():
    assert segment_blocker(1, {1: "Goods"}) == "Goods"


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
