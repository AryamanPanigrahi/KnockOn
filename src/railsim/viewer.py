"""Write one run as a self-contained HTML page: viewer/replay.html.

    python -m railsim.viewer                          40 goods trains each way, with faults
    python -m railsim.viewer --goods 0 --no-faults    passenger trains only
    python -m railsim.viewer --policy fcfs            another dispatching rule

viewer/template.html is the page itself; this file only fills in the data.
"""

import argparse
import json
from pathlib import Path

from railsim.corridor import KM
from railsim.data import DAY, STATIONS, load_schedule, load_stations
from railsim.engine import simulate
from railsim.metrics import exit_delays, find_broken_stops, find_violations
from railsim.model import Corridor, Result, Train
from railsim.scenario import POLICIES, Scenario, Timetable, build, make_policy

TEMPLATE = Path("viewer/template.html")
OUTPUT = Path("viewer/replay.html")


def export_trains(
    corridor: Corridor, trains: list[Train], result: Result, direction: str, names: dict[str, str]
) -> list[dict]:
    """Describe each train as points [minute, km], plus its waits and delay."""
    km = [KM[station] for station in corridor.stations]
    delays = exit_delays(corridor, trains, result).set_index("train")
    waits = {train.name: [] for train in trains}
    for wait in result.waits:
        waits[wait.train].append(
            {"start": wait.start, "end": wait.end, "place": wait.place,
             "reason": wait.reason, "by": wait.blocked_by}
        )

    rows = []
    for train in trains:
        actual, planned = [[train.ready - train.late_entry, km[0]]], []
        last = len(km) - 1
        for i, station in enumerate(corridor.stations):
            if i > 0:
                actual.append([result.arrivals[train.name][station], km[i]])
            if i < last:
                actual.append([result.departures[train.name][station], km[i]])
            planned.append([train.planned[i], km[i]])
            if i in train.stops and i < last:
                planned.append([train.stops[i].not_before, km[i]])
        number = train.name.split("/")[0]
        rows.append(
            {
                "id": train.name,
                "number": number,
                "name": names.get(number, "Goods train (synthetic)"),
                "type": train.type,
                "direction": direction,
                "path": actual,
                "planned": planned,
                "waits": sorted(waits[train.name], key=lambda wait: wait["start"]),
                "loops": [s for name, s in result.loop_stays if name == train.name],
                "delay": int(delays.loc[train.name, "delay"]),
                "waited": int(delays.loc[train.name, "waited"]),
                "faults": int(delays.loc[train.name, "faults"]),
            }
        )
    return rows


def build_data(policy: str, scenario: Scenario) -> dict:
    """Simulate both directions for three days and keep what the middle day shows."""
    schedule = load_schedule()
    timetable = Timetable(schedule)
    names = dict(zip(schedule["train"], schedule["name"]))
    station_names = dict(load_stations()[["station", "name"]].values)

    rows = []
    for direction in ("W", "E"):
        corridor, trains = build(timetable, direction, scenario)
        result = simulate(corridor, trains, make_policy(policy, corridor, trains))
        problems = find_violations(corridor, result)
        problems += find_broken_stops(corridor, trains, result)
        if problems:
            raise RuntimeError(f"Run breaks the rules: {problems[0]}")
        rows += export_trains(corridor, trains, result, direction, names)

    start, end = DAY, 2 * DAY
    rows = [row for row in rows if row["path"][0][0] < end and row["path"][-1][0] > start]
    return {
        "policy": policy,
        "seed": scenario.seed,
        "goods": scenario.goods_per_day,
        "goods_speed": scenario.goods_speed,
        "faults": scenario.faults,
        "headway": corridor.headway,
        "start": start,
        "end": end,
        "stations": [
            {"code": code, "name": station_names[code].title(), "km": KM[code]}
            for code in STATIONS
        ],
        "trains": rows,
    }


def render(template: str, data: dict) -> str:
    """Put the data inside the page."""
    # "</" inside the data could close the script tag early, so it is escaped.
    text = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    if template.count("__DATA__") != 1:
        raise ValueError("The template must contain __DATA__ exactly once")
    return template.replace("__DATA__", text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Write viewer/replay.html")
    parser.add_argument("--policy", choices=POLICIES, default=POLICIES[0])
    parser.add_argument("--goods", type=int, default=40, help="goods trains a day, each way")
    parser.add_argument("--faults", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--seed", type=int, default=0, help="which random day to show")
    args = parser.parse_args()
    scenario = Scenario(goods_per_day=args.goods, faults=args.faults, seed=args.seed)
    data = build_data(args.policy, scenario)
    OUTPUT.write_text(render(TEMPLATE.read_text(encoding="utf-8"), data), encoding="utf-8")
    print(f"Wrote {OUTPUT} ({len(data['trains'])} trains). Open it in a browser.")


if __name__ == "__main__":
    main()
