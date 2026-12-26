"""M4: the data handed to the viewer must match the simulator's log."""

import json

import pytest

from railsim import data
from railsim.engine import simulate
from railsim.model import Corridor, Stop, Train
from railsim.policies import timetable_order
from railsim.scenario import Scenario
from railsim.viewer import TEMPLATE, build_data, export_trains, render


def test_export_matches_the_run():
    corridor = Corridor(("SSM", "KMGE", "SSG"), (0, 1, 0), rule="automatic", headway=2)
    slow = Train("1/0", 0, (10, 20), "Pass", {1: Stop(1, 12)}, planned=(0, 11, 45))
    fast = Train("2/0", 5, (10, 10), "Raj", planned=(5, 15, 25))
    trains = [slow, fast]
    result = simulate(corridor, trains, timetable_order(trains))
    first, second = export_trains(corridor, trains, result, "W", {"1": "Slow", "2": "Fast"})

    assert first["path"] == [[0, 0.0], [0, 0.0], [10, 7.9], [17, 7.9], [37, 13.6]]
    assert first["planned"] == [[0, 0.0], [11, 7.9], [12, 7.9], [45, 13.6]]
    assert [(w["start"], w["end"], w["by"]) for w in first["waits"]] == [
        (10, 15, "2/0"),
        (15, 17, "2/0"),
    ]
    assert (first["delay"], first["waited"], first["loops"]) == (-8, 7, ["KMGE"])
    assert second["waits"] == []


def test_render_is_safe_and_complete():
    page = render("<script>__DATA__</script>", {"name": "</script>"})
    assert page.count("</script>") == 1
    assert json.loads(page[len("<script>") : -len("</script>")]) == {"name": "</script>"}


def test_template_loads_nothing_from_the_internet():
    text = TEMPLATE.read_text(encoding="utf-8")
    assert text.count("__DATA__") == 1
    assert "src=" not in text and "<link" not in text


@pytest.mark.skipif(
    not (data.RAW_DIR / "schedules.json").exists(), reason="run: python -m railsim.download"
)
def test_real_day():
    result = build_data("passenger_first", Scenario(goods_per_day=20, faults=True))
    assert {t["direction"] for t in result["trains"]} == {"W", "E"}
    for train in result["trains"]:
        minutes = [minute for minute, _ in train["path"]]
        assert minutes == sorted(minutes)
        for wait in train["waits"]:
            assert minutes[0] <= wait["start"] < wait["end"] <= minutes[-1]
