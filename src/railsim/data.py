"""Load and clean the 2016 DataMeet timetable for Sasaram-DDU.

Caution: the source has no days-of-running field. All trains returned here do
not necessarily run on the same day, so treating them as one day overstates
passenger traffic.
"""

import json
import logging
from collections import defaultdict
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

RAW_DIR = Path("data/raw")
DAY = 24 * 60  # minutes

# Station codes in order, towards DDU. The 2016 data calls DDU "MGS".
STATIONS = "SSM KMGE SSG KVD KTQ PSE MTGE BBU DGO DCX KMS SYJ CDMR GAQ MGS".split()

# MTGE's coordinates are almost identical to BBU's, but trains take about
# 4 minutes between them, so its position is wrong.
UNTRUSTED_POSITIONS = {"MTGE"}

# No train should take this long over about 100 km. If one appears to, its times
# are probably out of order rather than really crossing midnight.
MAX_TRANSIT = 8 * 60


def parse_time(text: str) -> int | None:
    """'07:55:00' -> 475 minutes after midnight. The string 'None' -> None."""
    if text == "None":
        return None
    hours, minutes, _seconds = text.split(":")
    return int(hours) * 60 + int(minutes)


def unwrap(times: list[int | None]) -> list[int | None]:
    """Make clock times keep increasing across midnight: 23:50, 00:10 -> 1430, 1450."""
    result = []
    offset = 0
    previous = None
    for time in times:
        if time is not None:
            if previous is not None and time + offset < previous:
                offset += DAY
            time += offset
            previous = time
        result.append(time)
    return result


def clean_schedule(rows: list[dict], train_types: dict[str, str]) -> pd.DataFrame:
    """Return one row per train per corridor station, in running order.

    Columns: train, name, type, direction ("W" towards DDU, "E" away), seq,
    station, arr, dep. Times are minutes after midnight on the day the train
    enters the corridor, so they can pass 1440. A missing arr or dep means the
    train starts or ends its journey there.
    """
    by_train = defaultdict(list)
    for row in rows:
        by_train[row["train_number"]].append(row)

    records = []
    for train, train_rows in by_train.items():
        if not set(STATIONS) <= {row["station_code"] for row in train_rows}:
            continue  # does not cover the full section

        train_rows.sort(key=lambda row: row["id"])
        codes = [row["station_code"] for row in train_rows]
        start, end = sorted((codes.index(STATIONS[0]), codes.index(STATIONS[-1])))
        section = train_rows[start : end + 1]

        # Drops FOCM, which has no times and is not a known station.
        unknown = sorted({r["station_code"] for r in section} - set(STATIONS))
        if unknown:
            log.info("Train %s: dropped rows at %s", train, ", ".join(unknown))
            section = [r for r in section if r["station_code"] in STATIONS]

        times = [parse_time(r[key]) for r in section for key in ("arrival", "departure")]
        if all(time is None for time in times):
            log.warning("Dropped train %s: no times on the corridor", train)
            continue

        order = [r["station_code"] for r in section]
        if order == STATIONS:
            direction = "W"
        elif order == STATIONS[::-1]:
            direction = "E"
        else:
            raise ValueError(f"Train {train}: unexpected station order {order}")

        # Only the outer end of the first and last station may lack a time.
        if None in times[1:-1]:
            raise ValueError(f"Train {train}: missing time inside the corridor")
        times = unwrap(times)
        if times[-2] - times[1] > MAX_TRANSIT:
            raise ValueError(f"Train {train}: times look out of order")

        for seq, row in enumerate(section):
            records.append(
                {
                    "train": train,
                    "name": row["train_name"],
                    "type": train_types[train],
                    "direction": direction,
                    "seq": seq,
                    "station": row["station_code"],
                    "arr": times[2 * seq],
                    "dep": times[2 * seq + 1],
                }
            )
    return pd.DataFrame(records).astype({"arr": "Int64", "dep": "Int64"})


def _read_json(path: Path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def load_schedule(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    """Read the raw files and return the cleaned corridor timetable."""
    trains = _read_json(raw_dir / "trains.json")["features"]
    types = {t["properties"]["number"]: t["properties"]["type"] for t in trains}
    return clean_schedule(_read_json(raw_dir / "schedules.json"), types)


def load_stations(raw_dir: Path = RAW_DIR) -> pd.DataFrame:
    """Corridor stations in order. Positions we do not trust are left blank."""
    features = {
        f["properties"]["code"]: f
        for f in _read_json(raw_dir / "stations.json")["features"]
    }
    records = []
    for code in STATIONS:
        lon, lat = features[code]["geometry"]["coordinates"]
        if code in UNTRUSTED_POSITIONS:
            log.warning("Ignoring the position of %s", code)
            lon = lat = None
        name = features[code]["properties"]["name"]
        records.append({"station": code, "name": name, "lat": lat, "lon": lon})
    return pd.DataFrame(records)


def transit_times(schedule: pd.DataFrame) -> pd.DataFrame:
    """Minutes per train from leaving the first station to reaching the last."""
    grouped = schedule.sort_values("seq").groupby(["train", "type", "direction"])
    # nth-style access, because first()/last() would silently skip missing times.
    result = grouped.agg(
        start=("dep", lambda s: s.iloc[0]), end=("arr", lambda s: s.iloc[-1])
    ).reset_index()
    result["minutes"] = result["end"] - result["start"]
    return result


def segment_times(schedule: pd.DataFrame) -> pd.DataFrame:
    """Scheduled minutes per train on each segment, excluding station stops."""
    ordered = schedule.sort_values(["train", "seq"])
    following = ordered.groupby("train")[["station", "arr"]].shift(-1)
    result = ordered.assign(to=following["station"], minutes=following["arr"] - ordered["dep"])
    result = result.dropna(subset=["to"]).rename(columns={"station": "from"})
    return result[["train", "type", "direction", "seq", "from", "to", "minutes"]]


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    schedule = load_schedule()
    transit = transit_times(schedule)
    print(f"Usable trains: {len(transit)}")
    print(transit.groupby("direction")["minutes"].agg(["count", "min", "median", "max"]))
    print("\nMedian minutes per segment (stops excluded):")
    segments = segment_times(schedule)
    for direction, group in segments.groupby("direction"):
        medians = group.groupby(["seq", "from", "to"])["minutes"].median()
        print(f"\n{direction}")
        for (_, a, b), minutes in medians.items():
            print(f"  {a:>4} -> {b:<4} {minutes:5.1f}")


if __name__ == "__main__":
    main()
