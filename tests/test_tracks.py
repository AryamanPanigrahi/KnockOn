"""Checks on the track counter, using tiny made-up maps."""

import math
from collections import Counter

import pytest

from railsim.tracks import by_stretch, count_across, count_along, find_route, kind, to_km

LAT = 0.00005  # about 5.5 m, the usual distance between two tracks


def track(offset, west=84.00, east=84.02, first_node=0, **tags):
    """One straight east-west track, `offset` tracks north of the first."""
    return {
        "tags": {"railway": "rail", **tags},
        "nodes": [first_node, first_node + 1],
        "geometry": [{"lat": 25 + offset * LAT, "lon": lon} for lon in (west, east)],
    }


def test_kinds():
    assert kind({"railway": "rail"}) == "running"
    assert kind({"railway": "rail", "service": "yard"}) == "side"
    assert kind({"railway": "rail", "operator": "DFCCIL"}) == "freight_corridor"
    assert kind({"railway": "construction"}) == "building"


def test_only_nearby_tracks_are_counted():
    far_away = track(30)  # about 165 m north
    ways = [track(0), track(1), track(2, service="siding"), track(-4, operator="DFCCIL"), far_away]
    found = count_across(ways, to_km(25, 84.01), (1.0, 0.0))
    assert found == Counter(running=2, side=1, freight_corridor=1)


def test_a_long_straight_track_is_not_missed():
    """The first version skipped tracks whose ends were both far from the cut."""
    found = count_across([track(0, west=83.9, east=84.1)], to_km(25, 84.0), (1.0, 0.0))
    assert found["running"] == 1


def test_a_track_that_ends_is_only_counted_where_it_exists():
    ways = [track(0), track(1, east=84.01, first_node=10)]
    counts = count_along(ways, [to_km(25, 84.00), to_km(25, 84.02)])
    seen = [found["running"] for _, found in counts]
    assert seen == [2] * 5 + [1] * 5  # 2 km long, one count every 200 m


def test_route_takes_the_short_way_and_avoids_sidings():
    a, middle, b = {"lat": 25, "lon": 84.0}, {"lat": 25.02, "lon": 84.01}, {"lat": 25, "lon": 84.02}
    straight_siding = {"tags": {"railway": "rail", "service": "yard"}, "nodes": [1, 3], "geometry": [a, b]}
    bent = {"tags": {"railway": "rail"}, "nodes": [1, 2, 3], "geometry": [a, middle, b]}
    assert len(find_route([straight_siding, bent], to_km(25, 84.0), to_km(25, 84.02))) == 3
    straight = {**straight_siding, "tags": {"railway": "rail"}}
    assert len(find_route([straight, bent], to_km(25, 84.0), to_km(25, 84.02))) == 2


def test_a_gap_in_the_map_is_reported():
    ways = [track(0, east=84.005), track(0, west=84.015, first_node=10)]
    with pytest.raises(ValueError, match="gap"):
        find_route(ways, to_km(25, 84.0), to_km(25, 84.02))


def test_stretches_leave_out_the_stations():
    counts = [(0.5, Counter(running=9)), (2.0, Counter(running=3)), (3.0, Counter(running=3)), (4.5, Counter(running=9))]
    (row,) = by_stretch(counts, {"A": 0.0, "B": 5.0})
    assert (row["running"], row["fewest"], row["most"], row["cuts"]) == (3, 3, 3, 2)
    assert math.isclose(row["agree_%"], 100)
