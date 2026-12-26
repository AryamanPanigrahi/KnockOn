"""M1: one test per known data problem, then the checkpoint on the real files."""

import logging

import pandas as pd
import pytest

from railsim import data
from railsim.data import STATIONS, clean_schedule, parse_time, unwrap


def make_train(number="1", start=600, codes=STATIONS, step=5):
    """A made-up train that passes one station every `step` minutes."""
    rows = []
    for i, code in enumerate(codes):
        minute = (start + i * step) % data.DAY
        clock = f"{minute // 60:02d}:{minute % 60:02d}:00"
        rows.append(
            {"train_number": number, "train_name": "Test", "station_code": code,
             "id": i, "arrival": clock, "departure": clock}
        )
    return rows


TYPES = {"1": "Exp", "2": "Exp"}


# --- Small made-up cases ---

def test_none_is_a_string():
    assert parse_time("None") is None
    assert parse_time("07:55:00") == 475


def test_unwrap_midnight():
    assert unwrap([1430, 10, 20]) == [1430, 1450, 1460]
    assert unwrap([None, 1430, 10, None]) == [None, 1430, 1450, None]


def test_train_crossing_midnight():
    result = clean_schedule(make_train(start=1420), TYPES)
    assert result["arr"].tolist() == [1420 + 5 * i for i in range(15)]


def test_rows_are_sorted_by_id():
    result = clean_schedule(make_train()[::-1], TYPES)
    assert result["station"].tolist() == STATIONS


def test_direction():
    rows = make_train("1") + make_train("2", codes=STATIONS[::-1])
    result = clean_schedule(rows, TYPES)
    assert result.groupby("train")["direction"].first().to_dict() == {"1": "W", "2": "E"}


def test_focm_row_dropped_but_train_kept():
    rows = make_train()
    focm = rows[5] | {"station_code": "FOCM", "arrival": "None", "departure": "None", "id": 5.5}
    result = clean_schedule(rows + [focm], TYPES)
    assert result["station"].tolist() == STATIONS


def test_train_without_times_dropped_and_logged(caplog):
    blank = [r | {"arrival": "None", "departure": "None"} for r in make_train("2")]
    with caplog.at_level(logging.WARNING):
        result = clean_schedule(make_train("1") + blank, TYPES)
    assert set(result["train"]) == {"1"}
    assert "Dropped train 2" in caplog.text


def test_missing_time_inside_corridor_is_an_error():
    rows = make_train()
    rows[5]["arrival"] = "None"
    with pytest.raises(ValueError, match="missing time"):
        clean_schedule(rows, TYPES)


def test_time_going_backwards_is_an_error():
    rows = make_train()
    rows[5]["arrival"] = rows[5]["departure"] = "09:00:00"
    with pytest.raises(ValueError, match="out of order"):
        clean_schedule(rows, TYPES)


# --- The real files ---

needs_data = pytest.mark.skipif(
    not (data.RAW_DIR / "schedules.json").exists(),
    reason="run: python -m railsim.download",
)


@pytest.fixture(scope="module")
def schedule():
    return data.load_schedule()


@needs_data
def test_checkpoint_train_counts(schedule):
    per_direction = schedule.groupby("direction")["train"].nunique().to_dict()
    assert per_direction == {"E": 54, "W": 54}
    assert "54292" not in set(schedule["train"])


@needs_data
def test_checkpoint_median_transit(schedule):
    medians = data.transit_times(schedule).groupby("direction")["minutes"].median()
    assert medians.to_dict() == {"E": 74.5, "W": 97.5}


@needs_data
def test_every_train_has_every_station_in_order(schedule):
    for _, train in schedule.groupby("train"):
        expected = STATIONS if train["direction"].iloc[0] == "W" else STATIONS[::-1]
        assert train["station"].tolist() == expected


@needs_data
def test_times_never_go_backwards(schedule):
    assert (schedule["dep"] >= schedule["arr"]).dropna().all()
    assert (data.segment_times(schedule)["minutes"] >= 0).all()


@needs_data
def test_mtge_position_not_used():
    stations = data.load_stations().set_index("station")
    assert pd.isna(stations.loc["MTGE", "lat"])
    assert stations.drop("MTGE")[["lat", "lon"]].notna().all().all()
