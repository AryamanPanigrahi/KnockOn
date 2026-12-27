"""M8, small: does planning two hours ahead beat the simple rules?

    python experiments/plan_ahead.py               the comparison without the solver, 3 minutes
    python experiments/plan_ahead.py --solver      add the solver: 1 to 2 hours, can be resumed
    python experiments/plan_ahead.py --plot-only   print the saved results, run nothing

Only towards DDU, and only the busy night hours. Each rule runs from 21:00 to
08:00; we measure the trains due to enter between midnight and 06:00.
"""

import argparse
import time

import pandas as pd
from common import RESULTS, interval, run_jobs

from railsim.data import DAY
from railsim.engine import simulate
from railsim.metrics import exit_delays, find_broken_stops, find_violations
from railsim.scenario import Scenario, Timetable, build, make_policy

GOODS = 140
SEEDS = 30
START, FIRST, LAST, END = DAY - 3 * 60, DAY, DAY + 6 * 60, DAY + 8 * 60
WEIGHTS = (1, 3, 10)
SIMPLE = ["passenger_first", "fcfs", *(f"least_total_delay:{w}" for w in WEIGHTS)]
TRY_RULES = [f"try_rules:{w}" for w in WEIGHTS]  # look ahead, but only follow simple rules
SOLVER = ["plan_ahead:3"]  # look ahead and let the solver improve; one weight, as it is slow
RULES = SIMPLE + TRY_RULES + SOLVER


def run_hours(timetable: Timetable, job: tuple) -> dict:
    rule, seed = job
    began = time.perf_counter()
    corridor, trains = build(timetable, "W", Scenario(goods_per_day=GOODS, faults=True, seed=seed))
    trains = [train for train in trains if START <= train.planned[0] < END]
    result = simulate(corridor, trains, make_policy(rule, corridor, trains))
    problems = find_violations(corridor, result) + find_broken_stops(corridor, trains, result)
    if problems:
        raise RuntimeError(f"{rule}, day {seed}: {problems[0]}")
    delays = exit_delays(corridor, trains, result)
    delays = delays[[FIRST <= train.planned[0] < LAST for train in trains]]
    is_goods = delays["type"] == "Goods"
    return {
        "rule": rule, "seed": seed,
        "passengers": (~is_goods).sum(), "goods": is_goods.sum(),
        "passenger": delays.loc[~is_goods, "delay"].mean(),
        "goods_delay": delays.loc[is_goods, "delay"].mean(),
        "worst": delays["delay"].max(),
        "seconds": time.perf_counter() - began,
    }


def score(results: pd.DataFrame, weight: int) -> pd.DataFrame:
    """Weighted average delay: a row per day, a column per rule."""
    total = weight * results["passengers"] * results["passenger"] + results["goods"] * results["goods_delay"]
    value = total / (weight * results["passengers"] + results["goods"])
    return results.assign(score=value).pivot(index="seed", columns="rule", values="score")


def report(results: pd.DataFrame) -> None:
    print(f"\nTowards DDU, trains entering 00:00-06:00, {GOODS} synthetic goods trains a day, "
          f"{results['seed'].nunique()} random days")
    table = results.groupby("rule")[["passenger", "goods_delay", "worst", "seconds"]].mean()
    for weight in WEIGHTS:
        table[f"weight {weight}"] = score(results, weight).mean()
    print(table.loc[[r for r in RULES if r in table.index]].round(1).to_string())
    print("\nLooking ahead against the best simple rule, on the same days (minus = looking ahead is better):")
    for rule in TRY_RULES + SOLVER:
        weight = int(rule.split(":")[1])
        scores = score(results, weight).dropna(axis=1, how="all")
        if rule not in scores:
            continue
        scores = scores.dropna()  # only days that every rule has run
        best = scores[SIMPLE].mean().idxmin()
        for other in [best] + ([f"try_rules:{weight}"] if rule in SOLVER else []):
            difference = scores[rule] - scores[other]
            print(f"  {rule:<13} {difference.mean():+.1f} ± {interval(difference):.1f} minutes against "
                  f"{other}; better on {(difference < 0).sum()} of {len(difference)} days")


def main() -> None:
    parser = argparse.ArgumentParser(description="Planning ahead against the simple rules")
    parser.add_argument("--solver", action="store_true")
    parser.add_argument("--plot-only", action="store_true")
    args = parser.parse_args()
    quick, slow = RESULTS / "plan_ahead.csv", RESULTS / "plan_ahead_solver.csv"
    if args.solver:
        done = pd.read_csv(slow) if slow.exists() else pd.DataFrame({"rule": [], "seed": []})
        have = set(zip(done["rule"], done["seed"]))
        jobs = [(rule, seed) for rule in SOLVER for seed in range(SEEDS) if (rule, seed) not in have]
        # The solver uses several cores itself, so only two runs at a time. Save after each pair.
        for i in range(0, len(jobs), 2):
            done = pd.concat([done, pd.DataFrame(run_jobs(run_hours, jobs[i : i + 2], workers=2))])
            done.to_csv(slow, index=False)
    elif not args.plot_only:
        jobs = [(rule, seed) for rule in TRY_RULES + SIMPLE for seed in range(SEEDS)]  # slow first
        pd.DataFrame(run_jobs(run_hours, jobs)).to_csv(quick, index=False)
    report(pd.concat([pd.read_csv(path) for path in (quick, slow) if path.exists()]))


if __name__ == "__main__":  # needed on Windows, where workers import this file
    main()
