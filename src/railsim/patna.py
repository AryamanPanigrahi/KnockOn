"""Add the trains of the Patna line, which share the last 4 km into DDU.

The Patna line meets ours at a junction between Ganj Khawaja and DDU. From there to
DDU the map shows four main tracks for both lines: two for each direction.

So the junction becomes one more place in the corridor, called JN. It is not a
station: there are no loops, and trains only stop there when something is in the way.
Patna trains towards DDU join at JN. Patna trains away from DDU leave at JN.
"""

import math
import random
from collections import defaultdict
from dataclasses import replace

import pandas as pd

from railsim.corridor import FAST_PERCENTILE, KM, MAX_SPEED, TERMINATING, same_slot
from railsim.data import DAY, RAW_DIR, _read_json, parse_time, unwrap
from railsim.faults import add_faults
from railsim.freight import make_goods
from railsim.model import Corridor, Stop, Train

JUNCTION = "JN"
JUNCTION_KM = 4.3  # from DDU, measured on OpenStreetMap
BEFORE = "GAQ"
FIRST_PATNA = "KCA"  # Kuchman, the first station towards Patna in the 2016 timetable
FIRST_PATNA_KM = 10.4  # from DDU, straight-line distance on OpenStreetMap
LAST_KM = KM["MGS"] - KM[BEFORE]


def load_patna(raw_dir=RAW_DIR) -> pd.DataFrame:
    """2016 passenger trains between Kuchman and DDU, one row per train.

    out: minute it leaves the first of the two. arr, dep: at the second one.
    """
    types = {
        t["properties"]["number"]: t["properties"]["type"]
        for t in _read_json(raw_dir / "trains.json")["features"]
    }
    by_train = defaultdict(list)
    for row in _read_json(raw_dir / "schedules.json"):
        by_train[row["train_number"]].append(row)

    found = []
    for train, rows in by_train.items():
        rows.sort(key=lambda row: row["id"])
        for a, b in zip(rows, rows[1:]):
            direction = {(FIRST_PATNA, "MGS"): "W", ("MGS", FIRST_PATNA): "E"}.get(
                (a["station_code"], b["station_code"])
            )
            if direction:
                out, arr, dep = unwrap(
                    [parse_time(a["departure"]), parse_time(b["arrival"]), parse_time(b["departure"])]
                )
                found.append((train, types[train], direction, out, arr, dep))
    table = pd.DataFrame(found, columns=["train", "type", "direction", "out", "arr", "dep"])
    return table.astype({"out": "Int64", "arr": "Int64", "dep": "Int64"})


def pick_day(table: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Keep one train from each shared slot, like `corridor.pick_day`."""
    kept = []
    rows = list(table.sort_values("train").itertuples())
    random.Random(f"patna/{seed}").shuffle(rows)
    for row in rows:
        if not any(
            row.direction == other.direction and same_slot([row.out], [other.out]) for other in kept
        ):
            kept.append(row)
    return table.loc[[row.Index for row in kept]].sort_index()


def add_junction(
    corridor: Corridor, trains: list[Train], direction: str
) -> tuple[Corridor, list[Train]]:
    """Split the stretch between Ganj Khawaja and DDU in two, at the junction."""
    cut = corridor.stations.index(BEFORE if direction == "W" else "MGS")  # the stretch to split
    near = LAST_KM - JUNCTION_KM if direction == "W" else JUNCTION_KM  # km before the junction

    def moved(i: int) -> int:
        """The new number of a station or stretch. Of the split stretch, the first part."""
        return i + (i > cut)

    def insert(values: tuple, at: int, new) -> tuple:
        return (*values[:at], new, *values[at:])

    def split(train: Train) -> Train:
        minutes = train.run_times[cut]
        first = min(minutes - 1, max(1, round(minutes * near / LAST_KM)))
        run_times = (*train.run_times[:cut], first, minutes - first, *train.run_times[cut + 1 :])
        # When it should reach the junction: `first` minutes after leaving the station before
        stop = train.stops.get(cut)
        leaves = stop.not_before if stop else train.planned[cut]
        return replace(
            train,
            run_times=run_times,
            planned=insert(train.planned, cut + 1, leaves + first),
            stops={moved(i): stop for i, stop in train.stops.items()},
            longer_stops={moved(i): m for i, m in train.longer_stops.items()},
            slow_runs={moved(i): m for i, m in train.slow_runs.items()},
        )

    corridor = replace(
        corridor,
        stations=insert(corridor.stations, cut + 1, JUNCTION),
        loops=insert(corridor.loops, cut + 1, 0),
        blocks=tuple(replace(b, segment=moved(b.segment)) for b in corridor.blocks),
        # Two tracks for each direction between the junction and DDU
        fourth_on=frozenset({cut + 1 if direction == "W" else cut}),
    )
    return corridor, [split(train) for train in trains]


def patna_trains(
    table: pd.DataFrame,
    direction: str,
    places: int,
    goods_per_day: int,
    goods_speed: int,
    goods_length: int,
    faults: bool,
    seed: int,
    days: int,
) -> list[Train]:
    """The Patna line's trains, on the piece between the junction and DDU only.

    `places` is how many stations the corridor has, with the junction. Goods trains
    are synthetic.
    """
    day = pick_day(table, seed)
    day = day[day["direction"] == direction]
    fast = (
        table.assign(minutes=table["arr"] - table["out"])
        .groupby("type")["minutes"]
        .quantile(FAST_PERCENTILE, interpolation="lower")
    )
    trains = []
    for row in day.itertuples():
        whole = max(int(fast[row.type]), math.ceil(FIRST_PATNA_KM / MAX_SPEED * 60))
        run = max(2, round(whole * JUNCTION_KM / FIRST_PATNA_KM))
        for repeat in range(days):
            shift = repeat * DAY
            if direction == "W":
                ready = row.out + whole - run + shift
                arrives = row.arr + shift
                if pd.isna(row.dep):  # it ends here, and keeps its platform for a while
                    stay = TERMINATING
                else:
                    stay = row.dep - row.arr
                stops = {1: Stop(stay, arrives + stay)} if stay else {}
            else:
                ready, stops = row.out + shift, {}
                arrives = ready + run
            trains.append(
                Train(f"{row.train}/{repeat}", ready, (run,), row.type, stops, (ready, arrives))
            )
    for train in make_goods(
        direction,
        [0, JUNCTION_KM],
        per_day=goods_per_day,
        speed=goods_speed,
        length=goods_length,
        hours=(0, 24),
        seed=f"patna/{seed}",
        days=days,
    ):
        trains.append(replace(train, name="P" + train.name))
    if faults:
        trains = [add_faults(train, seed) for train in trains]
    return [_place(train, direction, places) for train in trains]


def _place(train: Train, direction: str, places: int) -> Train:
    """Put a train that knows only one stretch onto its place in the whole corridor."""
    first = places - 2 if direction == "W" else 0
    empty = places - 2 - first  # stretches it never uses, after its own

    return replace(
        train,
        run_times=(0,) * first + train.run_times + (0,) * empty,
        planned=(train.planned[0],) * first + train.planned + (train.planned[-1],) * empty,
        stops={first + i: stop for i, stop in train.stops.items()},
        longer_stops={},
        slow_runs={first + i: m for i, m in train.slow_runs.items()},
        start=first,
        end=None if direction == "W" else 1,
    )
