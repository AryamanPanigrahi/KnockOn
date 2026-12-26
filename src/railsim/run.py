"""Print average delays over many random days, for each dispatching rule.

    python -m railsim.run                          40 goods trains each way, with faults
    python -m railsim.run --goods 0 --no-faults    passenger trains only
"""

import argparse
from dataclasses import replace

import pandas as pd

from railsim.data import load_schedule
from railsim.engine import simulate
from railsim.metrics import exit_delays, find_broken_stops, find_violations
from railsim.model import Corridor, Result, Train
from railsim.scenario import Scenario, Timetable, build, make_policy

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
    problems = find_violations(corridor, result) + find_broken_stops(corridor, trains, result)
    if problems:
        raise RuntimeError(f"{len(problems)} broken rules, first: {problems[0]}")
    return corridor, trains, result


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
