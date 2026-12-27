"""Do the tracks into DDU merge before the platforms? Checked on OpenStreetMap.

Idea: put one train on each track well outside DDU. How many can reach a platform
without any two of them ever using the same piece of track? If four tracks come in
but only three trains get through, the tracks merge somewhere.

This is a classic puzzle called "maximum flow". It says what the track layout
allows, not how the railway really uses it.

Run from the repo root:  python -m railsim.approach
Standard library only. Map data (c) OpenStreetMap contributors, ODbL.
"""

import json
import math
import urllib.parse
import urllib.request
from collections import defaultdict, deque

from railsim.download import RAW_DIR
from railsim.tracks import DDU, MAP_FILE, MAP_URL, Point, fetch, kind, to_km

STOPS_FILE = RAW_DIR / "osm_ddu_stops.json"
# The points on the map that mark where trains stop at DDU's platforms: one per track
STOPS_QUERY = """[out:json][timeout:60][date:"2026-12-26T00:00:00Z"];
node["railway"="stop"](25.27,83.10,25.29,83.14);
out body;"""

# Where the imaginary trains start, in km east and north of DDU: (east, south edge, north edge)
FROM_SASARAM = (7.5, -3.0, 1.0)
FROM_PATNA = (6.5, 3.0, 8.0)
STATION_AREA = 1.5  # km. Closer in than this, side tracks lead to platforms, so they count
STRAIGHT = 0.9  # a train cannot turn sharply: 1 is dead straight, 0 is a right angle

Step = tuple[int, int]  # moving from one map point to the next


class TrackMap:
    """Map points, how they join up, and what each piece of track is for."""

    def __init__(self, ways: list[dict], centre: Point) -> None:
        self.place: dict[int, Point] = {}
        self.next_to: dict[int, set[int]] = defaultdict(set)
        self.main: dict[Step, bool] = {}  # is this piece a main running line?
        self.yard: set[Step] = set()  # yard and siding pieces outside the station area
        for way in ways:
            what = kind(way["tags"])
            if what == "building":
                continue
            for node, point in zip(way["nodes"], way["geometry"]):
                east, north = to_km(point["lat"], point["lon"])
                self.place[node] = (east - centre[0], north - centre[1])
            is_yard = (
                what == "side"
                and way["tags"].get("service") != "crossover"
                and min(self.place[node][0] for node in way["nodes"]) > STATION_AREA
            )
            for a, b in zip(way["nodes"], way["nodes"][1:]):
                for step in ((a, b), (b, a)):
                    self.next_to[step[0]].add(step[1])
                    self.main[step] = what == "running"
                    if is_yard:
                        self.yard.add(step)

    def onward(self, step: Step, use_yards: bool) -> list[Step]:
        """Where a train can go next without a sharp turn or reversing."""
        a, b = step
        found = []
        for c in self.next_to[b]:
            if c == a or (not use_yards and (b, c) in self.yard):
                continue
            (ax, ay), (bx, by), (cx, cy) = self.place[a], self.place[b], self.place[c]
            lengths = math.hypot(bx - ax, by - ay) * math.hypot(cx - bx, cy - by)
            if (bx - ax) * (cx - bx) + (by - ay) * (cy - by) >= STRAIGHT * lengths:
                found.append((b, c))
        return found

    def entering(self, east: float, south: float, north: float) -> list[Step]:
        """The main tracks that cross a north-south line, heading west."""
        found = []
        for (a, b), is_main in self.main.items():
            (ax, ay), (bx, by) = self.place[a], self.place[b]
            if is_main and ax > east >= bx:
                crosses_at = ay + (by - ay) * (ax - east) / (ax - bx)
                if south < crosses_at < north:
                    found.append((a, b))
        return found


def trains_through(
    tracks: TrackMap, starts: list[Step], stops: set[int], use_yards: bool
) -> tuple[int, list[Point]]:
    """How many trains can reach the platforms with no track shared, and where it is tight.

    Each map point can be used once. Keep finding one more route, letting it push
    earlier routes aside, until no more fit (the Ford-Fulkerson method).
    """
    room: dict = defaultdict(dict)

    def link(a, b) -> None:
        room[a][b] = 1
        room[b].setdefault(a, 0)

    waiting, seen = list(starts), set()
    for step in starts:
        link("start", step)
    while waiting:
        step = waiting.pop()
        if step in seen:
            continue
        seen.add(step)
        point = step[1]
        # Every route through a point must use this one link, so only one can
        link(step, ("in", point))
        link(("in", point), ("out", point))
        if point in stops:
            link(("out", point), "platforms")
        for after in tracks.onward(step, use_yards):
            link(("out", point), after)
            waiting.append(after)

    count = 0
    while True:
        came_from = {"start": None}
        queue = deque(["start"])
        while queue and "platforms" not in came_from:
            here = queue.popleft()
            for there, free in room[here].items():
                if free and there not in came_from:
                    came_from[there] = here
                    queue.append(there)
        if "platforms" not in came_from:
            break
        here = "platforms"
        while came_from[here] is not None:
            before = came_from[here]
            room[before][here] -= 1
            room[here][before] += 1
            here = before
        count += 1

    # The tight spots: points we can reach but not get past
    tight = [
        tracks.place[at[1]]
        for at in came_from
        if at[0] == "in" and ("out", at[1]) not in came_from
    ]
    return count, tight


def fetch_stops() -> None:
    """Download the stopping points at DDU, unless they are already there."""
    if STOPS_FILE.exists():
        return
    body = urllib.parse.urlencode({"data": STOPS_QUERY}).encode()
    request = urllib.request.Request(MAP_URL, body, {"User-Agent": "research-script"})
    with urllib.request.urlopen(request, timeout=90) as response:
        text = response.read()
    json.loads(text)  # fails here if the server sent an error page
    STOPS_FILE.write_bytes(text)


def main() -> None:
    fetch()
    fetch_stops()
    ways = [e for e in json.loads(MAP_FILE.read_text("utf-8"))["elements"] if e["type"] == "way"]
    tracks = TrackMap(ways, to_km(*DDU))
    nodes = {e["id"] for e in json.loads(STOPS_FILE.read_text("utf-8"))["elements"]}
    stops = {node for node in nodes if node in tracks.place}
    sasaram, patna = tracks.entering(*FROM_SASARAM), tracks.entering(*FROM_PATNA)
    print(f"Platform tracks marked on the map: {len(stops)}")
    for use_yards in (False, True):
        print("\nYard tracks allowed too:" if use_yards else "\nMain tracks only:")
        for name, starts in (
            ("From Sasaram", sasaram),
            ("From Patna", patna),
            ("Both together", sasaram + patna),
        ):
            count, tight = trains_through(tracks, starts, stops, use_yards)
            where = ", ".join(f"{math.hypot(*spot):.1f}" for spot in sorted(tight))
            print(
                f"  {name:<14} {len(starts)} tracks in, {count} trains reach separate platforms"
                + (f"  (tight spots, km from DDU: {where})" if count < len(starts) else "")
            )
    print("\nMap data (c) OpenStreetMap contributors, ODbL.")


if __name__ == "__main__":
    main()
