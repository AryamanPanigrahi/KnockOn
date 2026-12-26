"""Run the 2016 passenger timetable, undisturbed.

    python -m railsim.run
"""

import pandas as pd

from railsim.corridor import fast_run_times, make_corridor, make_trains, pick_day
from railsim.data import load_schedule
from railsim.engine import simulate
from railsim.metrics import exit_delays, find_violations
from railsim.policies import fcfs, timetable_order

DAYS = 3  # run the same day three times and measure the middle one


def run_day(day: pd.DataFrame, run_times: dict, direction: str, rule: str, policy: str):
    """Return (exit delays of the middle day, number of overtakes that day)."""
    corridor = make_corridor(direction, rule)
    trains = make_trains(day, direction, run_times, DAYS)
    chosen = fcfs if policy == "fcfs" else timetable_order(trains)
    result = simulate(corridor, trains, chosen)
    problems = find_violations(corridor, result)
    if problems:
        raise RuntimeError(f"{len(problems)} rule violations, first: {problems[0]}")
    delays = exit_delays(corridor, trains, result)
    held = sum(train.endswith("/1") for train, _ in result.loop_stays)
    return delays[delays["train"].str.endswith("/1")], held


def main(seeds: int = 10) -> None:
    schedule = load_schedule()
    run_times = fast_run_times(schedule)
    rows = []
    for seed in range(seeds):
        day = pick_day(schedule, seed)
        for direction in ("W", "E"):
            for rule in ("absolute", "automatic"):
                for policy in ("fcfs", "timetable_order"):
                    delays, held = run_day(day, run_times, direction, rule, policy)
                    rows.append(
                        {
                            "direction": direction,
                            "rule": rule,
                            "policy": policy,
                            "trains": len(delays),
                            "median_delay": delays["delay"].median(),
                            "worst_delay": delays["delay"].max(),
                            "late_over_5": (delays["delay"] > 5).mean() * 100,
                            "blocked": delays["blocked"].mean(),
                            "loop_stays": held,
                        }
                    )
    table = pd.DataFrame(rows).groupby(["direction", "rule", "policy"]).mean()
    print(f"\nPassenger trains only, no disturbances. Average of {seeds} random days.")
    print("Minutes; negative = early. late_over_5 is a percentage of trains.\n")
    print(table.round(1).to_string())


if __name__ == "__main__":
    main()
