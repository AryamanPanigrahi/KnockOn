"""Print average delays over many random days, for each dispatching rule.

    python -m railsim.run                          40 goods trains each way, with faults
    python -m railsim.run --goods 0 --no-faults    passenger trains only
"""

import argparse
from dataclasses import replace

import pandas as pd

from railsim.data import load_schedule
from railsim.engine import simulate, simulate_pair
from railsim.metrics import exit_delays, find_broken_stops, find_head_on, find_violations
from railsim.model import Corridor, Result, Train
from railsim.scenario import Scenario, Timetable, build, make_policy

# How the third track is used: not at all, by one direction only, or by both.
THIRD_TRACK = ("none", "W", "E", "shared")
RULES = ("fcfs", "passenger_first")


def run_checked(
    timetable: Timetable, direction: str, scenario: Scenario, policy: str, changes: dict = {}
) -> tuple[Corridor, list[Train], Result]:
    """Simulate and check the rules.

    `changes` replaces settings of the corridor, for example {"headway": 5}.
    """
    corridor, trains = build(timetable, direction, scenario)
    corridor = replace(corridor, **changes)
    result = simulate(corridor, trains, make_policy(policy, corridor, trains))
    _check(find_violations(corridor, result) + find_broken_stops(corridor, trains, result))
    return corridor, trains, result


def _check(problems: list[str]) -> None:
    if problems:
        raise RuntimeError(f"{len(problems)} broken rules, first: {problems[0]}")


def run_both(
    timetable: Timetable, scenario: Scenario, policy: str, third: str, changes: dict[str, dict] = {}
) -> dict[str, tuple[Corridor, list[Train], Result]]:
    """Simulate and check both directions, with the third track used as `third` says.

    `changes` replaces corridor settings per direction, for example {"W": {"headway": 5}}.
    """
    if third not in THIRD_TRACK:
        raise ValueError(f"Unknown use of the third track: {third}")
    changes = {
        d: {**changes.get(d, {}), "third_track": third in (d, "shared")} for d in ("W", "E")
    }
    if third != "shared":  # the two directions do not affect each other
        return {d: run_checked(timetable, d, scenario, policy, changes[d]) for d in ("W", "E")}

    parts = []
    for d in ("W", "E"):
        corridor, trains = build(timetable, d, scenario)
        corridor = replace(corridor, **changes[d])
        parts.append((corridor, trains, make_policy(policy, corridor, trains)))
    results = simulate_pair(*parts)
    done = [(corridor, trains, r) for (corridor, trains, _), r in zip(parts, results)]
    for (corridor, trains, result), oncoming in zip(done, results[::-1]):
        _check(find_violations(corridor, result, oncoming) + find_broken_stops(corridor, trains, result))
    _check(find_head_on(*((corridor, result) for corridor, _, result in done)))
    return dict(zip(("W", "E"), done))


def run_day(
    timetable: Timetable, direction: str, scenario: Scenario, policy: str, changes: dict = {}
) -> pd.DataFrame:
    """Like `run_checked`, but return the delays of the middle day."""
    delays = exit_delays(*run_checked(timetable, direction, scenario, policy, changes))
    return delays[delays["train"].str.endswith("/1")]


def summarise(delays: pd.DataFrame) -> dict[str, float]:
    return {
        "average_delay": delays["delay"].mean(),
        "average_late": delays["delay"].clip(lower=0).mean(),  # early counts as 0
        "over_15_late_%": (delays["delay"] > 15).mean() * 100,
        "worst": delays["delay"].max(),
        "waited": delays["waited"].mean(),
        "faults": delays["faults"].mean(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Average delays for each rule")
    parser.add_argument("--goods", type=int, default=40, help="goods trains a day, each way")
    parser.add_argument("--faults", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--seeds", type=int, default=10, help="how many random days")
    args = parser.parse_args()

    timetable = Timetable(load_schedule())
    rows = []
    for seed in range(args.seeds):
        scenario = Scenario(goods_per_day=args.goods, faults=args.faults, seed=seed)
        for direction in ("W", "E"):
            for rule in RULES:
                delays = run_day(timetable, direction, scenario, rule)
                is_goods = delays["type"] == "Goods"
                for kind, group in (("passenger", delays[~is_goods]), ("goods", delays[is_goods])):
                    if len(group):
                        key = {"trains": kind, "direction": direction, "rule": rule}
                        rows.append(key | summarise(group))
    table = pd.DataFrame(rows).groupby(["trains", "direction", "rule"], sort=False).mean()
    print(f"\n{args.goods} synthetic goods trains each way, faults: {args.faults}.")
    print(f"Average of {args.seeds} random days. Minutes per train; negative = early.\n")
    print(table.round(1).to_string())


if __name__ == "__main__":
    main()
