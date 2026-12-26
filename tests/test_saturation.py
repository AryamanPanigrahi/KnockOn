"""M5: the sums behind the saturation chart, checked on made-up curves."""

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "experiments"))
import saturation  # noqa: E402


def test_find_bend():
    x = np.arange(0.0, 210, 10)
    y = 5 + 0.1 * x + 3 * np.maximum(0, x - 120)
    assert saturation.find_bend(x, y) == pytest.approx(120, abs=1)


def curves(extra):
    """Passenger-first costs `extra` minutes more than first come, first served."""
    rows = []
    for goods, more in zip((20, 40, 60), extra):
        rows.append({"goods": goods, "rule": "fcfs", "all": 10.0})
        rows.append({"goods": goods, "rule": "passenger_first", "all": 10.0 + more})
    return pd.DataFrame(rows)


def test_break_even():
    assert saturation.break_even(curves([-4, -2, 2])) == pytest.approx(50)
    assert saturation.break_even(curves([1, 2, 3])) == 0
    assert saturation.break_even(curves([-3, -2, -1])) == math.inf


def test_limit():
    assert saturation.limit("as assumed") == 288
    assert saturation.limit("headway 6 min") == 240
    assert saturation.limit("arrival gap at the end 8 min") == 180
    # Eight hours hold 96 trains, less 44 / 3 passenger trains; plus all 44 of the day.
    assert saturation.limit("goods only 22:00 to 06:00") == pytest.approx(44 + 96 - 44 / 3)
