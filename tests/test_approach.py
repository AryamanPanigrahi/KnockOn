"""Tiny made-up track maps. Trains run west, from east = 3 to the platforms at 0."""

from railsim.approach import TrackMap, trains_through
from railsim.tracks import to_km

ORIGIN = to_km(25.0, 83.0)
KM_EAST = 1 / (to_km(25.0, 84.0)[0] - ORIGIN[0])  # degrees for one km
KM_NORTH = 1 / (to_km(26.0, 83.0)[1] - ORIGIN[1])


def track(points, **tags):
    """points: {map point number: (km east, km north)}"""
    return {
        "nodes": list(points),
        "geometry": [
            {"lat": 25.0 + north * KM_NORTH, "lon": 83.0 + east * KM_EAST}
            for east, north in points.values()
        ],
        "tags": {"railway": "rail", **tags},
    }


def through(ways, starts, stops, use_yards=False):
    return trains_through(TrackMap(ways, ORIGIN), starts, stops, use_yards)


TOP = {1: (3, 0.1), 2: (2, 0.1), 3: (0, 0.1)}
BOTTOM = {11: (3, 0), 12: (2, 0), 13: (0, 0)}


def test_two_separate_tracks_carry_two_trains():
    assert through([track(TOP), track(BOTTOM)], [(1, 2), (11, 12)], {3, 13})[0] == 2


def test_tracks_that_merge_carry_one_and_show_where():
    joins = {1: (3, 0.1), 2: (2, 0.1), 12: (1.8, 0.05), 13: (0, 0)}
    splits = {11: (3, 0), 12: (1.8, 0.05), 3: (0, 0.1)}
    count, tight = through([track(joins), track(splits)], [(1, 2), (11, 12)], {3, 13})
    assert count == 1
    assert [round(east, 1) for east, _ in tight] == [1.8]


def test_a_train_cannot_reverse_onto_another_track():
    # The bottom track is only joined by a piece that leads back the way it came
    back = {3: (0.5, 0.1), 12: (2, 0)}
    top = {1: (3, 0.1), 2: (2, 0.1), 3: (0.5, 0.1)}
    assert through([track(top), track(BOTTOM), track(back)], [(1, 2)], {13})[0] == 0


def test_yard_tracks_count_only_when_allowed():
    yard = track({2: (2.9, 0.1), 5: (2.0, 0.1)}, service="yard")
    ways = [track({1: (3, 0.1), 2: (2.9, 0.1)}), yard, track({5: (2.0, 0.1), 3: (0, 0.1)})]
    assert through(ways, [(1, 2)], {3})[0] == 0
    assert through(ways, [(1, 2)], {3}, use_yards=True)[0] == 1


def test_finds_the_main_tracks_heading_west():
    tracks = TrackMap([track(TOP), track(BOTTOM, service="yard")], ORIGIN)
    assert tracks.entering(2.5, -1, 1) == [(1, 2)]
