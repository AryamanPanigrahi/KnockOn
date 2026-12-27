"""Count the real tracks on each stretch, using OpenStreetMap.

Idea: walk along the railway from Sasaram to DDU. Every 200 m, draw a short line
straight across it and count the tracks that line crosses.

Run from the repo root:  python -m railsim.tracks
The map is downloaded once into data/raw/. Standard library only.
Map data (c) OpenStreetMap contributors, ODbL.
"""

import csv
import heapq
import json
import math
import statistics
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

from railsim.corridor import KM
from railsim.download import RAW_DIR

MAP_FILE = RAW_DIR / "osm_tracks.json"
RESULT_FILE = Path("experiments/results/tracks.csv")
MAP_URL = "https://overpass-api.de/api/interpreter"
# Every rail line in a box around the corridor, as it was on one fixed date, so
# everyone gets the same map.
QUERY = """[out:json][timeout:90][date:"2026-12-26T00:00:00Z"];
way["railway"~"^(rail|construction)$"](24.85,82.95,25.36,84.10);
out body geom;"""

SASARAM = (24.957, 84.019)  # latitude, longitude
DDU = (25.280, 83.121)

EVERY = 0.2  # km between counts
REACH = 0.06  # km counted to each side
STATION = 1.0  # km left out around each station, where extra tracks begin and end

Point = tuple[float, float]  # km east, km north


def fetch() -> None:
    """Download the map, unless it is already there."""
    if MAP_FILE.exists():
        return
    body = urllib.parse.urlencode({"data": QUERY}).encode()
    request = urllib.request.Request(MAP_URL, body, {"User-Agent": "research-script"})
    with urllib.request.urlopen(request, timeout=120) as response:
        text = response.read()
    json.loads(text)  # fails here if the server sent an error page
    MAP_FILE.parent.mkdir(parents=True, exist_ok=True)
    MAP_FILE.write_bytes(text)


def to_km(lat: float, lon: float) -> Point:
    """Treat the small area as flat: one degree is about 111 km."""
    return lon * 111.195 * math.cos(math.radians(25.1)), lat * 111.195


def kind(tags: dict) -> str:
    """What a piece of track is for."""
    if tags["railway"] == "construction":
        return "building"
    if tags.get("operator") == "DFCCIL":
        return "freight_corridor"
    if "service" in tags:  # sidings, yards and crossovers
        return "side"
    return "running"


def find_route(ways: list[dict], start: Point, end: Point) -> list[Point]:
    """The shortest way along running lines (Dijkstra's algorithm)."""
    place: dict[int, Point] = {}
    next_to = defaultdict(list)
    for way in ways:
        if kind(way["tags"]) != "running":
            continue
        for node, point in zip(way["nodes"], way["geometry"]):
            place[node] = to_km(point["lat"], point["lon"])
        for a, b in zip(way["nodes"], way["nodes"][1:]):
            length = math.dist(place[a], place[b])
            next_to[a].append((b, length))
            next_to[b].append((a, length))

    first = min(place, key=lambda node: math.dist(place[node], start))
    last = min(place, key=lambda node: math.dist(place[node], end))
    best = {first: 0.0}
    came_from: dict[int, int] = {}
    queue = [(0.0, first)]
    while queue:
        so_far, node = heapq.heappop(queue)
        if node == last:
            break
        if so_far > best[node]:
            continue
        for other, length in next_to[node]:
            if so_far + length < best.get(other, math.inf):
                best[other] = so_far + length
                came_from[other] = node
                heapq.heappush(queue, (so_far + length, other))
    if last not in best:
        raise ValueError("the map has a gap: no unbroken route between the two ends")

    route = [last]
    while route[-1] != first:
        route.append(came_from[route[-1]])
    return [place[node] for node in reversed(route)]


def count_across(ways: list[dict], at: Point, heading: Point) -> Counter:
    """Count the tracks crossed by a short line drawn straight across the railway.

    `heading` is the direction of the railway here, as a step of length 1.
    """
    east, north = heading
    found = Counter()
    for way in ways:
        points = [to_km(p["lat"], p["lon"]) for p in way["geometry"]]
        for a, b in zip(points, points[1:]):
            # How far ahead of the cut each end of this piece of track is
            ahead_a = (a[0] - at[0]) * east + (a[1] - at[1]) * north
            ahead_b = (b[0] - at[0]) * east + (b[1] - at[1]) * north
            if (ahead_a < 0) == (ahead_b < 0):
                continue  # both ends on the same side, so it does not cross
            share = ahead_a / (ahead_a - ahead_b)
            x = a[0] + share * (b[0] - a[0]) - at[0]
            y = a[1] + share * (b[1] - a[1]) - at[1]
            if abs(y * east - x * north) <= REACH:
                found[kind(way["tags"])] += 1
    return found


def count_along(ways: list[dict], route: list[Point]) -> list[tuple[float, Counter]]:
    """(km from the start, tracks found) every 200 m along the route."""
    counts = []
    done, target = 0.0, EVERY / 2
    for a, b in zip(route, route[1:]):
        length = math.dist(a, b)
        while length and target <= done + length:
            heading = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
            step = target - done
            at = (a[0] + heading[0] * step, a[1] + heading[1] * step)
            counts.append((target, count_across(ways, at, heading)))
            target += EVERY
        done += length
    return counts


def by_stretch(counts: list[tuple[float, Counter]], km: dict[str, float]) -> list[dict]:
    """Summarise the counts between each pair of neighbouring stations."""
    rows = []
    names = list(km)
    for a, b in zip(names, names[1:]):
        inside = [found for at, found in counts if km[a] + STATION <= at <= km[b] - STATION]
        running = [found["running"] for found in inside]
        usual = statistics.mode(running)
        rows.append(
            {
                "from": a,
                "to": b,
                "km": round(km[b] - km[a], 1),
                "running": usual,
                "fewest": min(running),
                "most": max(running),
                "agree_%": round(100 * running.count(usual) / len(running)),
                "freight_corridor": statistics.mode(f["freight_corridor"] for f in inside),
                "building": max(f["building"] for f in inside),
                "cuts": len(inside),
            }
        )
    return rows


def main() -> None:
    fetch()
    ways = [e for e in json.loads(MAP_FILE.read_text("utf-8"))["elements"] if e["type"] == "way"]
    route = find_route(ways, to_km(*SASARAM), to_km(*DDU))
    rows = by_stretch(count_along(ways, route), KM)
    RESULT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with RESULT_FILE.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print("  ".join(f"{name:>8}" for name in rows[0]))
    for row in rows:
        print("  ".join(f"{str(value):>8}" for value in row.values()))
    print(f"Saved to {RESULT_FILE}. Map data (c) OpenStreetMap contributors, ODbL.")


if __name__ == "__main__":
    main()
